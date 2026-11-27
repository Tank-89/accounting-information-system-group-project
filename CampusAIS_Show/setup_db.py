# 中文阅读说明：建库入口：先建表，再建唯一索引和外键，最后录入期初及保存Access查询；不用于日常单据录入。
# 本次仅补充注释：金额与业务规则以现有代码为准，SQL字符串及可执行语句保持原样。
"""Create an Access schema, seed the classroom opening balances and save native queries."""
from datetime import datetime
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from core import Core, day
import purchasing, sales, finance, corrections
from service import System

# 表结构定义：自动编号标识记录，外键字段引用其他表；这是建库规格，不是当前余额。
TABLES = [
('Employee','EmployeeID COUNTER PRIMARY KEY, EmployeeName TEXT(60) NOT NULL, RoleName TEXT(30) NOT NULL, IsActive YESNO'),
('Supplier','SupplierID COUNTER PRIMARY KEY, SupplierName TEXT(80) NOT NULL'),
('Product','ProductID COUNTER PRIMARY KEY, SKU TEXT(24) NOT NULL, ProductName TEXT(80) NOT NULL, SupplierID LONG NOT NULL, SafetyStock LONG NOT NULL, ReorderPoint LONG NOT NULL, TargetQty LONG NOT NULL'),
('Customer','CustomerID COUNTER PRIMARY KEY, CustomerName TEXT(80) NOT NULL, CreditLimit CURRENCY NOT NULL, IsCredit BIT NOT NULL, RiskRating TEXT(12), ProvisionRate DOUBLE NOT NULL'),
('GLAccount','AccountCode TEXT(16) PRIMARY KEY, AccountName TEXT(60) NOT NULL'),
('FiscalPeriod','PeriodID COUNTER PRIMARY KEY, StartDate DATETIME NOT NULL, EndDate DATETIME NOT NULL, PeriodStatus TEXT(16) NOT NULL'),
('LedgerEvent','EventID COUNTER PRIMARY KEY, EventKind TEXT(32) NOT NULL, BizDate DATETIME NOT NULL, PostedAt DATETIME NOT NULL, EmployeeID LONG NOT NULL, RequestKey TEXT(120) NOT NULL, ReversalOfEventID LONG'),
('StockMove','MoveID COUNTER PRIMARY KEY, EventID LONG NOT NULL, ProductID LONG NOT NULL, QtyDelta LONG NOT NULL, ValueDelta CURRENCY NOT NULL, MoveKind TEXT(30) NOT NULL'),
('JournalHeader','JournalID COUNTER PRIMARY KEY, EventID LONG NOT NULL'),
('JournalLine','LineID COUNTER PRIMARY KEY, JournalID LONG NOT NULL, AccountCode TEXT(16) NOT NULL, Debit CURRENCY NOT NULL, Credit CURRENCY NOT NULL'),
('AuditLog','LogID COUNTER PRIMARY KEY, LoggedAt DATETIME NOT NULL, EmployeeID LONG NOT NULL, ActionName TEXT(60), Outcome TEXT(24), Detail TEXT(255), RequestKey TEXT(100)'),
('ActionReceipt','ActionID COUNTER PRIMARY KEY, RequestKey TEXT(100) NOT NULL, PayloadHash TEXT(64) NOT NULL, MethodName TEXT(60) NOT NULL, ResultID LONG NOT NULL')]
# 唯一索引：由Access阻止指定键重复，补充Python的跨表业务检查。
INDEXES=['CREATE UNIQUE INDEX ux_prod_sku ON Product(SKU)','CREATE UNIQUE INDEX ux_ev_req ON LedgerEvent(RequestKey)',
         'CREATE UNIQUE INDEX ux_action_req ON ActionReceipt(RequestKey)','CREATE UNIQUE INDEX ux_je_event ON JournalHeader(EventID)',
         'CREATE UNIQUE INDEX ux_move_ep ON StockMove(EventID,ProductID)']
# 外键清单：依次为子表、子字段、父表和父键，建库时据此建立参照完整性。
FKS=[('Product','SupplierID','Supplier','SupplierID'),('LedgerEvent','EmployeeID','Employee','EmployeeID'),
     ('LedgerEvent','ReversalOfEventID','LedgerEvent','EventID'),('StockMove','EventID','LedgerEvent','EventID'),
     ('StockMove','ProductID','Product','ProductID'),('JournalHeader','EventID','LedgerEvent','EventID'),
     ('JournalLine','JournalID','JournalHeader','JournalID'),('JournalLine','AccountCode','GLAccount','AccountCode'),
     ('AuditLog','EmployeeID','Employee','EmployeeID')]
