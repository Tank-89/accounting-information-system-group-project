# 中文阅读说明：财务与复核层：按业务截止日还原余额，独立核对业务明细和总账，再执行银行、减值及关账控制。
# 本次仅补充注释：金额与业务规则以现有代码为准，SQL字符串及可执行语句保持原样。
"""Access-backed financial reports, reconciliations, bank review and impairment."""
import hashlib
import json
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal, InvalidOperation

from core import action, money, day, RuleError
from analytics import Analytics, TABLES as ANALYTICS_TABLES, INDEXES as ANALYTICS_INDEXES, FKS as ANALYTICS_FKS


# 表结构定义：自动编号标识记录，外键字段引用其他表；这是建库规格，不是当前余额。
TABLES = [
    ("BankStatement", "StatementID COUNTER PRIMARY KEY, FromDate DATETIME NOT NULL, AsOfDate DATETIME NOT NULL, OpeningAmount CURRENCY NOT NULL, ClosingAmount CURRENCY NOT NULL, ReviewedBy LONG, ReviewStamp TEXT(64)"),
    ("BankLine", "BankLineID COUNTER PRIMARY KEY, StatementID LONG NOT NULL, ClearedOn DATETIME NOT NULL, BankRef TEXT(60) NOT NULL, SignedAmount CURRENCY NOT NULL"),
    ("BankMatch", "MatchID COUNTER PRIMARY KEY, BankLineID LONG NOT NULL, EventID LONG NOT NULL, ReviewedBy LONG NOT NULL, ReviewDate DATETIME NOT NULL"),
    ("ECLRun", "RunID COUNTER PRIMARY KEY, PeriodID LONG NOT NULL, AsOfDate DATETIME NOT NULL, PreparedBy LONG NOT NULL, InputHash TEXT(64) NOT NULL, ModelVersion TEXT(40) NOT NULL, TargetAmount CURRENCY NOT NULL, Adjustment CURRENCY NOT NULL, RunStatus TEXT(16) NOT NULL, ApprovedBy LONG, EventID LONG"),
    ("ECLLine", "ECLLineID COUNTER PRIMARY KEY, RunID LONG NOT NULL, SaleID LONG NOT NULL, CustomerID LONG NOT NULL, DaysLate LONG NOT NULL, GrossAR CURRENCY NOT NULL, BaseRate DOUBLE NOT NULL, StressRate DOUBLE NOT NULL, LossRate DOUBLE NOT NULL, Allowance CURRENCY NOT NULL"),
    ("CreditSnapshot", "SnapshotID COUNTER PRIMARY KEY, RunID LONG NOT NULL, CustomerID LONG NOT NULL, EffectiveAt DATETIME NOT NULL, RiskRating TEXT(16) NOT NULL, ProvisionRate DOUBLE NOT NULL, EffectiveLimit CURRENCY NOT NULL"),
    ("CloseReview", "ReviewID COUNTER PRIMARY KEY, PeriodID LONG NOT NULL, CheckName TEXT(36) NOT NULL, Subledger CURRENCY NOT NULL, Ledger CURRENCY NOT NULL, CheckedBy LONG NOT NULL, CheckedAt DATETIME NOT NULL"),
    ("AuditCase", "CaseID COUNTER PRIMARY KEY, CaseKey TEXT(64) NOT NULL, RuleCode TEXT(24) NOT NULL, EvidenceText TEXT(255) NOT NULL, FoundAt DATETIME NOT NULL, CaseStatus TEXT(16) NOT NULL, ResolvedBy LONG, ResolutionText TEXT(255), ResolvedAt DATETIME"),
]
# 唯一索引：由Access阻止指定键重复，补充Python的跨表业务检查。
INDEXES = [
    "CREATE UNIQUE INDEX ux_bank_asof ON BankStatement (AsOfDate)",
    "CREATE UNIQUE INDEX ux_bank_external ON BankLine (BankRef, SignedAmount)",
    "CREATE UNIQUE INDEX ux_bank_matchline ON BankMatch (BankLineID)",
    "CREATE UNIQUE INDEX ux_bank_matchevent ON BankMatch (EventID)",
    "CREATE UNIQUE INDEX ux_ecl_line ON ECLLine (RunID, SaleID)",
    "CREATE UNIQUE INDEX ux_credit_run ON CreditSnapshot (RunID, CustomerID)",
    "CREATE UNIQUE INDEX ux_close_item ON CloseReview (PeriodID, CheckName)",
    "CREATE UNIQUE INDEX ux_audit_case ON AuditCase (CaseKey)",
    "CREATE UNIQUE INDEX ux_ecl_event ON ECLRun (EventID) WITH IGNORE NULL",
]
# 外键清单：依次为子表、子字段、父表和父键，建库时据此建立参照完整性。
FKS = [
    ("BankLine","StatementID","BankStatement","StatementID"),("BankMatch","BankLineID","BankLine","BankLineID"),
    ("BankMatch","EventID","LedgerEvent","EventID"),("BankMatch","ReviewedBy","Employee","EmployeeID"),
    ("BankStatement","ReviewedBy","Employee","EmployeeID"),("ECLRun","PeriodID","FiscalPeriod","PeriodID"),
    ("ECLRun","EventID","LedgerEvent","EventID"),("ECLRun","PreparedBy","Employee","EmployeeID"),
    ("ECLRun","ApprovedBy","Employee","EmployeeID"),("ECLLine","RunID","ECLRun","RunID"),
    ("ECLLine","SaleID","Sale","SaleID"),("ECLLine","CustomerID","Customer","CustomerID"),
    ("CreditSnapshot","RunID","ECLRun","RunID"),("CreditSnapshot","CustomerID","Customer","CustomerID"),
    ("CloseReview","PeriodID","FiscalPeriod","PeriodID"),("CloseReview","CheckedBy","Employee","EmployeeID"),
    ("AuditCase","ResolvedBy","Employee","EmployeeID"),
]

