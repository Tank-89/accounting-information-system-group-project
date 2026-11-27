# 中文阅读说明：消息翻译：将固定及动态中文提示转换为英文；无法识别的内容保留原文。
# 本次仅补充注释：金额与业务规则以现有代码为准，SQL字符串及可执行语句保持原样。
"""English wording for business-rule rejections and generated notices.

Business modules raise Chinese RuleError text. The desktop UI shows that text as-is in Chinese
mode and passes it through english_message() in English mode. Recorded data is never changed."""
import re

_STATIC = {
    # core.py
    "请求号最多 72 个字符。": "A request key may contain at most 72 characters.",
    "写入事务不可嵌套。": "Write transactions cannot be nested.",
    "相同请求号已用于其他内容，请核对提交。": "This request key was already used for a different submission. Check the entry.",
    "业务日期不在开放会计期间内。": "The business date is not within an open accounting period.",
    "该员工已停用，不能办理或审批业务。": "This employee is deactivated and cannot process or approve transactions.",
    "此账套已有写入窗口，请关闭另一窗口或使用独立副本。": "Another window is already writing to this workbook. Close it or use a separate copy.",
    "请在当前业务提交后再备份。": "Finish the current transaction before backing up.",
    "备份目标已存在，请换一个文件名。": "The backup target already exists. Choose another filename.",
    "事件号应为整数。": "The event ID must be a whole number.",
    "分录须至少两行，每行只许借或贷一侧有正数。": "A journal needs at least two lines, each with a positive amount on one side only.",
    "借贷不平，整笔回滚。": "Debits do not equal credits. The whole entry was rolled back.",
    "商品已有更晚的库存流水。请在开放期追加更正。": "The product already has a later stock movement. Add a correction in the open period.",
    "本次操作将导致无效库存数量或金额。": "This action would leave an invalid stock quantity or value.",
    "零库存不能有残留成本。": "Zero stock cannot carry a residual cost.",
    # purchasing.py
    "数量及编号须为正整数。": "Quantities and IDs must be positive integers.",
    "金额须为有效的两位小数；单价和结算金额须大于零。": "Amounts must have at most two decimals; prices and settlement amounts must be positive.",
    "必须输入至少一行明细。": "Enter at least one line.",
    "明细列数有误，请按页面示例输入。": "Wrong number of columns in a line. Follow the on-screen example.",
    "同一张单据不能重复录入相同行号或商品。": "The same line or product cannot appear twice on one document.",
    "外部单号或银行参考号应有 1 至 60 个字符。": "External references and bank references need 1 to 60 characters.",
    "找不到采购订单。": "Purchase order not found.",
    "找不到供应商发票。": "Supplier invoice not found.",
    "供应商不存在。": "Supplier does not exist.",
    "承诺日期不能早于订货日期。": "The promised date cannot be before the order date.",
    "只可认领当日及以前的待审补货草稿。": "Only replenishment drafts dated today or earlier can be claimed.",
    "请先调整采购建议，补录有效的采购单价，再认领提交。": "Edit the replenishment draft and enter a valid unit price before claiming it.",
    "订单须先由采购员确认提交。": "The purchasing clerk must submit the order first.",
    "制单或认领人员不能审批同一订单。": "The preparer or claimant cannot approve the same order.",
    "审批日期不能早于订货日期。": "The approval date cannot be before the order date.",
    "只能取消尚未完成或关闭的采购订单。": "Only open purchase orders can be cancelled.",
    "制单或认领人员不能取消同一订单。": "The preparer or claimant cannot cancel the same order.",
    "取消日期不能早于订货日期。": "The cancellation date cannot be before the order date.",
    "请填写 2–200 字的取消原因。": "Enter a cancellation reason of 2 to 200 characters.",
    "存在未确定单价，请采购员先维护草稿价格。": "A line has no agreed price. The purchasing clerk must set the draft price first.",
    "收货须有当日及以前已批准的采购订单。": "Goods can only be received against a purchase order approved on or before this date.",
    "同一供应商的该发票号已登记，请选择已有发票进行重验。": "This invoice number is already registered for the supplier. Select the existing invoice to re-match.",
    "该发票已经确认，应付不能重复记账。": "This invoice is already posted. The payable cannot be recorded twice.",
    "重验日期不能早于到票日期。": "The matching date cannot be before the invoice date.",
    "数量及价格检查通过": "Quantity and price checks passed",
    "该银行付款参考号已被使用。": "This bank payment reference is already used.",
    "发票存在待处理或已生效的更正，不能付款。": "The invoice has a pending or posted correction and cannot be paid.",
    "付款不能早于发票确认日。": "Payment cannot be dated before the invoice was posted.",
    "仅可调整待认领的自动采购建议。": "Only unclaimed automatic replenishment drafts can be edited.",
    "业务日期或预计交付日不合理。": "The business date or expected delivery date is not valid.",
    "只可分摊已确认发票的采购价差。": "Purchase price variance can only be allocated for posted invoices.",
    "发票存在待处理或已生效的更正，不能分摊价差。": "The invoice has a pending or posted correction. Variance cannot be allocated.",
    "此发票的价差已分摊。": "The variance on this invoice is already allocated.",
    "调整日期早于发票确认日。": "The adjustment date is before the invoice posting date.",
    "请输入 1–255 字的分摊依据，引用复核底稿。": "Enter an allocation rationale of 1 to 255 characters that cites the review working paper.",
    "本张发票没有待分摊的采购价差。": "This invoice has no unallocated purchase price variance.",
    "尚有价差商品未提供分配底稿。": "Some products with variance have no allocation line.",
    # sales.py
    "请填写 1 至 60 个字符的银行参考号。": "Enter a bank reference of 1 to 60 characters.",
    "找不到该客户。": "Customer not found.",
    "到期日不能早于制单日。": "The due date cannot be before the order date.",
    "销售单至少需要一个商品。": "A sales order needs at least one product.",
    "每条销售明细需要商品编号、数量、单价。": "Each sales line needs a product ID, quantity and unit price.",
    "商品不存在或在销售单上重复。": "Product does not exist or appears twice on the order.",
    "仅待审的赊销单需要经理批准。": "Only submitted credit sales need manager approval.",
    "制单人不能审批自己的销售单。": "The preparer cannot approve their own sales order.",
    "审批日期不能早于制单。": "The approval date cannot be before the order date.",
    "现结单须由出纳确认全额到账，且状态应为 Draft。": "A cash sale must be confirmed by the cashier with full payment received, and must still be a draft.",
    "社团赊销须先获经理批准，再由仓管员交货。": "A club credit sale needs manager approval before the storekeeper delivers.",
    "交货日须在制单／审批日与到期日之间。": "The delivery date must fall between the order/approval date and the due date.",
    "本单已有更晚的结算事件，请在最近结算日或以后登记。": "This order already has a later settlement. Use the latest settlement date or later.",
    "收款只能核销同一客户截至该日已经交货的销售单。": "A receipt can only settle sales delivered to the same customer on or before this date.",
    "退货不得早于原销售交货日，且原单必须已过账。": "A return cannot predate the original delivery, and the original sale must be posted.",
    "退货行必须来自当前销售单。": "Return lines must belong to the selected sales order.",
    "请选择仓库已验收、尚未过账的退货单。": "Select a return that the warehouse has accepted but that is not yet posted.",
    "会计须独立于验收人，并在验收当日或以后确认。": "The accountant must differ from the inspector and post on or after the acceptance date.",
    "退货单没有明细。": "The return has no lines.",
    "累计退货超过原销售数量。": "Cumulative returns exceed the quantity originally sold.",
    "请选择截至本日已经过账的退货单。": "Select a return posted on or before this date.",
    "该银行付款参考号已使用。": "This bank payment reference is already used.",
    # finance.py
    "该业务日没有会计期间。": "No accounting period covers this business date.",
    "销售单应收出现负数，请先检查退款及核销。": "A sales order has a negative receivable. Check refunds and allocations first.",
    "须选择该会计期间最后一天。": "Select the last day of the accounting period.",
    "请核对运行编号及期末日期。": "Check the run ID and the period-end date.",
    "准备人与批准人须不同。": "The preparer and the approver must be different people.",
    "输入已改变。请会计重新生成测算，再由经理批准。": "Inputs have changed. The accountant must prepare the calculation again before the manager approves.",
    "请先导入该截止日对账单。": "Import the bank statement for this date first.",
    "请选择银行调节表中的待查银行行号和未达收付事件号。": "Select an unmatched bank line ID and an outstanding cash event ID from the bank reconciliation.",
    "请写4至150字的核对证据或银行回单编号。": "Enter 4 to 150 characters of evidence or the bank receipt number.",
    "银行金额和收付方向必须与所选事件完全一致。": "The bank amount and direction must exactly match the selected event.",
    "银行清算日期早于账面业务日，请核查录入日期。": "The bank clearing date is before the book date. Check the entry date.",
    "经办人不得复核本人的收付。": "The person who recorded the cash movement cannot review it.",
    "对账单截止日须为会计期末。": "The statement end date must be the period end.",
    "流水需有本期日期、有效参考号和非零带符号金额。": "Each statement line needs a date in this period, a valid reference and a non-zero signed amount.",
    "同一文件含重复流水号，请核对原始对账单。": "The file contains duplicate references. Check the original statement.",
    "对账单期初加全部流水与期末不同。": "Opening balance plus all lines does not equal the closing balance.",
    "本期已有内容不同的原始对账单，请核实后再导入。": "A different statement already exists for this period. Verify before importing again.",
    "本期银行期初与上期对账单期末不符。": "This period's opening balance differs from the previous statement's closing balance.",
    "请先导入所选期末的完整银行对账单。": "Import the complete bank statement for the selected period end first.",
    "出纳不能复核本人收付款。": "The cashier cannot review their own receipts and payments.",
    "银行清算日期早于账面业务日，请核查。": "The bank clearing date is before the book date. Please check.",
    "银行调节仍有差异，不能签核。": "The bank reconciliation still has a difference and cannot be signed off.",
    "请选择本期最后一天。": "Select the last day of the period.",
    "请先复核并锁定以前的会计期间。": "Review and close earlier accounting periods first.",
    "五项勾稽尚未全部通过，请查看五项勾稽和银行调节。": "Not all five control reconciliations pass. Check the reconciliation and bank reports.",
    "银行流水或未达清单有变动，需要会计重新复核。": "Bank lines or outstanding items changed. The accountant must review again.",
    "本期须完成与最新应收一致的坏账准备测算及审批。": "An approved loss-allowance run matching the latest receivables is required for this period.",
    "存在尚未处置的采购价格差异。": "There is unresolved purchase price variance.",
    "存在已提出、尚未由经理复核的供方发票纠错。": "A supplier invoice correction is awaiting manager review.",
    "试算表不平衡。": "The trial balance does not balance.",
    "存在借贷不平衡的单张凭证。": "A journal entry does not balance.",
    "有已过账事件缺少凭证。": "A posted event has no journal entry.",
    "预警不存在或复核日期过早。": "The audit case does not exist or the review date is too early.",
    "请写2至250字的调查结论。": "Enter a review conclusion of 2 to 250 characters.",
    "该项已结案。": "This case is already closed.",
    "收款": "Cash receipt", "供应商付款": "Supplier payment", "客户退款": "Customer refund",
    # corrections.py
    "未找到指定过账事件。请在凭证分录中查看事件编号。": "Posted event not found. Look up the event ID in the journal entries report.",
    "通用纠错仅受理无后续业务的已确认供方发票。销售退回、库存估值、信用调整须走相应业务流程。": "General corrections only cover posted supplier invoices without later activity. Use the sales return, inventory valuation or credit processes otherwise.",
    "更正日期不得早于原事件日期。": "The correction date cannot be before the original event date.",
    "原事件缺少已过账供方发票。": "The original event has no posted supplier invoice.",
    "该发票已有付款核销，禁止直接全额冲销。": "The invoice already has payments allocated and cannot be fully reversed.",
    "价差已经分摊至库存或成本，须先处理下游成本影响。": "Variance was already allocated to inventory or cost of sales. Resolve the downstream effect first.",
    "此原始事件已冲销。": "This original event is already reversed.",
    "请填写 1–255 字的纠错原因和原始证据。": "Enter a correction reason and evidence of 1 to 255 characters.",
    "已有待复核的纠错申请。": "A correction request is already awaiting review.",
    "请选择待复核的纠错申请。": "Select a correction request awaiting review.",
    "更正须由另一人于制单当日或以后复核。": "A different person must review the correction on or after the request date.",
    "原发票缺少匹配行或完整凭证，须人工调查。": "The original invoice lacks matching lines or a complete journal. Investigate manually.",
    # analytics.py
    "校历及缺货开关仅允许0或1。": "Calendar and stock-out flags must be 0 or 1.",
    "商品不存在。": "Product does not exist.",
    "周起始日必须为周一。": "Week start dates must be Mondays.",
    "实际销量须为非负整数，只能导入已结束周；未来校历的销量栏留空。": "Actual units must be non-negative integers for completed weeks only. Leave units blank for future calendar weeks.",
    "已知提前期必须为正数且须来自已结束周。": "Known lead times must be positive and come from completed weeks.",
    "已有较晚生效的版本，不可倒序发布。": "A later policy version is already in effect. Versions cannot be published out of order.",
    # app.py / entry_ui.py
    "无效模板": "Invalid template",
    "找不到该事件。": "Event not found.",
    "请通过新建按钮使用模板副本。": "Use the New buttons to work on a copy of the template.",
    "这不是本系统的完整 Access 账套。": "This is not a complete Access workbook for this system.",
    "请通过账套管理使用模板的工作副本。": "Use the Workbooks tab to open a working copy of the template.",
    "请先按「加入明细」，再提交本单。": "Click Add line before submitting this document.",
    "数量和价格均通过检查。": "Quantity and price checks passed.",
    "启动失败": "Start-up failed",
}

