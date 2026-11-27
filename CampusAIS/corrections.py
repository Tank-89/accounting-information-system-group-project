# 中文阅读说明：开放期追加纠错：不删除原凭证，以反向事件恢复原票所占匹配量，并保留申请及批准人员。
# 本次仅补充注释：金额与业务规则以现有代码为准，SQL字符串及可执行语句保持原样。
"""开放期追加式纠错：撤销尚未结算且未分摊价差的错误供方发票。"""
from core import action, day, D, money, RuleError


# 表结构定义：自动编号标识记录，外键字段引用其他表；这是建库规格，不是当前余额。
TABLES = [
    ("CorrectionHeader", "CorrectionID COUNTER PRIMARY KEY, BillID LONG NOT NULL, OriginalEventID LONG NOT NULL, ProposedBy LONG NOT NULL, ProposedDate DATETIME NOT NULL, ReasonText TEXT(255) NOT NULL, CorrectionStatus TEXT(16) NOT NULL, ApprovedBy LONG, EventID LONG"),
    ("CorrectionLine", "CorrectionID LONG NOT NULL, BillLineID LONG NOT NULL, GoodsReceiptLineID LONG NOT NULL, ReleasedQty LONG NOT NULL, BaseAmount CURRENCY NOT NULL, InvoiceAmount CURRENCY NOT NULL, PPVAmount CURRENCY NOT NULL, PRIMARY KEY (CorrectionID,BillLineID,GoodsReceiptLineID)"),
]
# 唯一索引：由Access阻止指定键重复，补充Python的跨表业务检查。
INDEXES = ["CREATE UNIQUE INDEX ux_Correction_Event ON CorrectionHeader (EventID) WITH IGNORE NULL"]
# 外键清单：依次为子表、子字段、父表和父键，建库时据此建立参照完整性。
FKS = [
    ("CorrectionHeader","BillID","Bill","BillID"),
    ("CorrectionHeader","OriginalEventID","LedgerEvent","EventID"),
    ("CorrectionHeader","ProposedBy","Employee","EmployeeID"),
    ("CorrectionHeader","ApprovedBy","Employee","EmployeeID"),
    ("CorrectionHeader","EventID","LedgerEvent","EventID"),
    ("CorrectionLine","CorrectionID","CorrectionHeader","CorrectionID"),
    ("CorrectionLine","BillLineID","BillLine","BillLineID"),
    ("CorrectionLine","GoodsReceiptLineID","GoodsReceiptLine","GoodsReceiptLineID"),
]


class Corrections:
    # 核验原事件及后续依赖；已付款或已分摊价差的票不能直接整票冲销。
    # 参数：event_id、date；self表示当前服务或控件实例（若有）。
    def _reversible_vendor_bill(self, event_id, date):
        event = self.one("SELECT EventKind,BizDate FROM LedgerEvent WHERE EventID=?", event_id)
        if not event:
            raise RuleError("未找到指定过账事件。请在凭证分录中查看事件编号。")
        if event["EventKind"] != "BillMatched":
            raise RuleError("通用纠错仅受理无后续业务的已确认供方发票。销售退回、库存估值、信用调整须走相应业务流程。")
        if day(date) < day(event["BizDate"]):
            raise RuleError("更正日期不得早于原事件日期。")
        bill = self.one("SELECT BillID FROM Bill WHERE EventID=? AND BillStatus='Posted'",event_id)
        if not bill:
            raise RuleError("原事件缺少已过账供方发票。")
        bill_id = bill["BillID"]
        if self.one("SELECT PaymentID FROM PaymentAlloc WHERE BillID=?",bill_id):
            raise RuleError("该发票已有付款核销，禁止直接全额冲销。")
        if self.one("SELECT AdjustmentID FROM CostAdjustment WHERE BillID=?",bill_id):
            raise RuleError("价差已经分摊至库存或成本，须先处理下游成本影响。")
        if self.one("SELECT CorrectionID FROM CorrectionHeader WHERE OriginalEventID=? AND CorrectionStatus='Posted'",event_id):
            raise RuleError("此原始事件已冲销。")
        return bill_id

    # 会计提出原因及原票引用，申请阶段不改变原业务会计余额。
    # 参数：actor、date、event_id、reason、request_key；self表示当前服务或控件实例（若有）。
    # @action负责共同授权与事务边界；函数内异常会向外传播，撤销本次尚未提交的业务写入。
    @action("会计")
    def propose_correction(self, actor, date, event_id, reason, request_key=None):
        bill_id = self._reversible_vendor_bill(int(event_id),date)
        note = str(reason or "").strip()
        if not note or len(note) > 255:
            raise RuleError("请填写 1–255 字的纠错原因和原始证据。")
        if self.one("SELECT CorrectionID FROM CorrectionHeader WHERE OriginalEventID=? AND CorrectionStatus='Proposed'",event_id):
            raise RuleError("已有待复核的纠错申请。")
        return self.insert("CorrectionHeader",BillID=bill_id,OriginalEventID=event_id,ProposedBy=actor,
                           ProposedDate=day(date),ReasonText=note,CorrectionStatus="Proposed")

    # 经理独立批准后追加反向凭证与释放明细，历史原票保持可追溯。
    # 参数：actor、date、correction_id、request_key；self表示当前服务或控件实例（若有）。
    # @action负责共同授权与事务边界；函数内异常会向外传播，撤销本次尚未提交的业务写入。
    @action("经理")
    def post_correction(self, actor, date, correction_id, request_key=None):
        hdr = self.one("SELECT * FROM CorrectionHeader WHERE CorrectionID=?",correction_id)
        if not hdr or hdr["CorrectionStatus"] != "Proposed":
            raise RuleError("请选择待复核的纠错申请。")
        if actor==hdr["ProposedBy"] or day(date)<day(hdr["ProposedDate"]):
            raise RuleError("更正须由另一人于制单当日或以后复核。")
        bill = self._reversible_vendor_bill(hdr["OriginalEventID"], date)
        matched = self.all("SELECT M.BillLineID,M.GoodsReceiptLineID,M.MatchedQty,M.PPVAmount,L.BillPrice FROM BillMatch AS M INNER JOIN BillLine AS L ON M.BillLineID=L.BillLineID WHERE L.BillID=?",bill)
        original = self.all("SELECT L.AccountCode,L.Debit,L.Credit FROM JournalLine AS L INNER JOIN JournalHeader AS H ON L.JournalID=H.JournalID WHERE H.EventID=? ORDER BY L.LineID",hdr["OriginalEventID"])
        if not matched or len(original)<2:
            raise RuleError("原发票缺少匹配行或完整凭证，须人工调查。")
        reversing = self.event("BillCorrection",actor,date,reversal=hdr["OriginalEventID"])
        for row in matched:
            invoice = money(row["MatchedQty"] * D(row["BillPrice"]))
            ppv = money(row["PPVAmount"])
            self.execute("INSERT INTO CorrectionLine (CorrectionID,BillLineID,GoodsReceiptLineID,ReleasedQty,BaseAmount,InvoiceAmount,PPVAmount) VALUES (?,?,?,?,?,?,?)",
                         correction_id,row["BillLineID"],row["GoodsReceiptLineID"],row["MatchedQty"],
                         invoice-ppv,invoice,ppv)
        self.journal(reversing,[(line["AccountCode"],line["Credit"],line["Debit"]) for line in original])
        self.update("CorrectionHeader","CorrectionID",correction_id,CorrectionStatus="Posted",
                    ApprovedBy=actor,EventID=reversing)
        return int(correction_id)