# 保存查询：SQL只读取业务事实；截止日参数控制历史范围，字符串内保持原有查询不变。
QUERYDEFS = {
    "qARSales": """SELECT S.SaleID,E.BizDate,Sum(L.Qty*L.UnitPrice) AS SignedAmt
        FROM (Sale AS S INNER JOIN SaleLine AS L ON S.SaleID=L.SaleID)
        INNER JOIN LedgerEvent AS E ON S.EventID=E.EventID GROUP BY S.SaleID,E.BizDate""",
    "qARReceipts": """SELECT A.SaleID,E.BizDate,-A.AllocAmount AS SignedAmt
        FROM (ReceiptAlloc AS A INNER JOIN CashReceipt AS R ON A.ReceiptID=R.ReceiptID)
        INNER JOIN LedgerEvent AS E ON R.EventID=E.EventID""",
    "qARReturns": """SELECT R.SaleID,E.BizDate,-Sum(L.AROffset) AS SignedAmt
        FROM (SaleReturn AS R INNER JOIN ReturnLine AS L ON R.ReturnID=L.ReturnID)
        INNER JOIN LedgerEvent AS E ON R.EventID=E.EventID GROUP BY R.SaleID,E.BizDate""",
    "qAREvents": """SELECT SaleID,BizDate,SignedAmt FROM qARSales
        UNION ALL SELECT SaleID,BizDate,SignedAmt FROM qARReceipts
        UNION ALL SELECT SaleID,BizDate,SignedAmt FROM qARReturns""",
    "qARAsOf": """PARAMETERS [pAsOf] DateTime;
        SELECT SaleID,Sum(SignedAmt) AS GrossAR FROM qAREvents
        WHERE BizDate<DateAdd('d',1,DateValue([pAsOf]))
        GROUP BY SaleID HAVING Sum(SignedAmt)<>0""",
    "qStockFacts": """SELECT M.MoveID,M.ProductID,E.BizDate,M.QtyDelta,M.ValueDelta,M.MoveKind
        FROM StockMove AS M INNER JOIN LedgerEvent AS E ON M.EventID=E.EventID""",
    "qStockAsOf": """PARAMETERS [pAsOf] DateTime;
        SELECT ProductID, Sum(QtyDelta) AS QtyOnHand,Sum(ValueDelta) AS StockValue FROM qStockFacts
        WHERE BizDate<DateAdd('d',1,DateValue([pAsOf])) GROUP BY ProductID""",
    "qGLFacts": """SELECT E.EventID,E.BizDate,E.EventKind,E.RequestKey,H.JournalID,L.AccountCode,L.Debit,L.Credit
        FROM (LedgerEvent AS E INNER JOIN JournalHeader AS H ON E.EventID=H.EventID)
        INNER JOIN JournalLine AS L ON H.JournalID=L.JournalID""",
    "qTrialBalance": """PARAMETERS [pAsOf] DateTime;
        SELECT AccountCode,Sum(Debit-Credit) AS DebitNet FROM qGLFacts
        WHERE BizDate<DateAdd('d',1,DateValue([pAsOf])) GROUP BY AccountCode""",
    "qPurchaseReceiptFacts": """SELECT P.SupplierID,R.ReceiptDate AS BizDate, P.POID,
        CCur(RL.ReceivedQty*L.OrderPrice) AS ReceivedValue
        FROM ((GoodsReceipt AS R INNER JOIN GoodsReceiptLine AS RL ON R.GoodsReceiptID=RL.GoodsReceiptID)
        INNER JOIN POLine AS L ON RL.POLineID=L.POLineID) INNER JOIN [PO] AS P ON L.POID=P.POID""",
    "qBillPostingFacts": """SELECT B.SupplierID,E.BizDate,B.BillID,CCur(M.MatchedQty*P.OrderPrice) AS BaseValue,
        CCur(M.MatchedQty*L.BillPrice) AS InvoiceValue FROM (((Bill AS B INNER JOIN BillLine AS L ON B.BillID=L.BillID)
        INNER JOIN BillMatch AS M ON M.BillLineID=L.BillLineID) INNER JOIN POLine AS P ON L.POLineID=P.POLineID)
        INNER JOIN LedgerEvent AS E ON B.EventID=E.EventID""",
    "qBillReversalFacts": """SELECT B.SupplierID,E.BizDate,B.BillID,L.BaseAmount,L.InvoiceAmount
        FROM ((CorrectionHeader AS H INNER JOIN CorrectionLine AS L ON H.CorrectionID=L.CorrectionID)
        INNER JOIN Bill AS B ON H.BillID=B.BillID) INNER JOIN LedgerEvent AS E ON H.EventID=E.EventID""",
    "qAPEvents": """SELECT SupplierID,BizDate,InvoiceValue AS SignedAmt FROM qBillPostingFacts
        UNION ALL SELECT P.SupplierID,P.PaymentDate,-A.AllocAmount FROM Payment AS P INNER JOIN PaymentAlloc AS A ON P.PaymentID=A.PaymentID
        UNION ALL SELECT SupplierID,BizDate,-InvoiceAmount FROM qBillReversalFacts""",
    "qGRNIEvents": """SELECT SupplierID,BizDate,ReceivedValue AS SignedAmt FROM qPurchaseReceiptFacts
        UNION ALL SELECT SupplierID,BizDate,-BaseValue FROM qBillPostingFacts
        UNION ALL SELECT SupplierID,BizDate,BaseAmount FROM qBillReversalFacts""",
    "qAPAsOf": """PARAMETERS [pAsOf] DateTime;
        SELECT SupplierID,Sum(SignedAmt) AS OpenAP FROM qAPEvents WHERE BizDate<DateAdd('d',1,DateValue([pAsOf]))
        GROUP BY SupplierID""",
    "qGRNIAsOf": """PARAMETERS [pAsOf] DateTime;
        SELECT SupplierID,Sum(SignedAmt) AS OpenGRNI FROM qGRNIEvents WHERE BizDate<DateAdd('d',1,DateValue([pAsOf]))
        GROUP BY SupplierID""",
    "qWeeklyDemand": """PARAMETERS [pAsOf] DateTime;
        SELECT ProductID,DateAdd('d',1-Weekday(DateValue(BizDate),2),DateValue(BizDate)) AS WeekStart,
        Sum(-QtyDelta) AS UnitsSold FROM qStockFacts WHERE MoveKind='SaleIssue'
        AND BizDate<DateAdd('d',1,DateValue([pAsOf]))
        GROUP BY ProductID,DateAdd('d',1-Weekday(DateValue(BizDate),2),DateValue(BizDate))""",
}
TABLES += ANALYTICS_TABLES
INDEXES += ANALYTICS_INDEXES
FKS += ANALYTICS_FKS

REPORT_NAMES = ("库存","应收账龄","应付与暂估","三单匹配","销售毛利","银行调节",
                "五项勾稽","试算平衡","凭证分录","坏账准备","逾期迁徙","供应商履约","补货预测","审计预警","操作日志")
ZERO = Decimal("0.00")


# 取截止日次日零点作为不包含的上界，使当天全部业务都被纳入。
# 参数：value；self表示当前服务或控件实例（若有）。
def cutoff(value):
    return day(value) + timedelta(days=1)


# 规范化内容后计算SHA256指纹，用于判断复核依据是否发生变化。
# 参数：value；self表示当前服务或控件实例（若有）。
def digest(value):
    encoded = json.dumps(value, ensure_ascii=False, default=str, separators=(",",":"), sort_keys=True)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


# 按逾期天数选教学账龄档及情景计提率；此矩阵不是自动训练的最终损失率。
# 参数：days；self表示当前服务或控件实例（若有）。
def bucket(days):
    for limit,label,base,stress in [(0,"未到期","0.005","0.015"),(30,"1–30天","0.04","0.08"),
                                    (60,"31–60天","0.10","0.20"),(90,"61–90天","0.22","0.38"),
                                    (10**9,"90天以上","0.40","0.72")]:
        if days <= limit:
            return label,Decimal(base),Decimal(stress)