_TITLES = {
    "明细编号": "Line ID", "退回数量": "Return quantity", "商品编号": "Product ID",
    "销售数量": "Sales quantity", "分配金额": "Allocation amount", "销售单价": "Selling price",
    "退款金额": "Refund amount", "收款核销": "receipt allocation", "退货": "return",
}

# 将岗位相关提示转换为英文显示。
# 参数：text；self表示当前服务或控件实例（若有）。
def _roles(text):
    from i18n_reports import english_value
    return ", ".join(english_value(r) for r in text.split("、"))

# 查找固定标签的英文对应文字。
# 参数：text；self表示当前服务或控件实例（若有）。
def _label(text):
    from i18n import LABELS
    return LABELS.get(text, text)

_DYNAMIC = [
    (r"商品 (\d+) 不存在。", r"Product \1 does not exist."),
    (r"订单不存在第 (\d+) 行。", r"The order has no line \1."),
    (r"订单行 (\d+) 尚余 (\S+) 本／件，不能收 (\S+)。", r"PO line \1 has \2 units outstanding; cannot receive \3."),
    (r"采购订单行 (\d+) 不存在。", r"PO line \1 does not exist."),
    (r"发票 (\d+) 尚未确认，或与选定供应商不符。", r"Invoice \1 is not posted or belongs to a different supplier."),
    (r"发票 (\d+) 未付 (\S+)，不足以核销 (\S+)。", r"Invoice \1 has \2 unpaid, which is less than the \3 allocated."),
    (r"商品 (\d+) 的库存、已售份额应同方向且合计等于本票商品价差。", r"For product \1 the inventory and cost-of-sales shares must have the same sign and sum to the invoice variance."),
    (r"商品 (\d+) 可用库存或账面金额不足以承担价差。", r"Product \1 has insufficient stock or carrying value to absorb the variance."),
    (r"(.+?)必须为正整数。", lambda m: f"{_TITLES.get(m[1], m[1])} must be a positive integer."),
    (r"(.+?)须为大于零且最多两位小数的金额。", lambda m: f"{_TITLES.get(m[1], m[1])} must be a positive amount with at most two decimals."),
    (r"请至少录入一行(.+?)。", lambda m: f"Enter at least one {_TITLES.get(m[1], m[1])} line."),
    (r"(.+?)明细需要编号和数量／金额。", lambda m: f"Each {_TITLES.get(m[1], m[1])} line needs an ID and a quantity or amount."),
    (r"(.+?)中的同一编号只能出现一次。", lambda m: f"Each ID may appear only once in the {_TITLES.get(m[1], m[1])} lines."),
    (r"未找到销售单 (\d+)。", r"Sales order \1 not found."),
    (r"赊销冻结：超过30天欠款 (\S+)，损失率 (\S+)，请确认客户资格或选现结。", r"Credit frozen: \1 is more than 30 days overdue and the loss rate is \2. Confirm eligibility or sell for cash."),
    (r"本单 (\S+) 超过可用额度 (\S+)。", r"This order of \1 exceeds the available credit of \2."),
    (r"商品 (\d+) 仅有 (\S+) 件，本次申请 (\S+) 件。", r"Product \1 has only \2 units; \3 requested."),
    (r"收款参考号 (.+) 已存在。", r"Receipt reference \1 already exists."),
    (r"销售单 (\d+) 仅剩 (\S+)，不可核销 (\S+)。", r"Sales order \1 has only \2 outstanding; cannot allocate \3."),
    (r"原销售行 (\d+) 售出 (\S+) 件，尚可退 (\S+) 件。", r"Original line \1 sold \2 units; \3 can still be returned."),
    (r"该退货单尚可退款 (\S+)。", r"Only \1 can still be refunded on this return."),
    (r"销售单 (\d+) 的迁徙金额与期初余额不符，请复核核销及退货。", r"Roll-rate flows for sales order \1 do not match its opening balance. Check allocations and returns."),
    (r"历史对账单已存在同方向参考号：(.+)", r"An earlier statement already has reference \1 in the same direction."),
    (r"无法唯一匹配银行流水：(.+?)。请先核实业务收入或支出。", r"Bank line \1 cannot be matched uniquely. Verify the receipt or payment first."),
    (r"(\d{4}-\d{2}-\d{2}) 已有其他历史输入；为保护训练版本，本次未写入。", r"Week \1 already has different history. Nothing was written, to protect the training version."),
    (r"数据库不存在：(.+)", r"Database not found: \1"),
    (r"日期格式应为 YYYY-MM-DD：(.*)", r"Dates must be entered as YYYY-MM-DD: \1"),
    (r"(.+?)：请输入有效数字。", lambda m: _label(m[1]) + ": enter a valid number."),
    (r"此操作需要岗位：(.+)", lambda m: "This action requires the role: " + _roles(m[1])),
    (r"请填写或选择：(.+)", lambda m: "Enter or select: " + _label(m[1])),
    (r"CSV 表头应为 (.+)", r"CSV headers must be \1"),
    (r"业务已保存 #(\d+)，重新查询可查看详情。(.*)", r"Transaction #\1 was saved; refresh to see details. \2"),
    (r"自动补货草稿 #(\d+)，建议 (\d+) 本", r"Replenishment draft #\1 for \2 units"),
    (r"操作日志 (\d+)：(\w+)，(.*)", r"Activity log \1: \2, \3"),
    (r"订单 #(\d+) (Closed|Cancelled)。(.*)", r"Purchase order #\1 \2. \3"),
    (r"未知报表：(.+)", r"Unknown report: \1"),
]


# 按固定词条或动态消息规则生成英文提示，保留无法识别内容。
# 参数：text；self表示当前服务或控件实例（若有）。
def english_message(text):
    """Return the English wording for a known Chinese message; otherwise return the text unchanged."""
    if not isinstance(text, str):
        return text
    if text in _STATIC:
        return _STATIC[text]
    for pattern, replacement in _DYNAMIC:
        match = re.fullmatch(pattern, text)
        if match:
            return replacement(match) if callable(replacement) else match.expand(replacement)
    return text
