# 中文阅读说明：界面翻译：保留原始业务值，只改变控件显示文字，避免切换语言改变编号或金额。
# 本次仅补充注释：金额与业务规则以现有代码为准，SQL字符串及可执行语句保持原样。
"""Presentation-only translations. Business keys and database records stay in their original form."""
import re
import tkinter as tk
from tkinter import ttk

LABELS = {}
# 把翻译对照文本解析成词典供查找使用。
# 参数：text；self表示当前服务或控件实例（若有）。
def pairs(text):
    for line in text.strip().splitlines():
        zh,en=line.split('|',1);LABELS[zh]=en
pairs("""
校园文具店 AIS · 会计工作台|Campus Stationery AIS
校园文具店  /  会计工作台|Campus Stationery  /  Accounting
模拟岗位|Demo role
业务 / 截止日期|Business / as-of date
应用日期|Apply date
报表中心|Reports
业务办理|Transactions
单据与凭证|Documents & journals
账套管理|Workbooks
业务报表|Business reports
查询|Run report
导出 CSV|Export CSV
刷新单据|Refresh documents
追溯事件号|Event ID
查凭证与库存|Trace journal & stock
新建期初练习|Start opening workbook
查看九月已结账样例|Open September example
打开已有账套|Open a workbook
备份当前账套|Back up workbook
从 9 月 1 日开始录入。银行 500 元，笔记本 10 本。|Start on 1 September with HKD 500 in the bank and 10 notebooks.
创建已完成业务的副本，查看九月凭证、试算平衡及五项勾稽。|Create a closed September copy to inspect journals, the trial balance and reconciliations.
继续先前的练习，或打开从备份还原的副本。|Continue a previous exercise or open a restored backup.
关闭数据库连接后复制当前 .accdb，再重新连接当前账套。|Close the connection, copy the Access file, then reconnect.
标准模板保存在 data；练习和演示副本保存在 workbooks。岗位切换供课堂演示。|Templates are in data. Working copies are in workbooks. Roles simulate classroom duties.
期间开放|Period open
已锁期|Period closed
已更新查询结果|Report refreshed
就绪|Ready
查询提示|Query notice
查询未完成|Query not completed
追溯提示|Trace instructions
输入事件号，或双击含事件号的记录。单据索引显示当前账套全部记录。|Enter an event ID or double-click a document with an event ID. This index covers the entire workbook.
采购员|Purchasing clerk
经理|Manager
仓管员|Storekeeper
应付会计|AP accountant
出纳|Cashier
销售员|Sales clerk
会计|Accountant
会计或经理|Accountant or manager
赊销：仓管员；现结：出纳|Credit: storekeeper; cash: cashier
采购与应付|Purchasing & payables
销售与退货|Sales & returns
补货与分析|Replenishment & analytics
银行与月结|Banking & period close
登记采购订单|Enter purchase order
审批采购订单|Approve purchase order
取消采购订单|Cancel purchase order
取消原因|Cancellation reason
已取消|Cancelled
分批验收入库|Receive goods
登记供应商发票|Enter supplier invoice
匹配并确认发票|Match and post invoice
支付供应商货款|Pay supplier
分配采购价格差异|Allocate purchase variance
登记销售单|Enter sales order
审批社团赊销|Approve credit sale
交货并过账|Deliver and post sale
收款及核销|Receive and allocate cash
验收可售退货|Accept saleable return
确认退货过账|Post sales return
支付客户退款|Refund customer
修改补货建议|Edit replenishment draft
认领补货草稿|Claim replenishment draft
计算并发布补货参数|Publish replenishment policy
导入历史周样本|Import weekly history
导入银行对账单|Import bank statement
复核银行调节|Review bank reconciliation
人工配对银行流水|Match bank line manually
编制减值测算|Prepare ECL calculation
批准并计提准备|Approve and post ECL
扫描审计异常|Scan for exceptions
处理审计预警|Resolve audit case
复核并锁定期间|Review and close period
提交供方发票冲销|Request invoice reversal
审批供方发票冲销|Approve invoice reversal
供应商|Supplier
客户|Customer
采购订单|Purchase orders
采购订单行|Purchase order lines
供应商发票|Supplier invoices
销售单|Sales document
退货验收单|Return document
银行流水参考号|Bank reference
商品|Product
数量|Quantity
单价（港元）|Unit price (HKD)
销售明细行|Sales line
金额（港元）|Amount (HKD)
供应商发票号码|Supplier invoice reference
核销发票|Invoice to settle
分配依据|Allocation rationale
库存份额|Inventory share
成本份额|Cost of sales share
到期日|Due date
结算方式|Payment terms
成交单价|Selling price
现结流水号（赊销留空）|Cash reference (blank for credit)
被核销销售单|Sale to settle
预计单价|Expected unit price
承诺到货日|Promised receipt date
历史周数据 CSV|Weekly history CSV
对账单期初|Opening statement balance
对账单期末|Closing statement balance
银行流水 CSV|Bank statement CSV
减值测算批次|ECL run
预警记录|Audit case
复核依据与结论|Review evidence and outcome
原发票确认事件|Original invoice event
纠错原因|Reason for correction
冲销申请|Reversal request
待查银行行号（见银行调节表）|Unmatched bank line ID
未达收付事件号（见银行调节表）|Outstanding cash event ID
核对证据或回单编号|Evidence or receipt number
单据明细|Document lines
加入明细|Add line
移除选中行|Remove selected line
提交办理|Submit
新建同类业务|New transaction
浏览|Browse
所有文件|All files
散客现结|Pay in full
社团赊销|Club credit
待提交。请核对顶部的业务日期与模拟岗位。|Ready to submit. Check the date and demo role at the top.
确认锁期|Close period
锁定此账套的本期后，不能再录入本期业务。继续？|Closing this period prevents further entries in it. Continue?
账套|Workbook
备份|Backup
请选择一个新的备份文件名。|Choose a new backup filename.
Access 账套|Access workbook
按账龄查看欠款  ·  点击区间筛选，点击「查询」恢复全部|Receivables by age. Click a bucket to filter, or Run report to show all sales.
销售退货|Sales returns
事件索引|Event index
成本流水|Inventory movements
信用快照|Credit snapshots
审批日志|Approval history
订单|Order
登记日|Entry date
状态|Status
触发流水|Trigger movement
触发时库存位置|Trigger stock position
补至数量|Target level
行号|Line ID
约定单价|Order price
承诺日|Promised date
发票|Invoice
外部号|Supplier reference
到票日|Invoice received
处理说明|Decision detail
事件|Event
退货单|Return ID
原销售|Original sale
验收日|Accepted on
业务日|Business date
员工|Employee
被冲事件|Reversed event
请求号|Request key
流水|Movement
数量变化|Quantity change
金额变化|Value change
类型|Type
生效日|Effective date
等级|Risk grade
损失率|Loss rate
有效额度|Effective limit
编号|ID
实际操作时刻|Logged at
操作|Action
结果|Outcome
说明|Details
记录|Record
科目 / 商品|Account / product
借方 / 数量变动|Debit / quantity
贷方 / 金额变动|Credit / value
草稿|Draft
待批|Submitted
已批|Approved
挂起|On hold
已过账|Posted
待验|Pending
已验收|Accepted
已交货|Delivered
开放|Open
已关闭|Closed
待复核|Prepared
供方|Supplier
单价|Unit price
订量|Order qty
销售|Sale
目标|Target
办理成功|Saved
生成时刻|Generated at
口径|Basis
报表按业务日截止；预测与计提采用教学模拟参数|Reports are cut off by business date; forecasts and allowances use teaching parameters
未完成|Not completed
输入有误|Invalid input
""")
# 根据所选语言查找显示文本，未知词条保留原文。
# 参数：s、lang；self表示当前服务或控件实例（若有）。
def tr(s,lang):
    if lang!='en' or not isinstance(s,str):return s
    if s in LABELS:return LABELS[s]
    if not re.search('[\u3400-\u9fff]',s):return s
    from i18n_reports import english_value
    from i18n_messages import english_message
    v=english_value(s)
    if v!=s:return v
    message=english_message(s)
    if message!=s:return message
    for prefix,en in [('办理岗位  ·  ','Required role  ·  '),('当前账套   ','Current workbook   '),('已打开 ','Opened '),('备份已保存 ','Backup saved: '),('已导出 ','Exported '),('总账凭证 #','Journal #'),('库存流水 #','Stock movement #'),('商品 ','Product '),('输入有误  ·  ','Invalid input  ·  '),('未完成  ·  ','Not completed  ·  ')]:
        if s.startswith(prefix):return en+tr(s[len(prefix):],lang)
    if '    /    截至 ' in s:
        name, rest=s.split('    /    截至 ',1);return tr(name,lang)+'    /    As of '+rest.replace(' 行',' rows')
    if '   /   ' in s:
        return '   /   '.join(tr(x,lang) for x in s.replace(' 张销售单',' sales').split('   /   '))
    if '  ·  ' in s:return '  ·  '.join(tr(x,lang) for x in s.split('  ·  '))
    for patt,en in [(r'记录 #(\d+)','Record #{}'),(r'发票 #(\d+)','Invoice #{}'),(r'自动补货草稿 #(\d+)，建议 (\d+) 本','Replenishment draft #{}: {} units'),(r'事件 #(\d+)','Event #{}'),(r'原事件 (.+)','Original event {}')]:
        match=re.fullmatch(patt,s)
        if match:return en.format(*match.groups())
    return s

class LocalText(tk.StringVar):
    """Retain the original message so switching back does not lose its meaning."""
    # 初始化当前对象的状态、连接或控件；具体资源按下方构造步骤建立。
    # 参数：app、value；self表示当前服务或控件实例（若有）。
    def __init__(self,app,value=''):
        self.app=app;self.source=value
        super().__init__(master=app.root,value=app.tr(value))
    # 保存原始文字并设置当前语言下的显示值。
    # 参数：text；self表示当前服务或控件实例（若有）。
    def set(self,text):
        self.source=text;super().set(self.app.tr(text))
    # 使用保留的原始文字重新翻译，避免反复翻译已翻译结果。
    def redraw(self):self.set(self.source)

# 遍历控件标签并按当前语言刷新显示。
# 参数：widget、app；self表示当前服务或控件实例（若有）。
def static_labels(widget,app):
    if isinstance(widget,(ttk.Label,ttk.LabelFrame,ttk.Button,tk.Label)):
        if 'textvariable' not in widget.keys() or not str(widget.cget('textvariable')):
            if not hasattr(widget,'_zh_label'):widget._zh_label=str(widget.cget('text'))
            widget.configure(text=app.tr(widget._zh_label))
    for child in widget.winfo_children():static_labels(child,app)

