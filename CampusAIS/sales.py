# 中文阅读说明：销售循环：交货确认收入和冻结成本；收款、退货、退款均追加独立事实，保留历史。
# 本次仅补充注释：金额与业务规则以现有代码为准，SQL字符串及可执行语句保持原样。
"""销售、收款、退货和客户退款。业务日期和过账日期随每张单据保留。"""

from datetime import timedelta
from decimal import Decimal, InvalidOperation

from core import D, RuleError, action, day, money


# 表结构定义：自动编号标识记录，外键字段引用其他表；这是建库规格，不是当前余额。
TABLES = [
    ("Sale", "SaleID COUNTER PRIMARY KEY, CustomerID LONG NOT NULL, "
     "CreatedDate DATETIME NOT NULL, BizDate DATETIME, DueDate DATETIME NOT NULL, "
     "SaleStatus TEXT(20) NOT NULL, CashSale YESNO NOT NULL, SalespersonID LONG NOT NULL, "
     "ApprovedBy LONG, ApprovedAt DATETIME, EventID LONG"),
    ("SaleLine", "SaleLineID COUNTER PRIMARY KEY, SaleID LONG NOT NULL, "
     "ProductID LONG NOT NULL, Qty LONG NOT NULL, UnitPrice CURRENCY NOT NULL, "
     "CostAmount CURRENCY"),
    ("CashReceipt", "ReceiptID COUNTER PRIMARY KEY, CustomerID LONG NOT NULL, "
     "BizDate DATETIME NOT NULL, Amount CURRENCY NOT NULL, ReferenceNo TEXT(60) NOT NULL, "
     "CashierID LONG NOT NULL, EventID LONG NOT NULL"),
    ("ReceiptAlloc", "ReceiptAllocID COUNTER PRIMARY KEY, ReceiptID LONG NOT NULL, "
     "SaleID LONG NOT NULL, AllocAmount CURRENCY NOT NULL"),
    ("SaleReturn", "ReturnID COUNTER PRIMARY KEY, SaleID LONG NOT NULL, "
     "AcceptedDate DATETIME NOT NULL, BizDate DATETIME, ReturnStatus TEXT(20) NOT NULL, "
     "WarehouseID LONG NOT NULL, PostedBy LONG, EventID LONG"),
    ("ReturnLine", "ReturnLineID COUNTER PRIMARY KEY, ReturnID LONG NOT NULL, "
     "SaleLineID LONG NOT NULL, ReturnQty LONG NOT NULL, ReturnAmount CURRENCY NOT NULL, "
     "CostRestored CURRENCY NOT NULL, AROffset CURRENCY NOT NULL, RefundDue CURRENCY NOT NULL"),
    ("CustomerRefund", "RefundID COUNTER PRIMARY KEY, ReturnID LONG NOT NULL, "
     "BizDate DATETIME NOT NULL, Amount CURRENCY NOT NULL, ReferenceNo TEXT(60) NOT NULL, "
     "CashierID LONG NOT NULL, EventID LONG NOT NULL"),
]

# 唯一索引：由Access阻止指定键重复，补充Python的跨表业务检查。
INDEXES = [
    "CREATE UNIQUE INDEX ux_SaleProduct ON SaleLine (SaleID,ProductID)",
    "CREATE UNIQUE INDEX ux_ReceiptRef ON CashReceipt (ReferenceNo)",
    "CREATE UNIQUE INDEX ux_RefundRef ON CustomerRefund (ReferenceNo)",
    "CREATE UNIQUE INDEX ux_ReceiptAlloc ON ReceiptAlloc (ReceiptID,SaleID)",
    "CREATE UNIQUE INDEX ux_ReturnSaleLine ON ReturnLine (ReturnID,SaleLineID)",
    "CREATE UNIQUE INDEX ux_SaleEvent ON Sale (EventID) WITH IGNORE NULL",
    "CREATE UNIQUE INDEX ux_ReceiptEvent ON CashReceipt (EventID)",
    "CREATE UNIQUE INDEX ux_ReturnEvent ON SaleReturn (EventID) WITH IGNORE NULL",
    "CREATE UNIQUE INDEX ux_RefundEvent ON CustomerRefund (EventID)",
]

