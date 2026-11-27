# 中文阅读说明：报表翻译：转换展示标签及文本，不重新计算报表，也不修改数据库事实。
# 本次仅补充注释：金额与业务规则以现有代码为准，SQL字符串及可执行语句保持原样。
"""English labels for report output. Recorded business facts, identifiers and notes stay intact."""
import re


_LABELS = {
    # Reports and registers
    "库存":"Inventory", "应收账龄":"Receivables aging", "应付与暂估":"Payables and GRNI",
    "三单匹配":"Three-way matching", "销售毛利":"Gross profit", "银行调节":"Bank reconciliation",
    "五项勾稽":"Five control reconciliations", "试算平衡":"Trial balance",
    "凭证分录":"Journal entries", "坏账准备":"Loss allowance", "逾期迁徙":"Receivables roll rates",
    "供应商履约":"Supplier performance", "补货预测":"Demand and reorder forecast",
    "审计预警":"Audit exceptions", "操作日志":"Activity log",
    "资产负债与利润":"Financial position and profit", "动态授信":"Credit availability",
    "采购订单":"Purchase orders", "采购订单行":"Purchase order lines",
    "供应商发票":"Supplier invoices", "销售单":"Sales invoice", "销售退货":"Sales returns register",
    "事件索引":"Posting event index", "成本流水":"Inventory movements",
    "信用快照":"Credit snapshots", "审批日志":"Approval log", "银行流水":"Bank transactions",
    # Table and ledger columns
    "商品ID":"Product ID", "商品":"Product", "在手数量":"On hand",
    "账面金额":"Carrying amount", "移动均价":"Moving average cost",
    "员工":"Employee", "编号":"ID", "客户":"Customer", "到期日":"Due date",
    "逾期天数":"Days overdue", "账龄":"Aging bucket", "应收原额":"Gross receivables",
    "供应商ID":"Supplier ID", "收货暂估":"Goods received, not invoiced", "应付未清":"Outstanding payables",
    "发票ID":"Invoice ID", "发票号":"Invoice reference", "订单行":"PO line",
    "票量":"Invoice quantity", "累计实收":"Quantity received to date",
    "订单价":"PO unit price", "发票价":"Invoice unit price", "截止日状态":"Status as of date",
    "确认价差":"Recognized PPV", "净销售":"Net sales", "净成本（含分摊PPV）":"Net cost incl. allocated PPV",
    "毛利":"Gross profit", "毛利率":"Gross margin %", "项目":"Item", "参考号 / 说明":"Reference / explanation",
    "金额":"Amount", "核对项目":"Control account", "独立业务明细":"Subledger balance",
    "总账余额":"GL balance", "差额（明细－总账）":"Difference (subledger less GL)",
    "科目号":"Account code", "名称":"Name", "借方余额":"Debit balance", "贷方余额":"Credit balance",
    "事件":"Event", "凭证":"Journal", "业务日":"Transaction date", "类型":"Type",
    "科目":"Account", "借方":"Debit", "贷方":"Credit", "请求号":"Request key",
    "运行":"Run ID", "测算日":"Measurement date", "状态":"Status", "原额":"Gross amount",
    "计提率":"Loss rate", "目标准备":"Target allowance", "观测月末":"Observation interval",
    "原账龄":"Opening bucket", "流向":"Destination", "涉及销售单数":"Invoices",
    "期初同档原额":"Opening bucket balance", "转移金额":"Amount transferred", "金额占比":"Share of opening balance",
    "说明":"Notes", "到期行数":"PO lines due", "准时完整率":"On-time in-full %",
    "首批足额率":"First-delivery fill %", "评分":"Score", "样本提示":"Sample note",
    "版本":"Policy version", "模型":"Model", "有效周":"Usable weeks",
    "预测本/周":"Forecast units/week", "基线MAE":"Baseline MAE", "岭回归MAE":"Ridge MAE",
    "安全库存":"Safety stock", "再订货点":"Reorder point", "目标":"Order-up-to level",
    "预警号":"Case ID", "规则":"Rule", "证据":"Evidence", "调查结论":"Review conclusion",
    "日志ID":"Log ID", "实际操作时间（最近200条）":"Actual timestamp (latest 200)", "动作":"Action",
    "结果":"Result", "记录":"Record", "风险":"Risk", "基础额度":"Base credit limit",
    "欠款原额":"Gross exposure", "超30天余额":"Balance over 30 days past due",
    "损失率":"Loss rate", "有效额度":"Effective limit", "可用额度":"Available credit",
    "赊销":"Credit sale", "类别":"Category", "金额（港元）":"Amount (HKD)",
    "订单":"Purchase order", "登记日":"Recorded on", "触发流水":"Trigger movement",
    "触发时库存位置":"Inventory position at trigger", "补至数量":"Order-up-to level",
    "行号":"Line ID", "数量":"Quantity", "约定单价":"Agreed unit price",
    "承诺日":"Promised date", "发票":"Supplier invoice", "外部号":"External reference",
    "到票日":"Invoice received", "处理说明":"Processing notes", "退货单":"Return ID",
    "原销售":"Original sale", "验收日":"Inspection date", "被冲事件":"Reversed event",
    "流水":"Movement ID", "数量变化":"Quantity change", "金额变化":"Value change",
    "生效日":"Effective date", "等级":"Rating", "实际操作时刻":"Actual timestamp", "操作":"Action",
    "科目 / 商品":"Account / product", "借方 / 数量变动":"Debit / quantity change",
    "贷方 / 金额变动":"Credit / value change", "业务 / 截止日期":"Business / as-of date",
    # Balances, account names, calculated rows and flags
    "应收":"Receivables", "应付":"Payables", "暂估":"GRNI", "调节后银行":"Adjusted bank balance",
    "银行存款":"Cash at bank", "库存商品":"Merchandise inventory", "应收账款":"Accounts receivable",
    "应付账款":"Accounts payable", "收货暂估负债":"Goods received, not invoiced (GRNI)",
    "销售收入":"Sales revenue", "销售成本":"Cost of goods sold", "期初权益":"Opening equity",
    "销售退回":"Sales returns", "信用减值损失":"Credit impairment expense",
    "采购价格差异":"Purchase price variance (PPV)", "应付客户退款":"Refunds payable",
    "经营":"Operating results", "资产":"Assets", "负债权益":"Liabilities and equity",
    "核对":"Reconciliation", "净销售收入":"Net sales revenue", "净销售成本":"Net cost of sales",
    "尚未分配的采购价差":"Unallocated PPV", "累计利润":"Cumulative profit",
    "减：坏账准备":"Less: loss allowance", "应收净额":"Net receivables",
    "资产合计":"Total assets", "负债合计":"Total liabilities",
    "权益（含累计利润）":"Equity including cumulative profit",
    "负债与权益合计":"Total liabilities and equity", "资产 − 负债 − 权益":"Assets less liabilities and equity",
    "期末":"Period end", "截止日":"As-of date", "零差额":"Zero difference",
    "期末余额":"Closing balance", "本期利润":"Period profit", "资产总额":"Total assets",
    "银行账面":"Book cash balance", "坏账准备贷余":"Allowance credit balance",
    "合计":"Total", "高":"High", "中":"Medium", "低":"Low", "现结":"Cash sale",
    "冻结":"Frozen", "可申请":"Eligible", "已锁期":"Closed", "期间开放":"Open",
    "未到期":"Current", "1–30天":"1–30 days", "31–60天":"31–60 days",
    "61–90天":"61–90 days", "90天以上":"Over 90 days",
    "收到货款":"Payment received", "退货抵欠":"Return applied to AR",
    "实际账套金额分流；逾期不等于最终损失":"Observed flows in the ledger; delinquency is not a final loss.",
    "样本不足":"Insufficient history", "至少需相邻两个月末且期初有未清销售单。计提沿用经批准准备矩阵。":
        "Requires two consecutive month-ends and an opening receivable. The approved provision matrix remains in use.",
    "样本少于5行":"Fewer than five lines", "可复核":"Ready for review",
    "期初人工参数":"Opening manual policy", "已批参数（样本不足）":"Approved fallback policy (limited history)",
    "教学参数（冷启动）":"Teaching policy (cold start)", "校历岭回归（滚动验证）":"Calendar ridge regression (rolling validation)",
    "近4周移动平均":"Four-week moving average", "教学准备矩阵 v1":"Teaching provision matrix v1",
    "待确认（截至该日）":"Unconfirmed at cutoff", "已冲销":"Reversed", "已确认":"Posted",
    "对账单期末":"Statement closing balance", "原始银行对账单":"Original bank statement",
    "总账银行":"Bank GL", "待银行复核":"Bank review pending",
    "待查流水需先核对":"Unexplained statement entries require review",
    "原始期末＋未达收付":"Statement balance plus outstanding book items",
    "缺少当日对账单":"Statement unavailable", "请选择银行对账单的截止日":"Select a bank statement end date",
    "收款":"Cash receipt", "供应商付款":"Supplier payment", "客户退款":"Customer refund",
    "未达：收款":"Outstanding receipt", "未达：供应商付款":"Outstanding supplier payment",
    "未达：客户退款":"Outstanding customer refund", "银行侧待查":"Unmatched statement entry",
    # Only exact matches for built-in fixture names. Never translate fragments of a supplier's name.
    "A5 笔记本":"A5 notebook", "黑色签字笔":"Black rollerball pen",
    "摄影社":"Photography Club", "辩论社":"Debate Club", "散客":"Walk-in customer",
    "校园纸品供应社":"Campus Paper Supplies",
    "采购员":"Purchasing clerk", "经理":"Manager", "仓管员":"Warehouse clerk",
    "应付会计":"AP accountant", "出纳":"Cashier", "销售员":"Sales clerk", "会计":"Accountant",
    "数量及价格检查通过":"Quantity and price checks passed",
    "期初银行 500；笔记本 10 本，价值 80。":"Opening bank balance 500; 10 notebooks carried at 80.",
}

