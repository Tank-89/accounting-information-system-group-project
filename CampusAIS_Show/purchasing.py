# 中文阅读说明：采购循环：订单是承诺；实收才增加库存和暂估，发票匹配才确认应付，付款通过核销减少应付。
# 本次仅补充注释：金额与业务规则以现有代码为准，SQL字符串及可执行语句保持原样。
"""采购、分批验收、三单匹配、应付核销与建议补货。"""
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal, InvalidOperation

from core import action, day, D, money, RuleError


# 表结构定义：自动编号标识记录，外键字段引用其他表；这是建库规格，不是当前余额。
TABLES = [
    ("PO", "POID COUNTER PRIMARY KEY, SupplierID LONG NOT NULL, PODate DATETIME NOT NULL, POStatus TEXT(16) NOT NULL, CreatedBy LONG NOT NULL, ClaimedBy LONG, ApprovedBy LONG, ApprovedAt DATETIME, TriggerMoveID LONG, PolicyID LONG, PositionAtTrigger LONG, TargetQty LONG"),
    ("POLine", "POLineID COUNTER PRIMARY KEY, POID LONG NOT NULL, ProductID LONG NOT NULL, OrderQty LONG NOT NULL, OrderPrice CURRENCY NOT NULL, PromisedDate DATETIME NOT NULL"),
    ("GoodsReceipt", "GoodsReceiptID COUNTER PRIMARY KEY, POID LONG NOT NULL, ReceiptDate DATETIME NOT NULL, EventID LONG NOT NULL"),
    ("GoodsReceiptLine", "GoodsReceiptLineID COUNTER PRIMARY KEY, GoodsReceiptID LONG NOT NULL, POLineID LONG NOT NULL, ReceivedQty LONG NOT NULL"),
    ("Bill", "BillID COUNTER PRIMARY KEY, SupplierID LONG NOT NULL, VendorRef TEXT(60) NOT NULL, BillDate DATETIME NOT NULL, BillStatus TEXT(16) NOT NULL, ReasonText TEXT(255), EventID LONG"),
    ("BillLine", "BillLineID COUNTER PRIMARY KEY, BillID LONG NOT NULL, POLineID LONG NOT NULL, BillQty LONG NOT NULL, BillPrice CURRENCY NOT NULL"),
    ("BillMatch", "BillLineID LONG NOT NULL, GoodsReceiptLineID LONG NOT NULL, MatchedQty LONG NOT NULL, PPVAmount CURRENCY NOT NULL, PRIMARY KEY (BillLineID, GoodsReceiptLineID)"),
    ("MatchAttempt", "AttemptID COUNTER PRIMARY KEY, BillID LONG NOT NULL, AttemptDate DATETIME NOT NULL, ActorID LONG NOT NULL, AttemptStatus TEXT(16) NOT NULL, ReasonText TEXT(255)"),
    ("Payment", "PaymentID COUNTER PRIMARY KEY, SupplierID LONG NOT NULL, PaymentDate DATETIME NOT NULL, BankRef TEXT(60) NOT NULL, PayAmount CURRENCY NOT NULL, EventID LONG NOT NULL"),
    ("PaymentAlloc", "PaymentID LONG NOT NULL, BillID LONG NOT NULL, AllocAmount CURRENCY NOT NULL, PRIMARY KEY (PaymentID,BillID)"),
    ("CostAdjustment", "AdjustmentID COUNTER PRIMARY KEY, BillID LONG NOT NULL, EventID LONG NOT NULL, PPVAmount CURRENCY NOT NULL, InventoryShare CURRENCY NOT NULL, COGSShare CURRENCY NOT NULL, NoteText TEXT(255) NOT NULL"),
    ("CostAdjustmentLine", "AdjustmentID LONG NOT NULL, ProductID LONG NOT NULL, InventoryShare CURRENCY NOT NULL, COGSShare CURRENCY NOT NULL, PRIMARY KEY (AdjustmentID,ProductID)"),
]