# 外键清单：依次为子表、子字段、父表和父键，建库时据此建立参照完整性。
FKS = [
    ("Sale", "CustomerID", "Customer", "CustomerID"),
    ("Sale", "SalespersonID", "Employee", "EmployeeID"),
    ("Sale", "ApprovedBy", "Employee", "EmployeeID"),
    ("Sale", "EventID", "LedgerEvent", "EventID"),
    ("SaleLine", "SaleID", "Sale", "SaleID"),
    ("SaleLine", "ProductID", "Product", "ProductID"),
    ("CashReceipt", "CustomerID", "Customer", "CustomerID"),
    ("CashReceipt", "CashierID", "Employee", "EmployeeID"),
    ("CashReceipt", "EventID", "LedgerEvent", "EventID"),
    ("ReceiptAlloc", "ReceiptID", "CashReceipt", "ReceiptID"),
    ("ReceiptAlloc", "SaleID", "Sale", "SaleID"),
    ("SaleReturn", "SaleID", "Sale", "SaleID"),
    ("SaleReturn", "WarehouseID", "Employee", "EmployeeID"),
    ("SaleReturn", "PostedBy", "Employee", "EmployeeID"),
    ("SaleReturn", "EventID", "LedgerEvent", "EventID"),
    ("ReturnLine", "ReturnID", "SaleReturn", "ReturnID"),
    ("ReturnLine", "SaleLineID", "SaleLine", "SaleLineID"),
    ("CustomerRefund", "ReturnID", "SaleReturn", "ReturnID"),
    ("CustomerRefund", "CashierID", "Employee", "EmployeeID"),
    ("CustomerRefund", "EventID", "LedgerEvent", "EventID"),
]


# 校验正整数输入，异常时返回明确业务错误。
# 参数：value、title；self表示当前服务或控件实例（若有）。
def _positive_int(value, title):
    try:
        number = Decimal(str(value))
        if number.is_finite() and number == number.to_integral() and 0 < number <= 2147483647:
            return int(number)
    except (InvalidOperation, ValueError, TypeError):
        pass
    raise RuleError(f"{title}必须为正整数。")


# 校验正金额及两位小数精度，拒绝无穷值等非法数字。
# 参数：value、title；self表示当前服务或控件实例（若有）。
def _currency(value, title):
    try:
        number = Decimal(str(value))
        if number.is_finite() and number > 0 and money(number) == number:
            return money(number)
    except (InvalidOperation, ValueError, TypeError, OverflowError):
        pass
    raise RuleError(f"{title}须为大于零且最多两位小数的金额。")


# 检查银行参考号非空且长度合法，避免无法追踪的资金记录。
# 参数：value；self表示当前服务或控件实例（若有）。
def _reference(value):
    reference = str(value or "").strip()
    if not reference or len(reference) > 60:
        raise RuleError("请填写 1 至 60 个字符的银行参考号。")
    return reference


# 整理编号与金额或数量对，并拒绝同一明细编号重复。
# 参数：items、form、quantity；self表示当前服务或控件实例（若有）。
def _pairs(items, form, quantity=False):
    if not items:
        raise RuleError(f"请至少录入一行{form}。")
    seen = set()
    rows = []
    for row in items:
        if not isinstance(row, (tuple, list)) or len(row) != 2:
            raise RuleError(f"{form}明细需要编号和数量／金额。")
        key = _positive_int(row[0], "明细编号")
        if key in seen:
            raise RuleError(f"{form}中的同一编号只能出现一次。")
        seen.add(key)
        value = _positive_int(row[1], "退回数量") if quantity else _currency(row[1], "分配金额")
        rows.append((key, value))
    return rows