_LABELS.update({"演示"+role:"Demo "+_LABELS[role] for role in
                ("采购员","经理","仓管员","应付会计","出纳","销售员","会计")})

_DYNAMIC = [
    (r"记录 #(\d+)", r"Record #\1"),
    (r"事件 #(\d+) · ([A-Za-z0-9_]+) · (.+?) · 原事件 (—|\d+)",
     r"Event #\1 · \2 · \3 · Original event \4"),
    (r"事件 #(\d+)( · .+)?", lambda m: f"Event #{m[1]}{m[2] or ''}"),
    (r"银行行 #(\d+)( · .+)?", lambda m: f"Bank line #{m[1]}{m[2] or ''}"),
    (r"库存流水 #(\d+)", r"Inventory movement #\1"),
    (r"总账凭证 #(\d+)", r"Journal #\1"),
    (r"商品 (\d+)", r"Product \1"),
    (r"(\d+) 张销售单", r"\1 sales invoice(s)"),
    (r"事件 (\d+) 没有凭证。", r"Event \1 has no journal."),
    (r"事件 (\d+) 借贷差额 ([-\d.]+)。", r"Event \1 has a debit-credit difference of \2."),
    (r"同人同供方7天内订单 (\[[\d, ]+\])，单笔均小于500，合计 ([-\d.]+)。请复核用途及审批。",
     r"POs \1 share one preparer and supplier within seven days. Each is below 500; total \2. Review purpose and approvals."),
    (r"银行行#(\d+)，事件#(\d+)。(.*)", r"Bank line #\1, event #\2. \3"),
    (r"行 (\d+)：开票 ([\d.]+)，可匹配 ([\d.]+)，缺 ([\d.]+)",
     r"Line \1: invoiced \2, eligible quantity \3, short by \4"),
    (r"行 (\d+)：票价 ([\d.]+) 与订单价 ([\d.]+) 超出 ±2%",
     r"Line \1: invoice price \2 differs from PO price \3 by more than 2%"),
    (r"行 (\d+)：供应商不符或订单尚未获批", r"Line \1: supplier mismatch or PO not approved"),
]


# 转换报表文本值的显示语言，不改变数字。
# 参数：text；self表示当前服务或控件实例（若有）。
def english_value(text):
    """Translate an exact UI label or a recognized generated row; preserve other data."""
    if not isinstance(text,str):
        return text
    if text in _LABELS:
        return _LABELS[text]
    for pattern,replacement in _DYNAMIC:
        match=re.fullmatch(pattern,text)
        if match:
            return replacement(match) if callable(replacement) else match.expand(replacement)
    if text.startswith("行 ") and "；" in text:
        return "; ".join(english_value(reason) for reason in text.split("；"))
    return text