ACCOUNTS={'BANK':'银行存款','INV':'库存商品','AR':'应收账款','AP':'应付账款','GRNI':'收货暂估负债','SALES':'销售收入',
          'COGS':'销售成本','EQUITY':'期初权益','RET':'销售退回','ECL':'信用减值损失','ALLOW':'坏账准备','PPV':'采购价格差异','REFUND':'应付客户退款'}
ROLES=['采购员','经理','仓管员','应付会计','出纳','销售员','会计']
# 调用DAO建库脚本，创建Access文件或保存查询定义。
# 参数：path、mode、queries；self表示当前服务或控件实例（若有）。
def dao(path,mode,queries=None):
    cmd=['powershell.exe','-NoProfile','-ExecutionPolicy','Bypass','-File',str(Path(__file__).with_name('access_schema.ps1')),str(path),mode]
    if queries: cmd.append(str(queries))
    subprocess.run(cmd,check=True)

# 建立表、索引与外键，录入期初并保存查询；已有文件不得覆盖。
# 参数：path；self表示当前服务或控件实例（若有）。
def create(path):
    path=Path(path).resolve()
    if path.exists(): raise ValueError('新建目标已存在，不能覆盖。')
    dao(path,'create')
    s=System(path)
    try:
        modules=[purchasing,sales,finance,corrections]
        tbl=TABLES+sum((list(m.TABLES) for m in modules),[])
        for name,fields in tbl:
            try: s.execute(f"CREATE TABLE [{name}] ({fields})")
            except Exception as ex: raise RuntimeError(f'{name}: {fields}') from ex
        for sql in INDEXES+sum((list(m.INDEXES) for m in modules),[]):
            s.execute(sql)
        for i,(table,col,parent,pk) in enumerate(FKS+sum((list(m.FKS) for m in modules),[])):
            s.execute(f'ALTER TABLE [{table}] ADD CONSTRAINT [fk_{i:03d}] FOREIGN KEY ([{col}]) REFERENCES [{parent}] ([{pk}])')
        for role in ROLES:
            s.insert('Employee',EmployeeName='演示'+role,RoleName=role,IsActive=True)
        for code,name in ACCOUNTS.items():
            s.execute('INSERT INTO GLAccount (AccountCode,AccountName) VALUES (?,?)',code,name)
        s.insert('FiscalPeriod',StartDate=day('2026-09-01'),EndDate=day('2026-09-30'),PeriodStatus='Open')
        s.insert('FiscalPeriod',StartDate=day('2026-10-01'),EndDate=day('2026-10-31'),PeriodStatus='Open')
        s.insert('Supplier',SupplierName='校园纸品供应社')
        s.insert('Product',SKU='NB-A5',ProductName='A5 笔记本',SupplierID=1,SafetyStock=6,ReorderPoint=26,TargetQty=36)
        s.insert('Product',SKU='PEN-01',ProductName='黑色签字笔',SupplierID=1,SafetyStock=2,ReorderPoint=6,TargetQty=12)
        s.insert('Customer',CustomerName='摄影社',CreditLimit=200,IsCredit=True,RiskRating='低',ProvisionRate=0.0)
        s.insert('Customer',CustomerName='散客',CreditLimit=0,IsCredit=False,RiskRating='现结',ProvisionRate=0.0)
        s.insert('Customer',CustomerName='辩论社',CreditLimit=300,IsCredit=True,RiskRating='低',ProvisionRate=0.0)
        s.insert('ForecastPolicy',ProductID=1,EffectiveAt=day('2026-09-01'),ModelName='教学参数（冷启动）',HistoryWeeks=0,ForecastUnits=10.0,DemandSD=2.0,LeadMean=2.0,LeadSD=0.2,SafetyStock=6,ReorderPoint=26,TargetQty=36,ApprovedBy=2)
        s.current_key='SEED-OPENING'
        eid=s.event('Opening',7,'2026-09-01')
        s.move(eid,1,10,80,'Opening')
        s.journal(eid,[('BANK',500,0),('INV',80,0),('EQUITY',0,580)])
        s.audit(7,'Opening','OK','期初银行 500；笔记本 10 本，价值 80。','SEED-OPENING')
        s.cn.commit()
    finally:
        s.close()
    with tempfile.TemporaryDirectory() as tmp:
        f=Path(tmp)/'queries.json'
        f.write_text(json.dumps(finance.QUERYDEFS,ensure_ascii=False),encoding='utf-8-sig')
        dao(path,'queries',f)

if __name__=='__main__':
    create(sys.argv[1])