class Finance(Analytics):
    # 根据业务日期查找会计期间，没有对应期间则拒绝处理。
    # 参数：date；self表示当前服务或控件实例（若有）。
    def _period_for(self, date):
        period = self.one("SELECT * FROM FiscalPeriod WHERE StartDate<=? AND EndDate>=?",day(date),day(date))
        if not period:
            raise RuleError("该业务日没有会计期间。")
        return period

    # 按历史截止日汇总借减贷；资产借余为正，负债贷余通常为负。
    # 参数：date；self表示当前服务或控件实例（若有）。
    def _gl(self, date):
        rows = self.all("SELECT AccountCode,Sum(Debit-Credit) AS NetAmt FROM qGLFacts WHERE BizDate<? GROUP BY AccountCode",cutoff(date))
        return {r["AccountCode"]:money(r["NetAmt"]) for r in rows}

    # 由应收事件汇总原额，再结合销售到期日计算逾期天数。
    # 参数：date；self表示当前服务或控件实例（若有）。
    def _aging(self, date):
        balances = self.all("SELECT SaleID,Sum(SignedAmt) AS GrossAR FROM qAREvents WHERE BizDate<? GROUP BY SaleID HAVING Sum(SignedAmt)<>0 ORDER BY SaleID",cutoff(date))
        sales = {r["SaleID"]:r for r in self.all("SELECT S.SaleID,S.CustomerID,S.DueDate,C.CustomerName FROM Sale AS S INNER JOIN Customer AS C ON S.CustomerID=C.CustomerID")}
        for r in balances:
            s = sales[r["SaleID"]]
            r.update(s)
            r["DaysLate"] = max(0,(day(date)-day(s["DueDate"])).days)
            r["GrossAR"] = money(r["GrossAR"])
        return balances

    # 按截止日聚合商品数量和价值，用于库存报表与核对。
    # 参数：date；self表示当前服务或控件实例（若有）。
    def _stock_rows(self,date):
        return self.all("SELECT ProductID,Sum(QtyDelta) AS QtyOnHand,Sum(ValueDelta) AS StockValue FROM qStockFacts WHERE BizDate<? GROUP BY ProductID ORDER BY ProductID",cutoff(date))

    # 分别累计收货、确认发票、付款及反向票，区分暂估与应付。
    # 参数：date；self表示当前服务或控件实例（若有）。
    def _purchase_totals(self,date):
        receipts = self.all("""SELECT P.SupplierID,Sum(RL.ReceivedQty*L.OrderPrice) AS AmountTotal
          FROM ((GoodsReceipt AS R INNER JOIN GoodsReceiptLine AS RL ON R.GoodsReceiptID=RL.GoodsReceiptID)
          INNER JOIN POLine AS L ON RL.POLineID=L.POLineID) INNER JOIN [PO] AS P ON L.POID=P.POID
          WHERE R.ReceiptDate<? GROUP BY P.SupplierID""",cutoff(date))
        billed = self.all("""SELECT B.SupplierID, Sum(M.MatchedQty*P.OrderPrice) AS PurchaseValue,
            Sum(M.MatchedQty*L.BillPrice) AS BilledValue FROM (((Bill AS B INNER JOIN BillLine AS L ON B.BillID=L.BillID)
            INNER JOIN BillMatch AS M ON M.BillLineID=L.BillLineID) INNER JOIN POLine AS P ON L.POLineID=P.POLineID)
            INNER JOIN LedgerEvent AS E ON B.EventID=E.EventID WHERE E.BizDate<? GROUP BY B.SupplierID""",cutoff(date))
        paid = self.all("""SELECT P.SupplierID, Sum(A.AllocAmount) AS AmountTotal FROM Payment AS P
            INNER JOIN PaymentAlloc AS A ON P.PaymentID=A.PaymentID WHERE P.PaymentDate<? GROUP BY P.SupplierID""",cutoff(date))
        totals = defaultdict(lambda:[ZERO,ZERO])
        for r in receipts: totals[r["SupplierID"]][0] += money(r["AmountTotal"])
        for r in billed:
            totals[r["SupplierID"]][0] -= money(r["PurchaseValue"])
            totals[r["SupplierID"]][1] += money(r["BilledValue"])
        for r in paid: totals[r["SupplierID"]][1] -= money(r["AmountTotal"])
        reversed_rows=self.all("""SELECT B.SupplierID,Sum(L.BaseAmount) AS RestoredBase,Sum(L.InvoiceAmount) AS ReversedBill
            FROM ((CorrectionHeader AS H INNER JOIN CorrectionLine AS L ON H.CorrectionID=L.CorrectionID)
            INNER JOIN Bill AS B ON H.BillID=B.BillID) INNER JOIN LedgerEvent AS E ON H.EventID=E.EventID
            WHERE E.BizDate<? GROUP BY B.SupplierID""",cutoff(date))
        for r in reversed_rows:
            totals[r["SupplierID"]][0]+=money(r["RestoredBase"])
            totals[r["SupplierID"]][1]-=money(r["ReversedBill"])
        return totals

    # 按逐单原额和账龄加权情景率计算目标准备，不减少客户应偿还的原额。
    # 参数：date；self表示当前服务或控件实例（若有）。
    def _ecl_details(self,date):
        details = []
        for r in self._aging(date):
            if r["GrossAR"] <= 0:
                raise RuleError("销售单应收出现负数，请先检查退款及核销。")
            _, base, stress = bucket(r["DaysLate"])
            rate = base*Decimal("0.75") + stress*Decimal("0.25")
            details.append((r["SaleID"],r["CustomerID"],r["DaysLate"],r["GrossAR"],base,stress,rate,money(r["GrossAR"]*rate)))
        return details

    # 跟踪相邻月末同批欠款的收款、退货和账龄去向；逾期迁徙不等于实际坏账。
    # 参数：asof；self表示当前服务或控件实例（若有）。
    def _migration_report(self,asof):
        """Track opening invoices between two completed month ends; late payment is not default."""
        headers=["观测月末","原账龄","流向","涉及销售单数","期初同档原额","转移金额","金额占比","说明"]
        periods=self.all("SELECT StartDate,EndDate FROM FiscalPeriod WHERE EndDate<? ORDER BY EndDate",cutoff(asof))
        results=[]
        for origin,destination in zip(periods,periods[1:]):
            start,end=day(origin["EndDate"]),day(destination["EndDate"])
            if day(destination["StartDate"])!=start+timedelta(days=1):
                continue
            before=self._aging(start)
            after={r["SaleID"]:r for r in self._aging(end)}
            flows=defaultdict(dict)
            for query,kind in [("qARReceipts","收到货款"),("qARReturns","退货抵欠")]:
                rows=self.all(f"SELECT SaleID,Sum(SignedAmt) AS AppliedAmt FROM {query} WHERE BizDate>=? AND BizDate<? GROUP BY SaleID",cutoff(start),cutoff(end))
                for row in rows:
                    flows[row["SaleID"]][kind]=-money(row["AppliedAmt"])
            totals=defaultdict(lambda:ZERO)
            transitions=defaultdict(lambda:[ZERO,set()])
            for inv in before:
                sale=inv["SaleID"];gross=inv["GrossAR"];prior=bucket(inv["DaysLate"])[0]
                if gross<=0: continue
                parts=dict(flows.get(sale,{}))
                if sale in after:
                    parts[bucket(after[sale]["DaysLate"])[0]]=after[sale]["GrossAR"]
                if sum(parts.values(),ZERO)!=gross:
                    raise RuleError(f"销售单 {sale} 的迁徙金额与期初余额不符，请复核核销及退货。")
                totals[prior]+=gross
                for target,amt in parts.items():
                    if amt>0:
                        cell=transitions[prior,target]
                        cell[0]+=amt; cell[1].add(sale)
            pair=f"{start:%Y-%m} → {end:%Y-%m}"
            for (prior,target),(amt,sales) in sorted(transitions.items()):
                results.append((pair,prior,target,len(sales),totals[prior],amt,f"{amt/totals[prior]:.2%}",
                                "实际账套金额分流；逾期不等于最终损失"))
        if not results:
            results.append(("样本不足","—","—",0,None,None,"—","至少需相邻两个月末且期初有未清销售单。计提沿用经批准准备矩阵。"))
        return headers,results

    # 读取截止日已生效的批准信用快照，不使用未来风险结果。
    # 参数：customer、asof；self表示当前服务或控件实例（若有）。
    def credit_rate_asof(self,customer,asof):
        row = self.one("SELECT TOP 1 ProvisionRate FROM CreditSnapshot WHERE CustomerID=? AND EffectiveAt<? ORDER BY EffectiveAt DESC,SnapshotID DESC",int(customer),cutoff(asof))
        return Decimal(str(row["ProvisionRate"])) if row else ZERO

    # 会计保存减值输入、逐单测算及指纹，等待独立批准。
    # 参数：actor、date、request_key；self表示当前服务或控件实例（若有）。
    # @action负责共同授权与事务边界；函数内异常会向外传播，撤销本次尚未提交的业务写入。
    @action("会计")
    def prepare_ecl(self,actor,date,request_key=None):
        period = self._period_for(date)
        if day(date)!=day(period["EndDate"]): raise RuleError("须选择该会计期间最后一天。")
        details = self._ecl_details(date)
        fingerprint = digest(details)
        old = self.one("SELECT TOP 1 RunID FROM ECLRun WHERE PeriodID=? AND InputHash=? ORDER BY RunID DESC",period["PeriodID"],fingerprint)
        # A previously approved calculation can be reused only if it is still the latest approved run.
        latest = self.scalar("SELECT Max(RunID) FROM ECLRun WHERE PeriodID=? AND RunStatus='Posted'",period["PeriodID"]) or 0
        if old and old["RunID"] >= latest: return old["RunID"]
        total = sum((r[-1] for r in details),ZERO)
        run = self.insert("ECLRun",PeriodID=period["PeriodID"],AsOfDate=day(date),PreparedBy=actor,InputHash=fingerprint,
                          ModelVersion="教学准备矩阵 v1",TargetAmount=total,Adjustment=ZERO,RunStatus="Prepared")
        for sale,customer,days,amount,base,stress,rate,allow in details:
            self.insert("ECLLine",RunID=run,SaleID=sale,CustomerID=customer,DaysLate=days,GrossAR=amount,
                        BaseRate=float(base),StressRate=float(stress),LossRate=float(rate),Allowance=allow)
        return run

    # 审批时重新验证输入未变，只按目标准备与已有准备之差记调整分录。
    # 参数：actor、date、run_id、request_key；self表示当前服务或控件实例（若有）。
    # @action负责共同授权与事务边界；函数内异常会向外传播，撤销本次尚未提交的业务写入。
    @action("经理")
    def post_ecl(self,actor,date,run_id,request_key=None):
        run = self.one("SELECT * FROM ECLRun WHERE RunID=?",int(run_id))
        if not run or day(run["AsOfDate"])!=day(date): raise RuleError("请核对运行编号及期末日期。")
        if run["RunStatus"]=="Posted": return run["RunID"]
        if run["PreparedBy"]==actor: raise RuleError("准备人与批准人须不同。")
        details = self._ecl_details(date)
        if digest(details)!=run["InputHash"]: raise RuleError("输入已改变。请会计重新生成测算，再由经理批准。")
        delta = money(run["TargetAmount"])+self._gl(date).get("ALLOW",ZERO)
        ev = None
        if delta:
            ev=self.event("ECL",actor,date)
            lines=[("ECL",delta,ZERO),("ALLOW",ZERO,delta)] if delta>0 else [("ALLOW",-delta,ZERO),("ECL",ZERO,-delta)]
            self.journal(ev,lines)
        clients=defaultdict(list)
        for row in details: clients[row[1]].append(row)
        for cust in self.all("SELECT CustomerID,CreditLimit FROM Customer"):
            exposure=clients[cust["CustomerID"]]
            rate=max((r[6] for r in exposure),default=ZERO)
            frozen=any(r[2]>30 for r in exposure) or rate>=Decimal(".10")
            risk="高" if frozen else "中" if rate>=Decimal(".05") else "低"
            limit=ZERO if frozen else money(cust["CreditLimit"])*(Decimal(".75") if risk=="中" else 1)
            self.insert("CreditSnapshot",RunID=run["RunID"],CustomerID=cust["CustomerID"],EffectiveAt=day(date),
                        RiskRating=risk,ProvisionRate=float(rate),EffectiveLimit=money(limit))
            self.update("Customer","CustomerID",cust["CustomerID"],RiskRating=risk,ProvisionRate=float(rate))
        self.update("ECLRun","RunID",run["RunID"],RunStatus="Posted",ApprovedBy=actor,EventID=ev,Adjustment=delta)
        return run["RunID"]

    # 汇集截止日前账面收付事实，作为银行核对的账面依据。
    # 参数：date；self表示当前服务或控件实例（若有）。
    def _cash_records(self,date):
        result=[]
        for table,ref,amount,sign,kind in [
            ("CashReceipt","ReferenceNo","Amount",1,"收款"),
            ("Payment","BankRef","PayAmount",-1,"供应商付款"),
            ("CustomerRefund","ReferenceNo","Amount",-1,"客户退款"),
        ]:
            sql=f"""SELECT E.EventID,E.BizDate,E.EmployeeID,T.[{ref}] AS BankRef,T.[{amount}] AS CashAmount
                    FROM [{table}] AS T INNER JOIN LedgerEvent AS E ON T.EventID=E.EventID
                    WHERE E.BizDate<? ORDER BY E.EventID"""
            for r in self.all(sql,cutoff(date)):
                r["SignedAmount"]=sign*money(r["CashAmount"])
                r["Kind"]=kind
                result.append(r)
        return sorted(result,key=lambda r:r["EventID"])

    # 整理银行流水、账面资金和未达项，供自动匹配及复核使用。
    # 参数：date；self表示当前服务或控件实例（若有）。
    def _bank_state(self,date):
        statement=self.one("SELECT TOP 1 * FROM BankStatement WHERE AsOfDate<? ORDER BY AsOfDate DESC",cutoff(date))
        if not statement or day(statement["AsOfDate"])!=day(date):
            return None,[],[],None
        # All clearing lines up to the selected statement date participate; a prior in-transit
        # transaction can therefore clear in a later month without changing the earlier report.
        bank=self.all("""SELECT B.BankLineID,B.ClearedOn,B.BankRef,B.SignedAmount FROM BankLine AS B
            INNER JOIN BankStatement AS S ON S.StatementID=B.StatementID WHERE S.AsOfDate<?
            ORDER BY B.BankLineID""",cutoff(date))
        matches=self.all("SELECT BankLineID,EventID FROM BankMatch WHERE ReviewDate<?",cutoff(date))
        ids={r["BankLineID"] for r in bank}
        cleared={r["EventID"] for r in matches if r["BankLineID"] in ids}
        linked={r["BankLineID"] for r in matches}
        books=self._cash_records(date)
        pending=[r for r in books if r["EventID"] not in cleared]
        unexplained=[r for r in bank if r["BankLineID"] not in linked]
        adjusted=money(statement["ClosingAmount"])+sum((r["SignedAmount"] for r in pending),ZERO)
        return statement,pending,unexplained,adjusted

    # 在有依据时人工关联不同参考号，核验金额方向及占用状态，不改账面金额。
    # 参数：actor、date、bank_line_id、event_id、note、request_key；self表示当前服务或控件实例（若有）。
    # @action负责共同授权与事务边界；函数内异常会向外传播，撤销本次尚未提交的业务写入。
    @action("会计")
    def manual_bank_match(self,actor,date,bank_line_id,event_id,note,request_key=None):
        """Pair differing reference strings only with supporting evidence and exact signed money."""
        statement,pending,unexplained,_=self._bank_state(date)
        if not statement: raise RuleError("请先导入该截止日对账单。")
        line=next((r for r in unexplained if r["BankLineID"]==int(bank_line_id)),None)
        book=next((r for r in pending if r["EventID"]==int(event_id)),None)
        if not line or not book: raise RuleError("请选择银行调节表中的待查银行行号和未达收付事件号。")
        note=str(note or "").strip()
        if not 4<=len(note)<=150: raise RuleError("请写4至150字的核对证据或银行回单编号。")
        if money(line["SignedAmount"])!=book["SignedAmount"]: raise RuleError("银行金额和收付方向必须与所选事件完全一致。")
        if day(book["BizDate"])>day(line["ClearedOn"]): raise RuleError("银行清算日期早于账面业务日，请核查录入日期。")
        if book["EmployeeID"]==actor: raise RuleError("经办人不得复核本人的收付。")
        match=self.insert("BankMatch",BankLineID=line["BankLineID"],EventID=book["EventID"],ReviewedBy=actor,ReviewDate=day(date))
        self.audit(actor,"BankMatchEvidence","OK",f"银行行#{bank_line_id}，事件#{event_id}。{note}",self.current_key)
        return match

    # 校验银行期初、期末及流水，防止重复导入和不一致对账单。
    # 参数：actor、date、opening、closing、rows、request_key；self表示当前服务或控件实例（若有）。
    # @action负责共同授权与事务边界；函数内异常会向外传播，撤销本次尚未提交的业务写入。
    @action("会计")
    def import_bank(self,actor,date,opening,closing,rows,request_key=None):
        period=self._period_for(date)
        if day(date)!=day(period["EndDate"]): raise RuleError("对账单截止日须为会计期末。")
        lines=[]
        references=set()
        try:
            opening,closing=money(opening),money(closing)
            parsed=[(cleared,str(ref).strip(),money(amount)) for cleared,ref,amount in rows]
        except (InvalidOperation,ValueError,TypeError) as exc:
            raise RuleError("流水需有本期日期、有效参考号和非零带符号金额。") from exc
        for cleared,ref,amount in parsed:
            if not ref or len(ref)>60 or not amount or not day(period["StartDate"])<=day(cleared)<=day(date):
                raise RuleError("流水需有本期日期、有效参考号和非零带符号金额。")
            key=(ref.casefold(),amount>0)
            if key in references: raise RuleError("同一文件含重复流水号，请核对原始对账单。")
            references.add(key)
            lines.append((day(cleared),ref,amount))
        normalized=sorted(lines)
        if opening+sum((r[2] for r in lines),ZERO)!=closing:
            raise RuleError("对账单期初加全部流水与期末不同。")
        exists=self.one("SELECT * FROM BankStatement WHERE AsOfDate=?",day(date))
        if exists:
            prior=sorted((day(r["ClearedOn"]),r["BankRef"],money(r["SignedAmount"])) for r in self.all(
                "SELECT ClearedOn,BankRef,SignedAmount FROM BankLine WHERE StatementID=?",exists["StatementID"]))
            if money(exists["OpeningAmount"])==opening and money(exists["ClosingAmount"])==closing and prior==normalized:
                return exists["StatementID"]
            raise RuleError("本期已有内容不同的原始对账单，请核实后再导入。")
        previous=self.one("SELECT TOP 1 ClosingAmount FROM BankStatement WHERE AsOfDate<? ORDER BY AsOfDate DESC",day(date))
        if previous and money(previous["ClosingAmount"])!=opening:
            raise RuleError("本期银行期初与上期对账单期末不符。")
        for _,ref,amount in normalized:
            old=self.all("SELECT SignedAmount FROM BankLine WHERE BankRef=?",ref)
            if any((money(r["SignedAmount"])>0)==(amount>0) for r in old): raise RuleError("历史对账单已存在同方向参考号："+ref)
        statement=self.insert("BankStatement",FromDate=day(period["StartDate"]),AsOfDate=day(date),OpeningAmount=opening,ClosingAmount=closing)
        for cleared,ref,amount in normalized:
            self.insert("BankLine",StatementID=statement,ClearedOn=cleared,BankRef=ref,SignedAmount=amount)
        return statement

    # 保存当前未达清单的复核指纹；之后清单变化则需要重新复核。
    # 参数：actor、date、request_key；self表示当前服务或控件实例（若有）。
    # @action负责共同授权与事务边界；函数内异常会向外传播，撤销本次尚未提交的业务写入。
    @action("会计")
    def review_bank(self,actor,date,request_key=None):
        statement,pending,unexplained,_=self._bank_state(date)
        if not statement: raise RuleError("请先导入所选期末的完整银行对账单。")
        index=defaultdict(list)
        for row in pending: index[(row["BankRef"].strip().casefold(),row["SignedAmount"])].append(row)
        for line in unexplained:
            candidates=index[(line["BankRef"].strip().casefold(),money(line["SignedAmount"]))]
            if len(candidates)!=1: raise RuleError("无法唯一匹配银行流水："+line["BankRef"]+"。请先核实业务收入或支出。")
            book=candidates.pop()
            if book["EmployeeID"]==actor: raise RuleError("出纳不能复核本人收付款。")
            if day(book["BizDate"])>day(line["ClearedOn"]): raise RuleError("银行清算日期早于账面业务日，请核查。")
            self.insert("BankMatch",BankLineID=line["BankLineID"],EventID=book["EventID"],ReviewedBy=actor,ReviewDate=day(date))
        statement,pending,unexplained,adjusted=self._bank_state(date)
        if unexplained or adjusted!=self._gl(date).get("BANK",ZERO): raise RuleError("银行调节仍有差异，不能签核。")
        self.update("BankStatement","StatementID",statement["StatementID"],ReviewedBy=actor,ReviewStamp=digest([(r["EventID"],r["SignedAmount"]) for r in pending]))
        return statement["StatementID"]

    # 由业务明细与总账分别取数，输出应收、应付、暂估、库存及调节银行差额。
    # 参数：date；self表示当前服务或控件实例（若有）。
    def _controls(self,date):
        gl=self._gl(date)
        purchase=self._purchase_totals(date)
        _,_,unknown,bank=self._bank_state(date)
        return [
            ("应收",sum((r["GrossAR"] for r in self._aging(date)),ZERO),gl.get("AR",ZERO)),
            ("应付",sum((r[1] for r in purchase.values()),ZERO),-gl.get("AP",ZERO)),
            ("暂估",sum((r[0] for r in purchase.values()),ZERO),-gl.get("GRNI",ZERO)),
            ("库存",sum((money(r["StockValue"]) for r in self._stock_rows(date)),ZERO),gl.get("INV",ZERO)),
            ("调节后银行",None if unknown else bank,gl.get("BANK",ZERO)),
        ]

    # 找出已有价差但未完成分配或反向处理的票据，供关账拦截。
    # 参数：date；self表示当前服务或控件实例（若有）。
    def _ppv_unresolved(self,date):
        rows=self.all("""SELECT B.BillID,P.ProductID,Sum(M.PPVAmount) AS VarianceTotal
                FROM (((Bill AS B INNER JOIN BillLine AS L ON B.BillID=L.BillID)
                INNER JOIN BillMatch AS M ON M.BillLineID=L.BillLineID)
                INNER JOIN LedgerEvent AS E ON B.EventID=E.EventID) INNER JOIN POLine AS P ON P.POLineID=L.POLineID
                WHERE E.BizDate<? GROUP BY B.BillID,P.ProductID HAVING Sum(M.PPVAmount)<>0""",cutoff(date))
        cleared=set()
        for table in ["CostAdjustment","CorrectionHeader"]:
            cleared.update(r["BillID"] for r in self.all(f"SELECT H.BillID FROM [{table}] AS H INNER JOIN LedgerEvent AS E ON H.EventID=E.EventID WHERE E.BizDate<?",cutoff(date)))
        return [r for r in rows if r["BillID"] not in cleared]

    # 重新校验勾稽、银行、减值、价差及凭证完整性，通过后锁定期间。
    # 参数：actor、date、request_key；self表示当前服务或控件实例（若有）。
    # @action负责共同授权与事务边界；函数内异常会向外传播，撤销本次尚未提交的业务写入。
    @action("经理")
    def close_period(self,actor,date,request_key=None):
        period=self._period_for(date)
        if day(date)!=day(period["EndDate"]): raise RuleError("请选择本期最后一天。")
        if self.scalar("SELECT Count(*) FROM FiscalPeriod WHERE EndDate<? AND PeriodStatus<>'Closed'",day(period["StartDate"])):
            raise RuleError("请先复核并锁定以前的会计期间。")
        checks=self._controls(date)
        if any(x is None or x!=y for _,x,y in checks): raise RuleError("五项勾稽尚未全部通过，请查看五项勾稽和银行调节。")
        st,pending,unknown,_=self._bank_state(date)
        if not st["ReviewedBy"] or unknown or st["ReviewStamp"]!=digest([(r["EventID"],r["SignedAmount"]) for r in pending]):
            raise RuleError("银行流水或未达清单有变动，需要会计重新复核。")
        approved=self.one("SELECT TOP 1 * FROM ECLRun WHERE PeriodID=? AND RunStatus='Posted' ORDER BY RunID DESC",period["PeriodID"])
        if not approved or approved["InputHash"]!=digest(self._ecl_details(date)) or money(approved["TargetAmount"])!=-self._gl(date).get("ALLOW",ZERO):
            raise RuleError("本期须完成与最新应收一致的坏账准备测算及审批。")
        if self._ppv_unresolved(date): raise RuleError("存在尚未处置的采购价格差异。")
        if self.scalar("SELECT Count(*) FROM CorrectionHeader WHERE CorrectionStatus='Proposed' AND ProposedDate<?",cutoff(date)):
            raise RuleError("存在已提出、尚未由经理复核的供方发票纠错。")
        if sum(self._gl(date).values(),ZERO)!=0: raise RuleError("试算表不平衡。")
        if self.one("SELECT EventID FROM qGLFacts WHERE BizDate<? GROUP BY EventID HAVING Sum(Debit-Credit)<>0",cutoff(date)):
            raise RuleError("存在借贷不平衡的单张凭证。")
        orphan=self.scalar("SELECT Count(*) FROM LedgerEvent AS E LEFT JOIN JournalHeader AS H ON E.EventID=H.EventID WHERE E.BizDate<? AND H.JournalID IS NULL",cutoff(date))
        if orphan: raise RuleError("有已过账事件缺少凭证。")
        for label,subledger,ledger in checks:
            self.insert("CloseReview",PeriodID=period["PeriodID"],CheckName=label,Subledger=subledger,Ledger=ledger,CheckedBy=actor,CheckedAt=day(date))
        self.update("FiscalPeriod","PeriodID",period["PeriodID"],PeriodStatus="Closed")
        return period["PeriodID"]

    # 根据承诺日前足额到货及首批足额情况评分，小样本需谨慎解释。
    # 参数：date；self表示当前服务或控件实例（若有）。
    def _supplier_scores(self,date):
        orders=self.all("""SELECT P.SupplierID,L.POLineID,L.OrderQty,L.PromisedDate FROM [PO] AS P
            INNER JOIN POLine AS L ON P.POID=L.POID WHERE P.ApprovedAt<? AND L.PromisedDate<? AND P.POStatus<>'Cancelled'""",cutoff(date),cutoff(date))
        receipts=defaultdict(list)
        for r in self.all("""SELECT L.POLineID,L.ReceivedQty,R.ReceiptDate,R.GoodsReceiptID FROM GoodsReceipt AS R
             INNER JOIN GoodsReceiptLine AS L ON R.GoodsReceiptID=L.GoodsReceiptID WHERE R.ReceiptDate<?
             ORDER BY R.ReceiptDate,R.GoodsReceiptID""",cutoff(date)):
            receipts[r["POLineID"]].append(r)
        groups=defaultdict(lambda:[0,0,0])
        for order in orders:
            target=order["OrderQty"]
            batches=receipts[order["POLineID"]]
            g=groups[order["SupplierID"]]
            g[0]+=1
            g[1]+=int(sum(r["ReceivedQty"] for r in batches if day(r["ReceiptDate"])<=day(order["PromisedDate"]))>=target)
            g[2]+=int(bool(batches) and batches[0]["ReceivedQty"]>=target)
        return [(k,n,f"{ontime/n:.0%}",f"{full/n:.0%}",round((60*ontime+40*full)/n,2),"样本少于5行" if n<5 else "可复核")
                for k,(n,ontime,full) in sorted(groups.items())]

    # 用明确规则产生待调查预警，指纹防重复；候选异常不等于已经证实舞弊。
    # 参数：actor、date、request_key；self表示当前服务或控件实例（若有）。
    # @action负责共同授权与事务边界；函数内异常会向外传播，撤销本次尚未提交的业务写入。
    @action("会计","经理")
    def scan_audit(self,actor,date,request_key=None):
        orders=self.all("""SELECT P.POID,P.SupplierID,P.ClaimedBy,P.PODate,Sum(L.OrderQty*L.OrderPrice) AS TotalAmt
           FROM [PO] AS P INNER JOIN POLine AS L ON P.POID=L.POID WHERE P.PODate<? AND P.ClaimedBy Is Not Null
           GROUP BY P.POID,P.SupplierID,P.ClaimedBy,P.PODate ORDER BY P.PODate,P.POID""",cutoff(date))
        findings=[]
        for i,end in enumerate(orders):
            if money(end["TotalAmt"])>=500: continue
            window=[r for r in orders[:i+1] if r["SupplierID"]==end["SupplierID"] and r["ClaimedBy"]==end["ClaimedBy"]
                    and 0< money(r["TotalAmt"])<500 and (day(end["PODate"])-day(r["PODate"])).days<7]
            total=sum((money(r["TotalAmt"]) for r in window),ZERO)
            if total>500 and len(window)>1:
                ids=[r["POID"] for r in window]
                findings.append(("SPLIT",ids,f"同人同供方7天内订单 {ids}，单笔均小于500，合计 {total}。请复核用途及审批。"))
        for r in self.all("""SELECT E.EventID FROM LedgerEvent AS E LEFT JOIN JournalHeader AS H ON E.EventID=H.EventID
                  WHERE E.BizDate<? AND H.JournalID Is Null""",cutoff(date)):
            findings.append(("MISSING_JOURNAL",[r["EventID"]],f"事件 {r['EventID']} 没有凭证。"))
        for r in self.all("""SELECT EventID,Sum(Debit-Credit) AS Diff FROM qGLFacts WHERE BizDate<?
                    GROUP BY EventID HAVING Sum(Debit-Credit)<>0""",cutoff(date)):
            findings.append(("UNBALANCED",[r["EventID"]],f"事件 {r['EventID']} 借贷差额 {r['Diff']}。"))
        # AuditLog keeps the actual clock time, so rejected attempts are reviewed whenever the scan runs.
        for r in self.all("SELECT LogID,ActionName,Detail FROM AuditLog WHERE Outcome='Rejected' ORDER BY LogID"):
            findings.append(("REJECTED",[r["LogID"]],f"操作日志 {r['LogID']}：{r['ActionName']}，{r['Detail']}"))
        count=0
        for code,evidence,reason in findings:
            key=digest([code,evidence,"v1"])
            if self.scalar("SELECT Count(*) FROM AuditCase WHERE CaseKey=?",key): continue
            self.insert("AuditCase",CaseKey=key,RuleCode=code,EvidenceText=reason[:250],FoundAt=day(date),CaseStatus="Open")
            count+=1
        return count

    # 保存人工调查结论与经办人，结案不等于修改原始业务事实。
    # 参数：actor、date、case_id、note、request_key；self表示当前服务或控件实例（若有）。
    # @action负责共同授权与事务边界；函数内异常会向外传播，撤销本次尚未提交的业务写入。
    @action("会计","经理")
    def resolve_audit(self,actor,date,case_id,note,request_key=None):
        case=self.one("SELECT * FROM AuditCase WHERE CaseID=?",int(case_id))
        if not case or day(case["FoundAt"])>day(date): raise RuleError("预警不存在或复核日期过早。")
        note=str(note).strip()
        if not 2<=len(note)<=250: raise RuleError("请写2至250字的调查结论。")
        if case["CaseStatus"]!="Open": raise RuleError("该项已结案。")
        self.update("AuditCase","CaseID",int(case_id),CaseStatus="Closed",ResolvedBy=actor,ResolutionText=note,ResolvedAt=day(date))
        return int(case_id)

    # 用途由下方原有说明和实现定义；该入口负责本模块中的 report 步骤。
    # 参数：name、asof；self表示当前服务或控件实例（若有）。
    def report(self,name,asof):
        end=cutoff(asof)
        if name=="库存":
            products={r["ProductID"]:r["ProductName"] for r in self.all("SELECT ProductID, ProductName FROM Product")}
            return ["商品ID","商品","在手数量","账面金额","移动均价"],[(r["ProductID"],products[r["ProductID"]],int(r["QtyOnHand"]),money(r["StockValue"]),
                    money(r["StockValue"]/int(r["QtyOnHand"])) if r["QtyOnHand"] else ZERO) for r in self._stock_rows(asof)]
        if name=="应收账龄":
            return ["销售单","客户","到期日","逾期天数","账龄","应收原额"],[(r["SaleID"],r["CustomerName"],str(r["DueDate"])[:10],r["DaysLate"],
                    bucket(r["DaysLate"])[0],r["GrossAR"]) for r in self._aging(asof)]
        if name=="逾期迁徙": return self._migration_report(asof)
        if name=="应付与暂估":
            return ["供应商ID","收货暂估","应付未清"],[(k,*v) for k,v in sorted(self._purchase_totals(asof).items())]
        if name=="三单匹配":
            rows=self.all("""SELECT B.BillID,B.VendorRef,L.POLineID,L.BillQty,L.BillPrice,P.OrderPrice,B.ReasonText,E.BizDate
                FROM ((Bill AS B INNER JOIN BillLine AS L ON B.BillID=L.BillID)
                INNER JOIN POLine AS P ON L.POLineID=P.POLineID) LEFT JOIN LedgerEvent AS E ON B.EventID=E.EventID
                WHERE B.BillDate<? ORDER BY B.BillID,L.BillLineID""",end)
            reversed_bills={r["BillID"] for r in self.all("SELECT H.BillID FROM CorrectionHeader AS H INNER JOIN LedgerEvent AS E ON H.EventID=E.EventID WHERE E.BizDate<?",end)}
            result=[]
            for r in rows:
                quantity=self.scalar("""SELECT Sum(L.ReceivedQty) FROM GoodsReceipt AS H INNER JOIN GoodsReceiptLine AS L
                     ON H.GoodsReceiptID=L.GoodsReceiptID WHERE L.POLineID=? AND H.ReceiptDate<?""",r["POLineID"],end)
                posted=r["BizDate"] is not None and day(r["BizDate"])<end
                result.append((r["BillID"],r["VendorRef"],r["POLineID"],r["BillQty"],quantity,r["OrderPrice"],r["BillPrice"],
                               "已冲销" if r["BillID"] in reversed_bills else "已确认" if posted else "待确认（截至该日）",
                               money((r["BillPrice"]-r["OrderPrice"])*r["BillQty"]) if posted and r["BillID"] not in reversed_bills else ZERO))
            return ["发票ID","发票号","订单行","票量","累计实收","订单价","发票价","截止日状态","确认价差"],result
        if name=="销售毛利":
            ss=self.all("""SELECT L.ProductID,Sum(L.Qty*L.UnitPrice) AS Revenue,Sum(L.CostAmount) AS SaleCost
                    FROM (SaleLine AS L INNER JOIN Sale AS S ON L.SaleID=S.SaleID) INNER JOIN LedgerEvent AS E ON S.EventID=E.EventID
                    WHERE E.BizDate<? GROUP BY L.ProductID""",end)
            rr=self.all("""SELECT S.ProductID,Sum(L.ReturnAmount) AS Ret,Sum(L.CostRestored) AS CostRestored
                    FROM ((ReturnLine AS L INNER JOIN SaleLine AS S ON L.SaleLineID=S.SaleLineID)
                    INNER JOIN SaleReturn AS R ON L.ReturnID=R.ReturnID) INNER JOIN LedgerEvent AS E ON R.EventID=E.EventID
                    WHERE E.BizDate<? GROUP BY S.ProductID""",end)
            returns={r["ProductID"]:r for r in rr}
            ppv={r["ProductID"]:money(r["AllocatedCost"]) for r in self.all("""SELECT L.ProductID,Sum(L.COGSShare) AS AllocatedCost
                  FROM (CostAdjustmentLine AS L INNER JOIN CostAdjustment AS A ON L.AdjustmentID=A.AdjustmentID)
                  INNER JOIN LedgerEvent AS E ON A.EventID=E.EventID WHERE E.BizDate<? GROUP BY L.ProductID""",end)}
            by_product={r["ProductID"]:r for r in ss}
            result=[]
            for pid in sorted(by_product.keys()|ppv.keys()):
                s=by_product.get(pid,{"ProductID":pid,"Revenue":ZERO,"SaleCost":ZERO})
                r=returns.get(s["ProductID"],{})
                revenue=money(s["Revenue"])-money(r.get("Ret",0))
                cost=money(s["SaleCost"])-money(r.get("CostRestored",0))+ppv.get(pid,ZERO)
                result.append((pid,revenue,cost,revenue-cost,f"{(revenue-cost)/revenue:.2%}" if revenue else "—"))
            return ["商品ID","净销售","净成本（含分摊PPV）","毛利","毛利率"],result
        if name=="银行调节":
            st,pending,unknown,adj=self._bank_state(asof)
            if not st: return ["项目","参考号 / 说明","金额"],[("缺少当日对账单","请选择银行对账单的截止日",None)]
            rows=[("对账单期末","原始银行对账单",money(st["ClosingAmount"]))]
            rows += [("未达："+r["Kind"],f"事件 #{r['EventID']} · {r['BankRef']}",r["SignedAmount"]) for r in pending]
            rows += [("银行侧待查",f"银行行 #{r['BankLineID']} · {r['BankRef']}",money(r["SignedAmount"])) for r in unknown]
            rows += [("调节后银行","待查流水需先核对" if unknown else "原始期末＋未达收付",adj),("总账银行","BANK",self._gl(asof).get("BANK",ZERO))]
            return ["项目","参考号 / 说明","金额"],rows
        if name=="五项勾稽":
            return ["核对项目","独立业务明细","总账余额","差额（明细－总账）"],[(k,x,y,x-y if x is not None else "待银行复核") for k,x,y in self._controls(asof)]
        if name=="试算平衡":
            net=self._gl(asof); rows=[]
            for a in self.all("SELECT AccountCode,AccountName FROM GLAccount ORDER BY AccountCode"):
                x=net.get(a["AccountCode"],ZERO)
                rows.append((a["AccountCode"],a["AccountName"],max(x,ZERO),max(-x,ZERO)))
            rows.append(("","合计",sum(r[2] for r in rows),sum(r[3] for r in rows)))
            return ["科目号","名称","借方余额","贷方余额"],rows
        if name=="凭证分录":
            rows=self.all("SELECT * FROM qGLFacts WHERE BizDate<? ORDER BY EventID,JournalID,AccountCode",end)
            return ["事件","凭证","业务日","类型","科目","借方","贷方","请求号"],[(r["EventID"],r["JournalID"],str(r["BizDate"])[:10],r["EventKind"],r["AccountCode"],r["Debit"],r["Credit"],r["RequestKey"]) for r in rows]
        if name=="坏账准备":
            rows=self.all("""SELECT R.RunID,R.AsOfDate,R.RunStatus,R.EventID,L.SaleID,L.GrossAR,L.LossRate,L.Allowance FROM ECLRun AS R
                LEFT JOIN ECLLine AS L ON R.RunID=L.RunID WHERE R.AsOfDate<? ORDER BY R.RunID,L.SaleID""",end)
            return ["运行","测算日","状态","事件","销售单","原额","计提率","目标准备"],[(r["RunID"],str(r["AsOfDate"])[:10],r["RunStatus"],r["EventID"],r["SaleID"],r["GrossAR"],f"{r['LossRate']:.2%}" if r["LossRate"] is not None else "—",r["Allowance"]) for r in rows]
        if name=="供应商履约": return ["供应商ID","到期行数","准时完整率","首批足额率","评分","样本提示"],self._supplier_scores(asof)
        if name=="补货预测": return self.forecast_report(asof)
        if name=="审计预警":
            rows=self.all("SELECT * FROM AuditCase WHERE FoundAt<? ORDER BY CaseID DESC",end)
            return ["预警号","规则","证据","状态","调查结论"],[(r["CaseID"],r["RuleCode"],r["EvidenceText"],r["CaseStatus"] if not r["ResolvedAt"] or day(r["ResolvedAt"])<end else "Open",r["ResolutionText"] if r["ResolvedAt"] and day(r["ResolvedAt"])<end else "") for r in rows]
        if name=="操作日志":
            rows=self.all("SELECT TOP 200 * FROM AuditLog ORDER BY LogID DESC")
            return ["日志ID","实际操作时间（最近200条）","员工","动作","结果","记录","请求号"],[(r["LogID"],str(r["LoggedAt"]),r["EmployeeID"],r["ActionName"],r["Outcome"],r["Detail"],r["RequestKey"]) for r in rows]
        raise RuleError("未知报表："+str(name))
