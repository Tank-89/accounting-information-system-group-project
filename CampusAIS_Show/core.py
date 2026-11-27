# 中文阅读说明：共同事务与数据库基础层：业务模块共用一个连接，统一执行授权、期间、防重及借贷检查。
# 本次仅补充注释：金额与业务规则以现有代码为准，SQL字符串及可执行语句保持原样。
"""Shared accounting controls and the sole ODBC write connection."""
from contextlib import suppress
from datetime import date as Date, datetime, time
from decimal import Decimal, ROUND_HALF_UP
from functools import wraps
from hashlib import sha256
import inspect
import json
import msvcrt
import shutil
from pathlib import Path
import sys
import uuid

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE / "vendor"))
import pyodbc

class RuleError(ValueError):
    pass

# 先转为字符串再构造Decimal，避免把二进制浮点尾差直接带入金额。
# 参数：value；self表示当前服务或控件实例（若有）。
def D(value):
    return Decimal(str(value))

# 使用十进制四舍五入保留两位金额；所有分录金额统一经过这一入口。
# 参数：value；self表示当前服务或控件实例（若有）。
def money(value):
    return D(value).quantize(Decimal(".01"), rounding=ROUND_HALF_UP)

# 把输入解析为当天零点；业务日期与电脑实际登记时间是两个不同概念。
# 参数：value；self表示当前服务或控件实例（若有）。
def day(value):
    if isinstance(value, datetime):
        value = value.date()
    if not isinstance(value, Date):
        text = str(value).strip()[:10].replace("/", "-").replace(".", "-")
        try:
            parts = text.split("-")
            if len(parts) == 3 and all(p.isdigit() for p in parts):
                value = Date(int(parts[0]), int(parts[1]), int(parts[2]))
            else:
                value = Date.fromisoformat(text)
        except ValueError as exc:
            raise RuleError(f"日期格式应为 YYYY-MM-DD：{value}") from exc
    return datetime.combine(value, time.min)

# 返回业务装饰器：授权、幂等、开放期间、成功提交和失败回滚在此统一处理。
def action(*roles, period=True):
    """An action either commits its entire business effect or just a rejection log."""
    # 包装原业务函数，使调用统一经过授权、防重和事务控制。
    # 参数：fn；self表示当前服务或控件实例（若有）。
    def decorate(fn):
        signature = inspect.signature(fn)
        # 先核验请求及岗位，再执行原业务；成功保存回执，异常先回滚，再尝试独立记录拒绝日志。
        # 参数：actor、date；self表示当前服务或控件实例（若有）。
        @wraps(fn)
        def run(self, actor, date, *args, **kwargs):
            bound = signature.bind(self, actor, date, *args, **kwargs)
            bound.apply_defaults()
            key = bound.arguments.get("request_key") or uuid.uuid4().hex
            if len(key) > 72:
                raise RuleError("请求号最多 72 个字符。")
            payload = {k:v for k,v in bound.arguments.items() if k not in ('self','request_key')}
            payload["date"] = day(date).isoformat()
            digest = sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()
            if self.current_key:
                raise RuntimeError("写入事务不可嵌套。")
            self.current_key = key
            try:
                employee = self.one("SELECT * FROM Employee WHERE EmployeeID=?",actor)
                if not employee or employee["RoleName"] not in roles:
                    raise RuleError("此操作需要岗位：" + "、".join(roles))
                if not employee.get("IsActive", True):
                    raise RuleError("该员工已停用，不能办理或审批业务。")
                prior = self.one("SELECT * FROM ActionReceipt WHERE RequestKey=?",key)
                if prior:
                    if prior["MethodName"] != fn.__name__ or prior["PayloadHash"] != digest:
                        raise RuleError("相同请求号已用于其他内容，请核对提交。")
                    self.cn.commit()
                    return int(prior["ResultID"])
                if period:
                    state = self.scalar("SELECT PeriodStatus FROM FiscalPeriod WHERE StartDate<=? AND EndDate>=?",day(date),day(date),default=None)
                    if state != "Open":
                        raise RuleError("业务日期不在开放会计期间内。")
                result = int(fn(self,actor,date,*args,**kwargs))
                self.insert("ActionReceipt",RequestKey=key,MethodName=fn.__name__,PayloadHash=digest,ResultID=result)
                self.audit(actor,fn.__name__,"OK",f"记录 #{result}",key)
                self.cn.commit()
                return result
            except Exception as exc:
                self.cn.rollback()
                try:
                    self.audit(actor,fn.__name__,"Rejected",str(exc)[:245],key)
                    self.cn.commit()
                except Exception:
                    self.cn.rollback()
                raise
            finally:
                self.current_key = None
        return run
    return decorate