# 唯一索引：由Access阻止指定键重复，补充Python的跨表业务检查。
INDEXES = [
    "CREATE UNIQUE INDEX UQ_PO_Trigger ON [PO] (TriggerMoveID) WITH IGNORE NULL",
    "CREATE UNIQUE INDEX UQ_POLine_Item ON POLine (POID,ProductID)",
    "CREATE UNIQUE INDEX UQ_Goods_Event ON GoodsReceipt (EventID)",
    "CREATE UNIQUE INDEX UQ_Goods_Line ON GoodsReceiptLine (GoodsReceiptID,POLineID)",
    "CREATE UNIQUE INDEX UQ_Bill_Number ON Bill (SupplierID,VendorRef)",
    "CREATE UNIQUE INDEX UQ_Bill_Event ON Bill (EventID) WITH IGNORE NULL",
    "CREATE UNIQUE INDEX UQ_BillLine_Item ON BillLine (BillID,POLineID)",
    "CREATE UNIQUE INDEX UQ_Payment_Ref ON Payment (BankRef)",
    "CREATE UNIQUE INDEX UQ_Payment_Event ON Payment (EventID)",
    "CREATE UNIQUE INDEX UQ_Cost_Bill ON CostAdjustment (BillID)",
    "CREATE UNIQUE INDEX UQ_Cost_Event ON CostAdjustment (EventID)",
]

# 外键清单：依次为子表、子字段、父表和父键，建库时据此建立参照完整性。
FKS = [
    ("PO","SupplierID","Supplier","SupplierID"), ("PO","CreatedBy","Employee","EmployeeID"),
    ("PO","ClaimedBy","Employee","EmployeeID"), ("PO","ApprovedBy","Employee","EmployeeID"),
    ("PO","TriggerMoveID","StockMove","MoveID"), ("POLine","POID","PO","POID"),
    ("POLine","ProductID","Product","ProductID"), ("GoodsReceipt","POID","PO","POID"),
    ("GoodsReceipt","EventID","LedgerEvent","EventID"), ("GoodsReceiptLine","GoodsReceiptID","GoodsReceipt","GoodsReceiptID"),
    ("GoodsReceiptLine","POLineID","POLine","POLineID"), ("Bill","SupplierID","Supplier","SupplierID"),
    ("Bill","EventID","LedgerEvent","EventID"), ("BillLine","BillID","Bill","BillID"),
    ("BillLine","POLineID","POLine","POLineID"), ("BillMatch","BillLineID","BillLine","BillLineID"),
    ("BillMatch","GoodsReceiptLineID","GoodsReceiptLine","GoodsReceiptLineID"),
    ("MatchAttempt","BillID","Bill","BillID"), ("MatchAttempt","ActorID","Employee","EmployeeID"),
    ("Payment","SupplierID","Supplier","SupplierID"), ("Payment","EventID","LedgerEvent","EventID"),
    ("PaymentAlloc","PaymentID","Payment","PaymentID"), ("PaymentAlloc","BillID","Bill","BillID"),
    ("CostAdjustment","BillID","Bill","BillID"), ("CostAdjustment","EventID","LedgerEvent","EventID"),
    ("CostAdjustmentLine","AdjustmentID","CostAdjustment","AdjustmentID"),
    ("CostAdjustmentLine","ProductID","Product","ProductID"),
]


# 校验业务数量为允许的整数，避免小数或无效文本进入库存。
# 参数：value；self表示当前服务或控件实例（若有）。
def integer(value):
    """业务数量入库前验证，拒绝隐式截断小数。"""
    try:
        n = Decimal(str(value))
        if n.is_finite() and n > 0 and n <= 2147483647 and n == n.to_integral_value():
            return int(n)
    except (InvalidOperation, ValueError, TypeError):
        pass
    raise RuleError("数量及编号须为正整数。")


# 校验金额格式和精度，是否允许负数由调用场景指定。
# 参数：value；self表示当前服务或控件实例（若有）。
def currency(value, *, signed=False):
    try:
        n = Decimal(str(value))
        if n.is_finite() and n == money(n) and (signed or n > 0):
            return money(n)
    except (InvalidOperation, ValueError, TypeError):
        pass
    raise RuleError("金额须为有效的两位小数；单价和结算金额须大于零。")


