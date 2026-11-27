# 中文阅读说明：真实Access集成检查：仅在临时副本验证正常、边界及失败路径，避免改写正式模板。
# 本次仅补充注释：金额与业务规则以现有代码为准，SQL字符串及可执行语句保持原样。
"""真实 Access 集成检查。运行 python smoke_test.py；仅写系统临时目录中的练习副本。"""
from contextlib import contextmanager
from decimal import Decimal
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory

from core import BASE, RuleError
from demo import run_september, check_september, expect
from finance import REPORT_NAMES
from service import System


# 在临时目录复制模板，退出时关闭服务并清理练习文件。
@contextmanager
def fresh_copy():
    with TemporaryDirectory() as folder:
        path = Path(folder)/"test.accdb"
        copyfile(BASE/"data"/"opening.accdb",path)
        service = System(path)
        try:
            yield service
        finally:
            service.close()


# 确认无效业务确实被拒绝，若意外成功则测试失败。
# 参数：method；self表示当前服务或控件实例（若有）。
def reject(method, *args, **kwargs):
    try:
        method(*args, **kwargs)
    except RuleError:
        return
    raise AssertionError(f"本应被业务控制拒绝：{method.__name__}")


# 重放主案例并验证报告结构及锁期拒绝，不能只凭按钮成功判断正确性。
def check_primary():
    with fresh_copy() as s:
        run_september(s)
        totals = check_september(s)
        for name in REPORT_NAMES:
            headings, rows = s.report(name,"2026-09-30")
            if not headings or any(len(row)!=len(headings) for row in rows):
                raise AssertionError("报表列与数据不符："+name)
        reject(s.create_po,1,"2026-09-30",1,[(1,1,11)])
        print(f"通过：九月全流程、{len(REPORT_NAMES)} 类财务及分析报表、截止日回放、五项勾稽和锁期。")
        print("九月实测：", "，".join(f"{key}={value:.2f}" for key,value in totals.items()))


# 刻意构造错误及中途故障，验证真正的ODBC回滚、边界和审批控制。
def check_controls():
    d = lambda n: f"2026-09-{n:02d}"
    with fresh_copy() as s:
        po = s.create_po(1,d(2),1,[(1,20,11)],request_key="QA-PO")
        line = s.scalar("SELECT POLineID FROM POLine WHERE POID=?",po)
        expect(s.create_po(1,d(2),1,[(1,20,11)],request_key="QA-PO"),po,"重试")
        reject(s.create_po,1,d(2),1,[(1,21,11)],request_key="QA-PO")
        reject(s.approve_po,1,d(2),po)
        s.approve_po(2,d(2),po)
        # 库存已写、凭证未写时模拟故障，验证真实 ODBC rollback，随后重试同一请求。
        real_journal = s.journal
        # 用途由下方原有说明和实现定义；该入口负责本模块中的 fail_during_post 步骤。
        def fail_during_post(*_args):
            raise RuntimeError("模拟断点 QA：写凭证之前")
        s.journal = fail_during_post
        try:
            try:
                s.receive(3,d(3),po,[(line,12)],request_key="QA-GR")
            except RuntimeError as exc:
                if "模拟断点 QA" not in str(exc): raise
            else:
                raise AssertionError("未发生模拟故障")
        finally:
            s.journal = real_journal
        expect(s.stock(1,d(3)),(10,Decimal("80.00")),"事务回滚后库存")
        expect(s.scalar("SELECT Count(*) FROM GoodsReceipt"),0,"事务回滚后单据")
        s.receive(3,d(3),po,[(line,12)],request_key="QA-GR")
        bill = s.register_bill(4,d(3),1,"QA-INVOICE",[(line,20,"11.22")])
        s.match_bill(4,d(3),bill)
        expect(s._purchase_bill(bill)["BillStatus"],"Held","发票缺量")
        expect(s.scalar("SELECT Count(*) FROM BillMatch"),0,"挂起不占用实收")
        reject(s.receive,3,d(5),po,[(line,9)])
        s.receive(3,d(5),po,[(line,8)])
        for outside in ("10.77","11.23"):
            bad = s.register_bill(4,d(5),1,"QA-"+outside,[(line,20,outside)])
            s.match_bill(4,d(5),bad)
            expect(s._purchase_bill(bad)["BillStatus"],"Held","超出价格容差")
        s.match_bill(4,d(5),bill)
        expect(s._gl(d(5))["PPV"],Decimal("4.40"),"上边界价差")
        original = s._purchase_bill(bill)["EventID"]
        correction = s.propose_correction(7,d(6),original,"供方发来更正单，须冲原票")
        reject(s.pay,5,d(6),1,"QA-PAY",[(bill,2)])
        s.post_correction(2,d(6),correction,request_key="QA-REVERSE")
        s.post_correction(2,d(6),correction,request_key="QA-REVERSE")
        expect(s.scalar("SELECT Sum(ReleasedQty) FROM CorrectionLine"),20,"释放实收数量")
        expect(s._purchase_totals(d(5))[1],[0,Decimal("224.40")],"冲销前供方余额")
        expect(s._purchase_totals(d(6))[1],[220,0],"冲销后供方余额")
        expect(s._gl(d(6))["AP"],0,"冲销后应付科目")
        reject(s.propose_correction,7,d(6),original,"禁止第二次冲销")
        replacement = s.register_bill(4,d(6),1,"QA-REPLACEMENT",[(line,20,"10.78")])
        s.match_bill(4,d(6),replacement)
        expect(s._gl(d(6))["PPV"],Decimal("-4.40"),"下边界价差")
        s.allocate_ppv(7,d(6),replacement,[(1,"-4.40",0)],"该批尚未对外售出，全部调库存")
        expect(s.stock(1,d(6)),(30,Decimal("295.60")),"负价差库存调整")
        expect(s._gl(d(6))["PPV"],0,"价差已结清")
        reject(s.propose_correction,7,d(6),s._purchase_bill(replacement)["EventID"],"已有分摊")
        reject(s.pay,5,d(7),1,"QA-PAY",[(replacement,216)])
        s.pay(5,d(7),1,"QA-PAY",[(replacement,140)])
        reject(s.pay,5,d(7),1,"QA-PAY",[(replacement,1)])
        sale = s.create_sale(6,d(7),1,[(1,8,18)],d(20))
        s.approve_sale(2,d(7),sale)
        s.deliver(3,d(7),sale,request_key="QA-DELIVER")
        s.deliver(3,d(7),sale,request_key="QA-DELIVER")
        expect(s.scalar("SELECT Count(*) FROM [PO] WHERE POStatus='Draft'"),1,"一张自动草稿")
        draft = s.scalar("SELECT POID FROM [PO] WHERE POStatus='Draft'")
        expect(s.scalar("SELECT OrderQty FROM POLine WHERE POID=?",draft),14,"草稿补货数量")
        reject(s.approve_po,2,d(7),draft)
        s.revise_draft(1,d(7),draft,13,12,d(10))
        s.claim_po(1,d(7),draft)
        s.approve_po(2,d(7),draft)
        expect(s._ordered_in_transit(1,d(7)),13,"人工审批后才计在途")
        print("通过：中途回滚、职责分离、请求防重、分批验收、±2% 边界、价差分配、错票冲销和补货审批。")


if __name__ == "__main__":
    check_primary()
    check_controls()
    print("全部测试通过，两个正式模板均未写入。")