class Core:
    # 初始化当前对象的状态、连接或控件；具体资源按下方构造步骤建立。
    # 参数：path；self表示当前服务或控件实例（若有）。
    def __init__(self,path):
        self.path=Path(path).resolve()
        if not self.path.is_file():
            raise RuleError(f"数据库不存在：{self.path}")
        self.lock = open(str(self.path)+".writer.lock","a+b")
        self.lock.seek(0)
        try:
            msvcrt.locking(self.lock.fileno(),msvcrt.LK_NBLCK,1)
        except OSError as exc:
            self.lock.close()
            raise RuleError("此账套已有写入窗口，请关闭另一窗口或使用独立副本。") from exc
        try:
            self.cn=self._connect()
        except Exception:
            self.lock.close()
            raise
        self.current_key=None

    # 建立关闭自动提交的ODBC连接，由外层事务决定何时commit或rollback。
    def _connect(self):
        return pyodbc.connect("DRIVER={Microsoft Access Driver (*.mdb, *.accdb)};DBQ="+str(self.path)+";",autocommit=False)

    # 保留写入锁，关闭连接后复制数据库再重连，避免复制正在由本窗口写入的文件。
    # 参数：destination；self表示当前服务或控件实例（若有）。
    def backup_to(self,destination):
        """Copy a closed database while retaining this workstation's writer lock."""
        if self.current_key:raise RuleError("请在当前业务提交后再备份。")
        target=Path(destination)
        if target.exists():raise RuleError("备份目标已存在，请换一个文件名。")
        with target.open("xb") as output:
            self.cn.rollback()
            self.cn.close()
            try:
                with self.path.open("rb") as source:
                    shutil.copyfileobj(source,output)
            except Exception:
                output.close()
                target.unlink(missing_ok=True)
                raise
            finally:
                self.cn=self._connect()

    # 关闭对象持有的连接或窗口资源，具体关闭顺序见下方实现。
    def close(self):
        try:
            self.cn.rollback()
            self.cn.close()
        finally:
            self.lock.close()

    # SQL与参数分开交给驱动；问号是绑定参数位置，不应把用户值拼进SQL文本。
    # 参数：sql；self表示当前服务或控件实例（若有）。
    def execute(self,sql,*args):
        cur=self.cn.cursor()
        try:
            cur.execute(sql,*args)
            return cur.rowcount
        finally:
            cur.close()

    # 把查询结果按字段名组织成字典列表，业务代码可通过字段名称访问数据。
    # 参数：sql；self表示当前服务或控件实例（若有）。
    def all(self,sql,*args):
        cur=self.cn.cursor()
        try:
            cur.execute(sql,*args)
            names=[v[0] for v in cur.description]
            return [dict(zip(names,row)) for row in cur.fetchall()]
        finally:
            cur.close()

    # 取查询第一行；没有匹配记录时返回空值，调用方据此判断对象是否存在。
    # 参数：sql；self表示当前服务或控件实例（若有）。
    def one(self,sql,*args):
        cur=self.cn.cursor()
        try:
            cur.execute(sql,*args)
            row=cur.fetchone()
            return None if row is None else dict(zip([v[0] for v in cur.description],row))
        finally:
            cur.close()

    # 取单个聚合或标量值；无值时采用默认值，避免空合计参与金额计算。
    # 参数：sql；self表示当前服务或控件实例（若有）。
    def scalar(self,sql,*args,default=0):
        row=self.one(sql,*args)
        value=next(iter(row.values())) if row else None
        return default if value is None else value

    # 由内部可信表名和字段名构造INSERT，并取回自动编号；数据值仍绑定传递。
    # 参数：table；self表示当前服务或控件实例（若有）。
    def insert(self,table,**fields):
        cols=', '.join(f'[{c}]' for c in fields)
        placeholders=','.join('?' for _ in fields)
        self.execute(f"INSERT INTO [{table}] ({cols}) VALUES ({placeholders})",*fields.values())
        return int(self.scalar("SELECT @@IDENTITY AS NewID"))

    # 只更新内部指定主键的记录；提交权留在外层事务，不能在这里单独commit。
    # 参数：table、pk、id；self表示当前服务或控件实例（若有）。
    def update(self,table,pk,id,**fields):
        cols=', '.join(f'[{c}]=?' for c in fields)
        return self.execute(f"UPDATE [{table}] SET {cols} WHERE [{pk}]=?",*fields.values(),id)

    # 记录经办人、实际日志时刻、动作、结果与请求号，用于解释成功或被拒绝的操作。
    # 参数：actor、action_name、outcome、detail、key；self表示当前服务或控件实例（若有）。
    def audit(self,actor,action_name,outcome,detail,key):
        self.insert("AuditLog",LoggedAt=datetime.now().replace(microsecond=0),EmployeeID=actor,
                    ActionName=action_name,Outcome=outcome,Detail=detail,RequestKey=key)

    # 生成经济事件，保存业务日与实际过账时刻；反向处理可引用原事件编号。
    # 参数：kind、actor、date、reversal、suffix；self表示当前服务或控件实例（若有）。
    def event(self,kind,actor,date,reversal=None,suffix=''):
        key=str(self.current_key or uuid.uuid4().hex)
        if suffix: key += ':'+str(suffix)
        return self.insert("LedgerEvent",EventKind=kind,BizDate=day(date),PostedAt=datetime.now().replace(microsecond=0),
                           EmployeeID=actor,RequestKey=key,ReversalOfEventID=reversal)

    # 先验证每行借贷互斥及整张凭证平衡，再保存表头与明细；错误交给外层整体回滚。
    # 参数：event_id、lines；self表示当前服务或控件实例（若有）。
    def journal(self,event_id,lines):
        entries=[(code,money(dr),money(cr)) for code,dr,cr in lines if dr or cr]
        if len(entries)<2 or any(min(dr,cr)<0 or bool(dr)==bool(cr) for _,dr,cr in entries):
            raise RuleError("分录须至少两行，每行只许借或贷一侧有正数。")
        if sum(dr-cr for _,dr,cr in entries)!=0:
            raise RuleError("借贷不平，整笔回滚。")
        jid=self.insert("JournalHeader",EventID=event_id)
        for code,dr,cr in entries:
            self.insert("JournalLine",JournalID=jid,AccountCode=code,Debit=dr,Credit=cr)
        return jid

    # 追加数量及价值变动；出库为负，退回为正，纯估值调整允许数量为零。
    # 参数：event_id、product、qty、value、kind；self表示当前服务或控件实例（若有）。
    def move(self,event_id,product,qty,value,kind):
        event_day=self.scalar("SELECT BizDate FROM LedgerEvent WHERE EventID=?",event_id)
        last=self.scalar("SELECT Max(E.BizDate) FROM StockMove AS M INNER JOIN LedgerEvent AS E ON M.EventID=E.EventID WHERE M.ProductID=?",product,default=None)
        if last and day(event_day)<day(last):
            raise RuleError("商品已有更晚的库存流水。请在开放期追加更正。")
        old_qty,old_val=self.stock(product,event_day)
        if D(qty)!=int(qty) or old_qty+qty<0 or money(old_val+money(value))<0:
            raise RuleError("本次操作将导致无效库存数量或金额。")
        if old_qty+qty==0 and old_val+money(value)!=0:
            raise RuleError("零库存不能有残留成本。")
        return self.insert("StockMove",EventID=event_id,ProductID=product,QtyDelta=int(qty),ValueDelta=money(value),MoveKind=kind)

    # 按指定业务日累计数量和价值，不读取会被后来交易覆盖的当前余额字段。
    # 参数：product、asof；self表示当前服务或控件实例（若有）。
    def stock(self,product,asof):
        r=self.one("SELECT Sum(M.QtyDelta) AS Qty,Sum(M.ValueDelta) AS ValAmt FROM StockMove AS M INNER JOIN LedgerEvent AS E ON M.EventID=E.EventID WHERE M.ProductID=? AND E.BizDate<=?",product,day(asof))
        return int(r['Qty'] or 0),money(r['ValAmt'] or 0)

