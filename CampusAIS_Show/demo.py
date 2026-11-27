# 中文阅读说明：教学案例重放：通过与界面相同的业务方法构造九月案例，不直接拼造期末结果。
# 本次仅补充注释：金额与业务规则以现有代码为准，SQL字符串及可执行语句保持原样。
"""在全新期初副本中重放九月教学案例。命令示例：python demo.py 新案例.accdb"""
from argparse import ArgumentParser
from decimal import Decimal
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory

from core import BASE
from service import System


# 将实际值与预期值比较，不一致立即报告验收失败。
# 参数：actual、expected、label；self表示当前服务或控件实例（若有）。
def expect(actual, expected, label):
    if actual != expected:
        raise AssertionError(f"{label}：期望 {expected!r}，得到 {actual!r}")


# 顺序调用公开业务命令，贯穿分批收货、挂起重验、销售退货和月结。
# 参数：s；self表示当前服务或控件实例（若有）。
def run_september(s):
    """从期初到月结，使用和界面相同的公开业务命令和事务。"""
    d = lambda number: f"2026-09-{number:02d}"
    expect(s.scalar("SELECT Count(*) FROM LedgerEvent"), 1, "需从期初数据开始")
    expect(s.stock(1,d(1)), (10,Decimal("80.00")), "期初库存")
    po = s.create_po(1,d(2),1,[(1,20,11)], request_key="SEP-PO")
    poline = s.scalar("SELECT POLineID FROM POLine WHERE POID=?",po)
    s.approve_po(2,d(2),po,request_key="SEP-APPROVE-PO")
    s.receive(3,d(3),po,[(poline,12)],request_key="SEP-GR-1")
    bill = s.register_bill(4,d(3),1,"INV-0903",[(poline,20,11)],request_key="SEP-INVOICE")
    s.match_bill(4,d(3),bill,request_key="SEP-HELD")
    expect(s._purchase_bill(bill)["BillStatus"],"Held","9/3 整票挂起")
    expect(s.stock(1,d(3)),(22,Decimal("212.00")),"9/3 实收库存")
    s.receive(3,d(5),po,[(poline,8)],request_key="SEP-GR-2")
    s.match_bill(4,d(5),bill,request_key="SEP-MATCHED")
    expect(s._purchase_bill(bill)["BillStatus"],"Posted","9/5 发票重验")
    sale = s.create_sale(6,d(6),1,[(1,8,18)],d(20),request_key="SEP-ORDER")
    sale_line = s.scalar("SELECT SaleLineID FROM SaleLine WHERE SaleID=?",sale)
    s.approve_sale(2,d(6),sale,request_key="SEP-APPROVE-SALE")
    s.deliver(3,d(6),sale,request_key="SEP-DELIVER")
    auto = s.scalar("SELECT POID FROM [PO] WHERE TriggerMoveID IS NOT NULL")
    expect(s.scalar("SELECT OrderQty FROM POLine WHERE POID=?",auto),14,"自动补货草稿数量")
    s.collect(5,d(10),1,"RCPT-0910",[(sale,100)],request_key="SEP-CASH")
    ret = s.return_sale(3,d(25),sale,[(sale_line,1)],request_key="SEP-RETURN")
    s.post_return(7,d(25),ret,request_key="SEP-POST-RETURN")
    s.pay(5,d(28),1,"PAY-0928",[(bill,140)],request_key="SEP-PAY")
    s.import_bank(7,d(30),500,600,[(d(10),"RCPT-0910",100)],request_key="SEP-BANK")
    s.review_bank(7,d(30),request_key="SEP-REVIEW")
    run = s.prepare_ecl(7,d(30),request_key="SEP-ECL-DRAFT")
    s.post_ecl(2,d(30),run,request_key="SEP-ECL-POST")
    s.scan_audit(7,d(30),request_key="SEP-SCAN")
    s.close_period(2,d(30),request_key="SEP-CLOSE")
    return {"po":po,"bill":bill,"sale":sale,"return":ret,"reorder":auto,"ecl":run}


# 同时断言历史余额、五项勾稽、试算及资产负债等式。
# 参数：s；self表示当前服务或控件实例（若有）。
def check_september(s):
    asof = "2026-09-30"
    expect(s.stock(1,"2026-09-24"), (22,Decimal("220.00")), "退货前库存")
    expect(s._gl("2026-09-24")["AR"], Decimal("44.00"), "退货前应收")
    expect(s._purchase_totals("2026-09-03")[1], [132,0], "挂起日暂估和应付")
    checks = s._controls(asof)
    balances = {"应收":26,"应付":80,"暂估":0,"库存":230,"调节后银行":460}
    for label,subledger,ledger in checks:
        expect((subledger,ledger),(balances[label],balances[label]),label)
    expect(len(checks),5,"独立勾稽项目")
    expect(s.stock(1,asof),(23,Decimal("230.00")),"月末库存")
    gl = s._gl(asof)
    expect(gl["ALLOW"],Decimal("-1.30"),"坏账准备贷余")
    expect(gl["AR"]+gl["ALLOW"],Decimal("24.70"),"应收净额")
    debit = sum(v for v in gl.values() if v>0)
    credit = -sum(v for v in gl.values() if v<0)
    expect((debit,credit),(Decimal("805.30"),Decimal("805.30")),"试算平衡")
    profit = -sum(gl.get(code,0) for code in ("SALES","RET","ECL","COGS","PPV"))
    assets = sum(gl[code] for code in ("BANK","AR","ALLOW","INV"))
    expect((profit,assets),(Decimal("54.70"),Decimal("714.70")),"利润及资产")
    expect(assets, -gl["AP"]-gl["EQUITY"]+profit, "资产等于负债及权益")
    expect(s.scalar("SELECT PeriodStatus FROM FiscalPeriod WHERE PeriodID=1"),"Closed","九月锁期")
    return {"试算借贷":debit,"应收净额":gl["AR"]+gl["ALLOW"],"库存资产":gl["INV"],
            "本期利润":profit,"资产总额":assets,"银行账面":gl["BANK"]}


# 仅向尚不存在的新目标创建演示账套，禁止覆盖已有文件。
# 参数：destination、opening；self表示当前服务或控件实例（若有）。
def build_demo(destination, opening=None):
    opening = Path(opening or BASE/"data"/"opening.accdb").resolve()
    destination = Path(destination).resolve()
    if destination.suffix.lower() != ".accdb" or destination.exists():
        raise ValueError("请选择尚不存在的 .accdb 输出文件，现有账套不会被覆盖。")
    with TemporaryDirectory(dir=destination.parent) as folder:
        working = Path(folder)/"new.accdb"
        copyfile(opening, working)
        s = System(working)
        try:
            run_september(s)
            result = check_september(s)
        finally:
            s.close()
        working.rename(destination)
    return result


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("output",help="全新目标 .accdb 路径")
    parser.add_argument("--opening",help="期初模板（默认 data/opening.accdb）")
    args = parser.parse_args()
    result = build_demo(args.output,args.opening)
    print(Path(args.output).resolve())
    for label,amount in result.items(): print(f"{label}：{amount:.2f}")