# 校验明细结构和重复编号，防止同一对象在单据中意外重复。
# 参数：items、widths；self表示当前服务或控件实例（若有）。
def unique_lines(items, widths):
    if not items:
        raise RuleError("必须输入至少一行明细。")
    seen = set()
    for row in items:
        if len(row) not in widths:
            raise RuleError("明细列数有误，请按页面示例输入。")
        row_id = integer(row[0])
        if row_id in seen:
            raise RuleError("同一张单据不能重复录入相同行号或商品。")
        seen.add(row_id)
        yield (row_id, *row[1:])


# 规范化银行参考号并检查有效长度，用于唯一约束及对账。
# 参数：value；self表示当前服务或控件实例（若有）。
def bank_reference(value):
    ref = str(value or "").strip()
    if not ref or len(ref) > 60:
        raise RuleError("外部单号或银行参考号应有 1 至 60 个字符。")
    return ref


class Purchasing:
    # 按主键取得采购订单，不存在时明确拒绝后续处理。
    # 参数：po_id；self表示当前服务或控件实例（若有）。
    def _purchase_order(self, po_id):
        row = self.one("SELECT * FROM [PO] WHERE POID=?", integer(po_id))
        if not row:
            raise RuleError("找不到采购订单。")
        return row

    # 按主键取得供方发票，后续规则在同一事实基础上检查。
    # 参数：bill_id；self表示当前服务或控件实例（若有）。
    def _purchase_bill(self, bill_id):
        row = self.one("SELECT * FROM Bill WHERE BillID=?", integer(bill_id))
        if not row:
            raise RuleError("找不到供应商发票。")
        return row

    # 建立采购表头和明细；未收货的订单不增加库存，也不生成应付凭证。
    # 参数：actor、date、supplier、items、request_key；self表示当前服务或控件实例（若有）。
    # @action负责共同授权与事务边界；函数内异常会向外传播，撤销本次尚未提交的业务写入。
    @action("采购员", period=True)
    def create_po(self, actor, date, supplier, items, request_key=None):
        supplier = integer(supplier)
        if not self.one("SELECT SupplierID FROM Supplier WHERE SupplierID=?", supplier):
            raise RuleError("供应商不存在。")
        po_id = self.insert("PO", SupplierID=supplier, PODate=day(date), POStatus="Submitted",
                            CreatedBy=actor, ClaimedBy=actor)
        for product, qty, price, *due in unique_lines(items, (3,4)):
            if not self.one("SELECT ProductID FROM Product WHERE ProductID=?", product):
                raise RuleError(f"商品 {product} 不存在。")
            promised = day(due[0]) if due else day(date) + timedelta(days=3)
            if promised < day(date):
                raise RuleError("承诺日期不能早于订货日期。")
            self.insert("POLine", POID=po_id, ProductID=product, OrderQty=integer(qty),
                        OrderPrice=currency(price), PromisedDate=promised)
        return po_id

    # 采购员确认并认领系统草稿，使自动建议进入有人负责的审批流程。
    # 参数：actor、date、po_id、request_key；self表示当前服务或控件实例（若有）。
    # @action负责共同授权与事务边界；函数内异常会向外传播，撤销本次尚未提交的业务写入。
    @action("采购员", period=True)
    def claim_po(self, actor, date, po_id, request_key=None):
        po = self._purchase_order(po_id)
        if po["POStatus"] != "Draft" or day(date) < day(po["PODate"]):
            raise RuleError("只可认领当日及以前的待审补货草稿。")
        if self.scalar("SELECT Count(*) FROM POLine WHERE POID=? AND OrderPrice<=0",po_id):
            raise RuleError("请先调整采购建议，补录有效的采购单价，再认领提交。")
        self.update("PO","POID",po_id,POStatus="Submitted",ClaimedBy=actor)
        return int(po_id)

    # 经理审核，检查与制单或认领人分离及价格有效；批准后才允许收货。
    # 参数：actor、date、po_id、request_key；self表示当前服务或控件实例（若有）。
    # @action负责共同授权与事务边界；函数内异常会向外传播，撤销本次尚未提交的业务写入。
    @action("经理", period=True)
    def approve_po(self, actor, date, po_id, request_key=None):
        po = self._purchase_order(po_id)
        if po["POStatus"] != "Submitted" or po["ClaimedBy"] is None:
            raise RuleError("订单须先由采购员确认提交。")
        if actor in (po["CreatedBy"], po["ClaimedBy"]):
            raise RuleError("制单或认领人员不能审批同一订单。")
        if day(date) < day(po["PODate"]):
            raise RuleError("审批日期不能早于订货日期。")
        if self.scalar("SELECT Count(*) FROM POLine WHERE POID=? AND OrderPrice<=0",po_id):
            raise RuleError("存在未确定单价，请采购员先维护草稿价格。")
        self.update("PO","POID",po_id,POStatus="Approved",ApprovedBy=actor,ApprovedAt=day(date))
        return int(po_id)

    # 未收货取消，部分收货只关闭未执行部分；已收货和已发生凭证继续保留。
    # 参数：actor、date、po_id、note、request_key；self表示当前服务或控件实例（若有）。
    # @action负责共同授权与事务边界；函数内异常会向外传播，撤销本次尚未提交的业务写入。
    @action("经理", period=True)
    def cancel_po(self, actor, date, po_id, note, request_key=None):
        """经理取消未完成的订单。已有收货的订单只关闭未到部分；取消理由写入审批日志。"""
        po = self._purchase_order(po_id)
        if po["POStatus"] not in ("Draft", "Submitted", "Approved"):
            raise RuleError("只能取消尚未完成或关闭的采购订单。")
        if actor in (po["CreatedBy"], po["ClaimedBy"]):
            raise RuleError("制单或认领人员不能取消同一订单。")
        if day(date) < day(po["PODate"]):
            raise RuleError("取消日期不能早于订货日期。")
        note = str(note or "").strip()
        if not 2 <= len(note) <= 200:
            raise RuleError("请填写 2–200 字的取消原因。")
        received = self.scalar("SELECT Count(*) FROM GoodsReceipt WHERE POID=?", po_id)
        status = "Closed" if received else "Cancelled"
        self.update("PO", "POID", po_id, POStatus=status)
        self.audit(actor, "POCancelled", "OK", f"订单 #{po_id} {status}。{note}", self.current_key)
        return int(po_id)

    # 依据已批订单验收实际数量，按订单价同时增加库存和收货暂估。
    # 参数：actor、date、po_id、items、request_key；self表示当前服务或控件实例（若有）。
    # @action负责共同授权与事务边界；函数内异常会向外传播，撤销本次尚未提交的业务写入。
    @action("仓管员", period=True)
    def receive(self, actor, date, po_id, items, request_key=None):
        po = self._purchase_order(po_id)
        if po["POStatus"] != "Approved" or day(date) < day(po["ApprovedAt"]):
            raise RuleError("收货须有当日及以前已批准的采购订单。")
        event = self.event("GoodsReceipt",actor,date)
        receipt = self.insert("GoodsReceipt",POID=po_id,ReceiptDate=day(date),EventID=event)
        total = Decimal(0)
        for line_id, raw_qty in unique_lines(items, (2,)):
            qty = integer(raw_qty)
            line = self.one("SELECT * FROM POLine WHERE POLineID=? AND POID=?",line_id,po_id)
            if not line:
                raise RuleError(f"订单不存在第 {line_id} 行。")
            already = self.scalar("SELECT Sum(ReceivedQty) FROM GoodsReceiptLine WHERE POLineID=?",line_id) or 0
            remaining = line["OrderQty"] - int(already)
            if qty > remaining:
                raise RuleError(f"订单行 {line_id} 尚余 {remaining} 本／件，不能收 {qty}。")
            value = money(qty * D(line["OrderPrice"]))
            self.insert("GoodsReceiptLine", GoodsReceiptID=receipt, POLineID=line_id, ReceivedQty=qty)
            self.move(event,line["ProductID"],qty,value,"GoodsReceipt")
            total += value
        self.journal(event,[("INV",total,0),("GRNI",0,total)])
        return receipt

    # 登记供方票据及明细；录入票据并不等于已经通过匹配或确认应付。
    # 参数：actor、date、supplier、ref、items、request_key；self表示当前服务或控件实例（若有）。
    # @action负责共同授权与事务边界；函数内异常会向外传播，撤销本次尚未提交的业务写入。
    @action("应付会计", period=True)
    def register_bill(self, actor, date, supplier, ref, items, request_key=None):
        ref = bank_reference(ref)
        supplier = integer(supplier)
        if not self.one("SELECT SupplierID FROM Supplier WHERE SupplierID=?", supplier):
            raise RuleError("供应商不存在。")
        if self.one("SELECT BillID FROM Bill WHERE SupplierID=? AND VendorRef=?", supplier,ref):
            raise RuleError("同一供应商的该发票号已登记，请选择已有发票进行重验。")
        bill = self.insert("Bill",SupplierID=supplier,VendorRef=ref,BillDate=day(date),BillStatus="Pending")
        for line_id,qty,price in unique_lines(items,(3,)):
            if not self.one("SELECT POLineID FROM POLine WHERE POLineID=?",line_id):
                raise RuleError(f"采购订单行 {line_id} 不存在。")
            self.insert("BillLine",BillID=bill,POLineID=line_id,BillQty=integer(qty),BillPrice=currency(price))
        return bill

    # 先计算可用实收分配及价格容差，不先占用匹配量；任一行失败则整票挂起。
    # 参数：bill、date；self表示当前服务或控件实例（若有）。
    def _plan_bill(self, bill, date):
        """先规划全单的实收分配，不在计划阶段写入任何匹配行。"""
        lines = self.all("SELECT * FROM BillLine WHERE BillID=? ORDER BY BillLineID", bill["BillID"])
        if not lines:
            return [], ["发票没有商品明细。"]
        plan, reasons = [], []
        for line in lines:
            po_line = self.one("SELECT L.*, P.SupplierID, P.POStatus, P.ApprovedAt FROM POLine AS L INNER JOIN [PO] AS P ON L.POID=P.POID WHERE L.POLineID=?",line["POLineID"])
            key, purchase_price, invoice_price = line["POLineID"], D(po_line["OrderPrice"]), D(line["BillPrice"])
            if po_line["SupplierID"] != bill["SupplierID"] or po_line["POStatus"] not in ("Approved", "Closed") or day(po_line["ApprovedAt"]) > day(date):
                reasons.append(f"行 {key}：供应商不符或订单尚未获批")
                continue
            if purchase_price <= 0 or abs(invoice_price - purchase_price) > purchase_price * Decimal("0.02"):
                reasons.append(f"行 {key}：票价 {invoice_price:.2f} 与订单价 {purchase_price:.2f} 超出 ±2%")
                continue
            receipts = self.all("SELECT L.GoodsReceiptLineID,L.ReceivedQty FROM GoodsReceiptLine AS L INNER JOIN GoodsReceipt AS G ON L.GoodsReceiptID=G.GoodsReceiptID WHERE L.POLineID=? AND G.ReceiptDate<=? ORDER BY G.ReceiptDate,L.GoodsReceiptLineID",key,day(date))
            missing = line["BillQty"]
            for receipt in receipts:
                used = self.scalar("SELECT Sum(MatchedQty) FROM BillMatch WHERE GoodsReceiptLineID=?",receipt["GoodsReceiptLineID"]) or 0
                released = self.scalar("SELECT Sum(C.ReleasedQty) FROM (CorrectionLine AS C INNER JOIN CorrectionHeader AS H ON C.CorrectionID=H.CorrectionID) INNER JOIN LedgerEvent AS E ON H.EventID=E.EventID WHERE C.GoodsReceiptLineID=? AND E.BizDate<=?",receipt["GoodsReceiptLineID"],day(date)) or 0
                matched = min(receipt["ReceivedQty"] - int(used) + int(released), missing)
                if matched <= 0:
                    continue
                plan.append((line["BillLineID"], receipt["GoodsReceiptLineID"], matched,
                             money(matched * purchase_price), money(matched * (invoice_price - purchase_price))))
                missing -= matched
                if missing == 0:
                    break
            if missing:
                reasons.append(f"行 {key}：开票 {line['BillQty']}，可匹配 {line['BillQty']-missing}，缺 {missing}")
        return plan, reasons

    # 复核匹配计划，通过后才占用实收、转销暂估、确认应付及采购价差。
    # 参数：actor、date、bill_id、request_key；self表示当前服务或控件实例（若有）。
    # @action负责共同授权与事务边界；函数内异常会向外传播，撤销本次尚未提交的业务写入。
    @action("应付会计", period=True)
    def match_bill(self, actor, date, bill_id, request_key=None):
        bill = self._purchase_bill(bill_id)
        if bill["BillStatus"] not in ("Pending","Held"):
            raise RuleError("该发票已经确认，应付不能重复记账。")
        if day(date) < day(bill["BillDate"]):
            raise RuleError("重验日期不能早于到票日期。")
        plan, reasons = self._plan_bill(bill,date)
        if reasons:
            message = "；".join(reasons)[:255]
            self.update("Bill","BillID",bill_id,BillStatus="Held",ReasonText=message)
            self.insert("MatchAttempt",BillID=bill_id,AttemptDate=day(date),ActorID=actor,
                        AttemptStatus="Held",ReasonText=message)
            return int(bill_id)
        event = self.event("BillMatched",actor,date)
        total = variance = Decimal(0)
        for line,receipt,qty,base,ppv in plan:
            self.execute("INSERT INTO BillMatch (BillLineID,GoodsReceiptLineID,MatchedQty,PPVAmount) VALUES (?,?,?,?)",line,receipt,qty,ppv)
            total += base
            variance += ppv
        entries = [("GRNI",total,0),("AP",0,total+variance)]
        if variance:
            entries.append(("PPV",max(variance,0),max(-variance,0)))
        self.journal(event, entries)
        self.update("Bill","BillID",bill_id,BillStatus="Posted",ReasonText="数量及价格检查通过",EventID=event)
        self.insert("MatchAttempt",BillID=bill_id,AttemptDate=day(date),ActorID=actor,
                    AttemptStatus="Posted",ReasonText="数量及价格检查通过")
        return int(bill_id)

    # 核验同供方各票未清额和分配总额，再追加付款、核销与银行凭证。
    # 参数：actor、date、supplier、ref、allocations、request_key；self表示当前服务或控件实例（若有）。
    # @action负责共同授权与事务边界；函数内异常会向外传播，撤销本次尚未提交的业务写入。
    @action("出纳", period=True)
    def pay(self, actor, date, supplier, ref, allocations, request_key=None):
        supplier, ref = integer(supplier), bank_reference(ref)
        if (self.one("SELECT PaymentID FROM Payment WHERE BankRef=?",ref) or
            self.one("SELECT RefundID FROM CustomerRefund WHERE ReferenceNo=?",ref)):
            raise RuleError("该银行付款参考号已被使用。")
        prepared, total = [], Decimal(0)
        for bill_id,raw in unique_lines(allocations,(2,)):
            amount = currency(raw)
            bill = self._purchase_bill(bill_id)
            if bill["BillStatus"] != "Posted" or bill["SupplierID"] != supplier:
                raise RuleError(f"发票 {bill_id} 尚未确认，或与选定供应商不符。")
            if self.one("SELECT CorrectionID FROM CorrectionHeader WHERE BillID=? AND CorrectionStatus IN ('Proposed','Posted')",bill_id):
                raise RuleError("发票存在待处理或已生效的更正，不能付款。")
            posted = self.scalar("SELECT BizDate FROM LedgerEvent WHERE EventID=?",bill["EventID"])
            if day(date) < day(posted):
                raise RuleError("付款不能早于发票确认日。")
            gross = self.scalar("SELECT Sum(BillQty*BillPrice) FROM BillLine WHERE BillID=?",bill_id)
            applied = self.scalar("SELECT Sum(AllocAmount) FROM PaymentAlloc WHERE BillID=?",bill_id) or 0
            remaining = money(D(gross) - D(applied))
            if amount > remaining:
                raise RuleError(f"发票 {bill_id} 未付 {remaining:.2f}，不足以核销 {amount:.2f}。")
            prepared.append((bill_id,amount))
            total += amount
        event = self.event("Payment",actor,date)
        payment_id = self.insert("Payment",SupplierID=supplier,PaymentDate=day(date),BankRef=ref,
                                 PayAmount=total,EventID=event)
        for bill_id,amount in prepared:
            self.execute("INSERT INTO PaymentAlloc (PaymentID,BillID,AllocAmount) VALUES (?,?,?)",payment_id,bill_id,amount)
        self.journal(event,[("AP",total,0),("BANK",0,total)])
        return payment_id

    # 只计算已批准且尚未收齐的采购数量；未审批草稿不算在途。
    # 参数：product、date；self表示当前服务或控件实例（若有）。
    def _ordered_in_transit(self, product, date):
        rows = self.all("SELECT L.POLineID,L.OrderQty FROM POLine AS L INNER JOIN [PO] AS P ON L.POID=P.POID WHERE L.ProductID=? AND P.POStatus='Approved' AND P.ApprovedAt<=?",product,day(date))
        outstanding = 0
        for row in rows:
            received = self.scalar("SELECT Sum(L.ReceivedQty) FROM GoodsReceiptLine AS L INNER JOIN GoodsReceipt AS G ON L.GoodsReceiptID=G.GoodsReceiptID WHERE L.POLineID=? AND G.ReceiptDate<=?",row["POLineID"],day(date)) or 0
            outstanding += row["OrderQty"] - int(received)
        return outstanding

    # 比较库存位置与再订货点，只生成可追到出库流水和策略版本的待审核草稿。
    # 参数：actor、date、move_id、product_id、policy_id；self表示当前服务或控件实例（若有）。
    def suggest_reorder(self, actor, date, move_id, product_id, policy_id=None):
        """仅供交货事务内部调用；草稿与库存变动一起提交或回滚。"""
        product = self.one("SELECT * FROM Product WHERE ProductID=?",product_id)
        position = self.stock(product_id,date)[0] + self._ordered_in_transit(product_id,date)
        policy = self.one("SELECT TOP 1 * FROM ForecastPolicy WHERE ProductID=? AND EffectiveAt<=? ORDER BY EffectiveAt DESC, PolicyID DESC",product_id,day(date))
        rop = (policy or product)["ReorderPoint"]
        target = (policy or product)["TargetQty"]
        if position >= rop:
            return None
        pending = self.one("SELECT TOP 1 P.POID FROM [PO] AS P INNER JOIN POLine AS L ON P.POID=L.POID WHERE L.ProductID=? AND P.POStatus IN ('Draft','Submitted') AND P.PODate<=? ORDER BY P.POID",product_id,day(date))
        if pending:
            return pending["POID"]
        last = self.one("SELECT TOP 1 L.OrderPrice FROM POLine AS L INNER JOIN [PO] AS P ON L.POID=P.POID WHERE L.ProductID=? AND P.SupplierID=? AND P.POStatus='Approved' AND P.ApprovedAt<=? ORDER BY P.ApprovedAt DESC,L.POLineID DESC",product_id,product["SupplierID"],day(date))
        # 无历史报价时保留待定价 0；认领时采购员必须补入报价。
        price = money(last["OrderPrice"]) if last else money(0)
        po_id = self.insert("PO", SupplierID=product["SupplierID"], PODate=day(date), POStatus="Draft",
                            CreatedBy=actor, TriggerMoveID=move_id,
                            PolicyID=policy["PolicyID"] if policy else policy_id,
                            PositionAtTrigger=position,TargetQty=target)
        self.insert("POLine",POID=po_id,ProductID=product_id,OrderQty=max(1,target-position),
                    OrderPrice=price,PromisedDate=day(date)+timedelta(days=3))
        return po_id

    # 人工修订尚未完成审批的草稿数量、价格与交期；不更改已发生收货。
    # 参数：actor、date、po_id、qty、unit_price、promised_date、request_key；self表示当前服务或控件实例（若有）。
    # @action负责共同授权与事务边界；函数内异常会向外传播，撤销本次尚未提交的业务写入。
    @action("采购员", period=True)
    def revise_draft(self, actor, date, po_id, qty, unit_price, promised_date, request_key=None):
        """认领前维护自动建议量、约定价和承诺日。"""
        po = self._purchase_order(po_id)
        if po["POStatus"] != "Draft" or po["TriggerMoveID"] is None:
            raise RuleError("仅可调整待认领的自动采购建议。")
        if day(date) < day(po["PODate"]) or day(promised_date) < day(date):
            raise RuleError("业务日期或预计交付日不合理。")
        self.execute("UPDATE POLine SET OrderQty=?,OrderPrice=?,PromisedDate=? WHERE POID=?",
                     integer(qty),currency(unit_price),day(promised_date),po_id)
        return int(po_id)

    # 按会计提供的依据把价差分到在库价值和销售成本；金额调整不制造商品数量。
    # 参数：actor、date、bill_id、allocations、note、request_key；self表示当前服务或控件实例（若有）。
    # @action负责共同授权与事务边界；函数内异常会向外传播，撤销本次尚未提交的业务写入。
    @action("会计", period=True)
    def allocate_ppv(self, actor, date, bill_id, allocations, note, request_key=None):
        """依逐商品核准底稿处理价差；不可跨商品净额抵销。"""
        bill = self._purchase_bill(bill_id)
        if bill["BillStatus"] != "Posted":
            raise RuleError("只可分摊已确认发票的采购价差。")
        if self.one("SELECT CorrectionID FROM CorrectionHeader WHERE BillID=? AND CorrectionStatus IN ('Proposed','Posted')",bill_id):
            raise RuleError("发票存在待处理或已生效的更正，不能分摊价差。")
        if self.one("SELECT AdjustmentID FROM CostAdjustment WHERE BillID=?",bill_id):
            raise RuleError("此发票的价差已分摊。")
        if day(date) < day(self.scalar("SELECT BizDate FROM LedgerEvent WHERE EventID=?",bill["EventID"])):
            raise RuleError("调整日期早于发票确认日。")
        note = str(note or "").strip()
        if not note or len(note) > 255:
            raise RuleError("请输入 1–255 字的分摊依据，引用复核底稿。")
        balances = defaultdict(Decimal)
        matches = self.all("SELECT P.ProductID, M.PPVAmount FROM (BillMatch AS M INNER JOIN BillLine AS B ON M.BillLineID=B.BillLineID) INNER JOIN POLine AS P ON P.POLineID=B.POLineID WHERE B.BillID=?",bill_id)
        for match in matches:
            balances[match["ProductID"]] += D(match["PPVAmount"])
        balances = {k:money(v) for k,v in balances.items() if v}
        if not balances:
            raise RuleError("本张发票没有待分摊的采购价差。")
        prepared, inv_total, cogs_total = [], Decimal(0), Decimal(0)
        for product,inventory,cost in unique_lines(allocations,(3,)):
            inventory = currency(inventory,signed=True)
            cost = currency(cost,signed=True)
            expected = balances.pop(product,None)
            if expected is None or inventory+cost != expected or inventory*expected<0 or cost*expected<0:
                raise RuleError(f"商品 {product} 的库存、已售份额应同方向且合计等于本票商品价差。")
            on_hand,book_value = self.stock(product,date)
            if inventory and (on_hand <= 0 or D(book_value)+inventory < 0):
                raise RuleError(f"商品 {product} 可用库存或账面金额不足以承担价差。")
            prepared.append((product,inventory,cost))
            inv_total += inventory
            cogs_total += cost
        if balances:
            raise RuleError("尚有价差商品未提供分配底稿。")
        event = self.event("PPVAdjustment",actor,date)
        total = inv_total + cogs_total
        adjustment = self.insert("CostAdjustment",BillID=bill_id,EventID=event,PPVAmount=total,
                                 InventoryShare=inv_total,COGSShare=cogs_total,NoteText=note)
        for product,inventory,cost in prepared:
            self.execute("INSERT INTO CostAdjustmentLine (AdjustmentID,ProductID,InventoryShare,COGSShare) VALUES (?,?,?,?)",
                         adjustment,product,inventory,cost)
            if inventory:
                self.move(event,product,0,inventory,"PPVAdjustment")
        # 不同商品价差可能方向相反，保留逐商品借贷证据；避免净额为零时产生空凭证。
        entries = []
        for _,inventory,cost in prepared:
            for account,delta in (("INV",inventory),("COGS",cost),("PPV",-inventory-cost)):
                if delta:
                    entries.append((account,max(delta,0),max(-delta,0)))
        self.journal(event,entries)
        return adjustment