class Sales:
    # 取得原销售表头，不存在时终止后续业务。
    # 参数：sale_id；self表示当前服务或控件实例（若有）。
    def _sale(self, sale_id):
        row = self.one("SELECT * FROM [Sale] WHERE SaleID=?", sale_id)
        if row is None:
            raise RuleError(f"未找到销售单 {sale_id}。")
        return row

    # 读取指定销售的全部商品行，按行号保持稳定顺序。
    # 参数：sale_id；self表示当前服务或控件实例（若有）。
    def _sale_lines(self, sale_id):
        return self.all("SELECT * FROM SaleLine WHERE SaleID=? ORDER BY SaleLineID", sale_id)

    # 逐行数量乘成交单价后合计，得到原销售金额。
    # 参数：sale_id；self表示当前服务或控件实例（若有）。
    def _sale_total(self, sale_id):
        return money(sum(D(line["UnitPrice"]) * line["Qty"] for line in self._sale_lines(sale_id)))

    # 按截止日用原销售减已收款和已确认退货抵欠，得到该单应收原额。
    # 参数：sale_id、asof；self表示当前服务或控件实例（若有）。
    def sale_balance(self, sale_id, asof):
        """某一销售单在截止日的应收原额，包含当天的核销和抵欠。"""
        sale = self._sale(sale_id)
        cutoff = day(asof)
        if not sale["EventID"] or day(sale["BizDate"]) > cutoff:
            return money(0)
        paid = self.scalar(
            "SELECT SUM(A.AllocAmount) FROM ReceiptAlloc AS A INNER JOIN CashReceipt AS R "
            "ON A.ReceiptID=R.ReceiptID WHERE A.SaleID=? AND R.BizDate<=?", sale_id, cutoff)
        returned = self.scalar(
            "SELECT SUM(L.AROffset) FROM ReturnLine AS L INNER JOIN SaleReturn AS R "
            "ON L.ReturnID=R.ReturnID WHERE R.SaleID=? AND R.EventID IS NOT NULL AND R.BizDate<=?",
            sale_id, cutoff)
        return money(self._sale_total(sale_id) - D(paid or 0) - D(returned or 0))

    # 逐单取客户尚未清偿的原额，作为信用检查和账龄输入。
    # 参数：customer、asof；self表示当前服务或控件实例（若有）。
    def customer_open_items(self, customer, asof):
        result = []
        sales = self.all(
            "SELECT SaleID, DueDate FROM [Sale] WHERE CustomerID=? AND EventID IS NOT NULL "
            "AND BizDate<=? ORDER BY DueDate, SaleID", customer, day(asof))
        for sale in sales:
            balance = self.sale_balance(sale["SaleID"], asof)
            if balance:
                result.append({"SaleID": sale["SaleID"], "DueDate": sale["DueDate"], "GrossAR": balance})
        return result

    # 按逾期与批准损失率确定冻结或折减额度，再扣欠款原额计算可用信用。
    # 参数：customer、asof；self表示当前服务或控件实例（若有）。
    def credit_status(self, customer, asof):
        customer_row = self.one("SELECT * FROM Customer WHERE CustomerID=?", customer)
        if customer_row is None:
            raise RuleError("找不到该客户。")
        items = self.customer_open_items(customer, asof)
        cutoff = day(asof) - timedelta(days=30)
        gross_ar = money(sum(i["GrossAR"] for i in items))
        overdue = money(sum(i["GrossAR"] for i in items if day(i["DueDate"]) < cutoff))
        rate = D(self.credit_rate_asof(customer, asof))
        frozen = not customer_row["IsCredit"] or overdue > 0 or rate >= D("0.10")
        rating = "高" if frozen else ("中" if rate >= D("0.05") else "低")
        factor = 0 if frozen else (D("0.75") if rating == "中" else 1)
        effective = money(D(customer_row["CreditLimit"]) * factor)
        return {"gross_ar": gross_ar, "over30": overdue, "rate": rate, "frozen": frozen,
                "rating": rating, "effective": effective, "available": max(money(0), effective - gross_ar)}

    # 对当前信用状态作强制拦截；界面显示可申请不代表后续交货免于复核。
    # 参数：customer、asof、amount；self表示当前服务或控件实例（若有）。
    def _require_credit(self, customer, asof, amount):
        credit = self.credit_status(customer, asof)
        if credit["frozen"]:
            raise RuleError(f"赊销冻结：超过30天欠款 {credit['over30']:.2f}，损失率 "
                            f"{credit['rate']:.2%}，请确认客户资格或选现结。")
        if credit["available"] < amount:
            raise RuleError(f"本单 {amount:.2f} 超过可用额度 {credit['available']:.2f}。")

    # 录入销售意向及到期日；实际收入和成本在交货阶段确认。
    # 参数：actor、date、customer、items、due_date、cash、request_key；self表示当前服务或控件实例（若有）。
    # @action负责共同授权与事务边界；函数内异常会向外传播，撤销本次尚未提交的业务写入。
    @action("销售员")
    def create_sale(self, actor, date, customer, items, due_date, cash=False, request_key=None):
        if not self.one("SELECT CustomerID FROM Customer WHERE CustomerID=?", customer):
            raise RuleError("找不到该客户。")
        if day(due_date) < day(date):
            raise RuleError("到期日不能早于制单日。")
        if not items:
            raise RuleError("销售单至少需要一个商品。")
        checked = []
        seen = set()
        for row in items:
            if not isinstance(row, (tuple, list)) or len(row) != 3:
                raise RuleError("每条销售明细需要商品编号、数量、单价。")
            product_id, qty, price = row
            product_id = _positive_int(product_id, "商品编号")
            if product_id in seen or not self.one("SELECT ProductID FROM Product WHERE ProductID=?", product_id):
                raise RuleError("商品不存在或在销售单上重复。")
            seen.add(product_id)
            checked.append((product_id, _positive_int(qty, "销售数量"), _currency(price, "销售单价")))
        sale_id = self.insert("Sale", CustomerID=customer, CreatedDate=day(date),
                              DueDate=day(due_date), SaleStatus="Draft", CashSale=bool(cash),
                              SalespersonID=actor)
        for product, qty, price in checked:
            self.insert("SaleLine", SaleID=sale_id, ProductID=product, Qty=qty, UnitPrice=price)
        return sale_id

    # 对社团赊销实施独立经理审批，并按审批当日余额检查额度。
    # 参数：actor、date、sale_id、request_key；self表示当前服务或控件实例（若有）。
    # @action负责共同授权与事务边界；函数内异常会向外传播，撤销本次尚未提交的业务写入。
    @action("经理")
    def approve_sale(self, actor, date, sale_id, request_key=None):
        sale = self._sale(sale_id)
        if sale["CashSale"] or sale["SaleStatus"] != "Draft":
            raise RuleError("仅待审的赊销单需要经理批准。")
        if sale["SalespersonID"] == actor:
            raise RuleError("制单人不能审批自己的销售单。")
        if day(date) < day(sale["CreatedDate"]):
            raise RuleError("审批日期不能早于制单。")
        self._require_credit(sale["CustomerID"], date, self._sale_total(sale_id))
        self.update("Sale", "SaleID", sale_id, SaleStatus="Approved", ApprovedBy=actor, ApprovedAt=day(date))
        return sale_id

    # 交货前复核结算和库存，冻结销售成本，同事务写销售、出库、凭证及补货建议。
    # 参数：actor、date、sale_id、request_key、cash_ref；self表示当前服务或控件实例（若有）。
    # @action负责共同授权与事务边界；函数内异常会向外传播，撤销本次尚未提交的业务写入。
    @action("仓管员", "出纳")
    def deliver(self, actor, date, sale_id, request_key=None, cash_ref=None):
        sale = self._sale(sale_id)
        cash = bool(sale["CashSale"])
        role = self.scalar("SELECT RoleName FROM Employee WHERE EmployeeID=?", actor)
        if cash:
            if role != "出纳" or sale["SaleStatus"] != "Draft":
                raise RuleError("现结单须由出纳确认全额到账，且状态应为 Draft。")
            cash_ref = _reference(cash_ref)
        elif role != "仓管员" or sale["SaleStatus"] != "Approved":
            raise RuleError("社团赊销须先获经理批准，再由仓管员交货。")
        earliest = sale["ApprovedAt"] or sale["CreatedDate"]
        if not day(earliest) <= day(date) <= day(sale["DueDate"]):
            raise RuleError("交货日须在制单／审批日与到期日之间。")
        lines = self._sale_lines(sale_id)
        total = self._sale_total(sale_id)
        if not cash:
            self._require_credit(sale["CustomerID"], date, total)
        event_id = self.event("Sale", actor, date)
        total_cost = money(0)
        moves = []
        for line in lines:
            product, qty = line["ProductID"], line["Qty"]
            stock_qty, stock_value = self.stock(product, date)
            if qty > stock_qty:
                raise RuleError(f"商品 {product} 仅有 {stock_qty} 件，本次申请 {qty} 件。")
            cost = money(stock_value if qty == stock_qty else D(stock_value) * qty / stock_qty)
            self.update("SaleLine", "SaleLineID", line["SaleLineID"], CostAmount=cost)
            move_id = self.move(event_id, product, -qty, -cost, "SaleIssue")
            total_cost += cost
            moves.append((move_id, product))
        self.update("Sale", "SaleID", sale_id, EventID=event_id, BizDate=day(date), SaleStatus="Posted")
        entries = [("AR", total, 0), ("SALES", 0, total)]
        if total_cost:
            entries.extend([("COGS", total_cost, 0), ("INV", 0, total_cost)])
        self.journal(event_id, entries)
        if cash:
            self._post_receipt(actor, date, sale["CustomerID"], cash_ref, [(sale_id, total)], suffix="cash")
        for move_id, product in moves:
            self.suggest_reorder(actor, date, move_id, product)
        return sale_id

    # 核销或退款业务日期必须与原业务时序一致，不能早于其依据单据。
    # 参数：sale_id、date；self表示当前服务或控件实例（若有）。
    def _check_settlement_date(self, sale_id, date):
        # A back-dated allocation can overdraw a later, already-settled balance.
        later_receipt = self.scalar(
            "SELECT COUNT(*) FROM ReceiptAlloc AS A INNER JOIN CashReceipt AS R ON A.ReceiptID=R.ReceiptID "
            "WHERE A.SaleID=? AND R.BizDate>?", sale_id, day(date))
        later_return = self.scalar(
            "SELECT COUNT(*) FROM SaleReturn WHERE SaleID=? AND EventID IS NOT NULL AND BizDate>?",
            sale_id, day(date))
        if later_receipt or later_return:
            raise RuleError("本单已有更晚的结算事件，请在最近结算日或以后登记。")

    # 校验收款分配后追加资金及应收核销；辅助函数沿用调用方的事务。
    # 参数：actor、date、customer、ref、allocations、suffix；self表示当前服务或控件实例（若有）。
    def _post_receipt(self, actor, date, customer, ref, allocations, suffix=""):
        ref = _reference(ref)
        if self.one("SELECT ReceiptID FROM CashReceipt WHERE ReferenceNo=?", ref):
            raise RuleError(f"收款参考号 {ref} 已存在。")
        rows = _pairs(allocations, "收款核销")
        for sale_id, amount in rows:
            sale = self._sale(sale_id)
            if sale["CustomerID"] != customer or not sale["EventID"] or day(sale["BizDate"]) > day(date):
                raise RuleError("收款只能核销同一客户截至该日已经交货的销售单。")
            self._check_settlement_date(sale_id, date)
            balance = self.sale_balance(sale_id, date)
            if amount > balance:
                raise RuleError(f"销售单 {sale_id} 仅剩 {balance:.2f}，不可核销 {amount:.2f}。")
        total = money(sum(amount for _, amount in rows))
        event_id = self.event("Receipt", actor, date, suffix=suffix)
        receipt_id = self.insert("CashReceipt", CustomerID=customer, BizDate=day(date), Amount=total,
                                 ReferenceNo=ref, CashierID=actor, EventID=event_id)
        for sale_id, amount in rows:
            self.insert("ReceiptAlloc", ReceiptID=receipt_id, SaleID=sale_id, AllocAmount=amount)
        self.journal(event_id, [("BANK", total, 0), ("AR", 0, total)])
        return receipt_id

    # 出纳登记收款并分配到具体销售单，不能跨客户或超额抵扣。
    # 参数：actor、date、customer、ref、allocations、request_key；self表示当前服务或控件实例（若有）。
    # @action负责共同授权与事务边界；函数内异常会向外传播，撤销本次尚未提交的业务写入。
    @action("出纳")
    def collect(self, actor, date, customer, ref, allocations, request_key=None):
        return self._post_receipt(actor, date, customer, ref, allocations)

    # 仓管先验收可售退货并预留可退量，此时尚未产生正式会计过账。
    # 参数：actor、date、sale_id、items、request_key；self表示当前服务或控件实例（若有）。
    # @action负责共同授权与事务边界；函数内异常会向外传播，撤销本次尚未提交的业务写入。
    @action("仓管员")
    def return_sale(self, actor, date, sale_id, items, request_key=None):
        """仓库只登记已验收、可再售的实物。批准抵欠与存货过账由会计另办。"""
        sale = self._sale(sale_id)
        if sale["SaleStatus"] != "Posted" or day(date) < day(sale["BizDate"]):
            raise RuleError("退货不得早于原销售交货日，且原单必须已过账。")
        rows = _pairs(items, "退货", quantity=True)
        return_id = self.insert("SaleReturn", SaleID=sale_id, AcceptedDate=day(date),
                                WarehouseID=actor, ReturnStatus="Accepted")
        for line_id, qty in rows:
            line = self.one("SELECT * FROM SaleLine WHERE SaleLineID=?", line_id)
            if not line or line["SaleID"] != sale_id:
                raise RuleError("退货行必须来自当前销售单。")
            # Both posted returns and warehouse-accepted pending returns reserve the original quantity.
            reserved = int(self.scalar("SELECT SUM(ReturnQty) FROM ReturnLine WHERE SaleLineID=?", line_id) or 0)
            remaining = line["Qty"] - reserved
            if qty > remaining:
                raise RuleError(f"原销售行 {line_id} 售出 {line['Qty']} 件，尚可退 {remaining} 件。")
            self.insert("ReturnLine", ReturnID=return_id, SaleLineID=line_id, ReturnQty=qty,
                        ReturnAmount=money(qty * D(line["UnitPrice"])), CostRestored=money(0),
                        AROffset=money(0), RefundDue=money(0))
        return return_id

    # 会计独立确认，按原售价抵欠或形成退款，按原冻结成本恢复库存。
    # 参数：actor、date、return_id、request_key；self表示当前服务或控件实例（若有）。
    # @action负责共同授权与事务边界；函数内异常会向外传播，撤销本次尚未提交的业务写入。
    @action("会计")
    def post_return(self, actor, date, return_id, request_key=None):
        header = self.one("SELECT * FROM SaleReturn WHERE ReturnID=?", return_id)
        if not header or header["ReturnStatus"] != "Accepted":
            raise RuleError("请选择仓库已验收、尚未过账的退货单。")
        if actor == header["WarehouseID"] or day(date) < day(header["AcceptedDate"]):
            raise RuleError("会计须独立于验收人，并在验收当日或以后确认。")
        sale_id = header["SaleID"]
        original = self._sale(sale_id)
        self._check_settlement_date(sale_id, date)
        remaining_ar = self.sale_balance(sale_id, date)
        rows = self.all("SELECT * FROM ReturnLine WHERE ReturnID=? ORDER BY ReturnLineID", return_id)
        if not rows:
            raise RuleError("退货单没有明细。")
        event_id = self.event("SaleReturn", actor, date, reversal=original["EventID"])
        restored = ar_credit = refund_due = sales_value = money(0)
        for row in rows:
            line_id, qty = row["SaleLineID"], row["ReturnQty"]
            line = self.one("SELECT * FROM SaleLine WHERE SaleLineID=?", line_id)
            activity = self.one(
                "SELECT SUM(L.ReturnQty) AS ReturnedQty, SUM(L.CostRestored) AS PriorCost "
                "FROM ReturnLine AS L INNER JOIN SaleReturn AS R ON L.ReturnID=R.ReturnID "
                "WHERE L.SaleLineID=? AND R.EventID IS NOT NULL", line_id)
            prior_qty = int((activity or {}).get("ReturnedQty") or 0)
            prior_cost = D((activity or {}).get("PriorCost") or 0)
            frozen_cost = D(line["CostAmount"])
            if qty <= 0 or qty + prior_qty > line["Qty"]:
                raise RuleError("累计退货超过原销售数量。")
            # Track cumulative rounded cost. This both assigns the final cent and prevents
            # repeated single-unit returns from exhausting line cost ahead of the last unit.
            cumulative_cost = money(frozen_cost * (prior_qty + qty) / line["Qty"])
            cost = cumulative_cost - prior_cost
            amount = D(row["ReturnAmount"])
            offset = min(remaining_ar, amount)
            refund = amount - offset
            remaining_ar -= offset
            restored += cost
            ar_credit += offset
            refund_due += refund
            sales_value += amount
            self.update("ReturnLine", "ReturnLineID", row["ReturnLineID"],
                        CostRestored=cost, AROffset=offset, RefundDue=refund)
            self.move(event_id, line["ProductID"], qty, cost, "SaleReturn")
        entries = [("RET", sales_value, 0)]
        if ar_credit:
            entries.append(("AR", 0, ar_credit))
        if refund_due:
            entries.append(("REFUND", 0, refund_due))
        if restored:
            entries.extend([("INV", restored, 0), ("COGS", 0, restored)])
        self.journal(event_id, entries)
        self.update("SaleReturn", "ReturnID", return_id, ReturnStatus="Posted",
                    BizDate=day(date), PostedBy=actor, EventID=event_id)
        return return_id

    # 出纳根据尚未支付的退款义务付款，不能用负应收代替退款负债。
    # 参数：actor、date、return_id、amount、ref、request_key；self表示当前服务或控件实例（若有）。
    # @action负责共同授权与事务边界；函数内异常会向外传播，撤销本次尚未提交的业务写入。
    @action("出纳")
    def refund(self, actor, date, return_id, amount, ref, request_key=None):
        ref = _reference(ref)
        amount = _currency(amount, "退款金额")
        header = self.one("SELECT * FROM SaleReturn WHERE ReturnID=?", return_id)
        if not header or not header["EventID"] or day(header["BizDate"]) > day(date):
            raise RuleError("请选择截至本日已经过账的退货单。")
        if (self.one("SELECT RefundID FROM CustomerRefund WHERE ReferenceNo=?", ref)
                or self.one("SELECT PaymentID FROM Payment WHERE BankRef=?", ref)):
            raise RuleError("该银行付款参考号已使用。")
        refunded = self.scalar("SELECT SUM(Amount) FROM CustomerRefund WHERE ReturnID=?", return_id) or 0
        payable = self.scalar("SELECT SUM(RefundDue) FROM ReturnLine WHERE ReturnID=?", return_id) or 0
        available = money(D(payable) - D(refunded))
        if amount > available:
            raise RuleError(f"该退货单尚可退款 {available:.2f}。")
        event_id = self.event("Refund", actor, date)
        refund_id = self.insert("CustomerRefund", ReturnID=return_id, CashierID=actor,
                                Amount=amount, ReferenceNo=ref, BizDate=day(date), EventID=event_id)
        self.journal(event_id, [("REFUND", amount, 0), ("BANK", 0, amount)])
        return refund_id
