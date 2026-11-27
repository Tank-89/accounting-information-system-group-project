# 中文阅读说明：表单配置：字段、明细和岗位在此描述，配置本身不办理业务，也不直接写数据库。
# 本次仅补充注释：金额与业务规则以现有代码为准，SQL字符串及可执行语句保持原样。
"""Chinese screen labels, data-bound inputs and public business commands."""
# Field = (service argument, label, input type, initial value).
# 建立字段规格，包含内部键、显示标签、类型和默认值。
# 参数：key、label、kind、default；self表示当前服务或控件实例（若有）。
def field(key,label,kind="text",default=""): return (key,label,kind,default)
# 给字段类型增加引用标记，使表单加载对应对象选项。
# 参数：key、label、kind；self表示当前服务或控件实例（若有）。
def ref(key,label,kind): return field(key,label,"@"+kind)
# 组合业务标题、分组、岗位及字段布局，为通用表单提供配置。
# 参数：label、group、roles、fields、lines；self表示当前服务或控件实例（若有）。
def spec(label,group,roles,fields,lines=None): return (label,group,roles,fields,lines)
P=ref("supplier","供应商","supplier")
C=ref("customer","客户","customer")
PO=ref("po_id","采购订单","po")
B=ref("bill_id","供应商发票","bill")
S=ref("sale_id","销售单","sale")
R=ref("return_id","退货验收单","return")
BANK=field("ref","银行流水参考号")
SKU=ref("id","商品","product")
Q=field("qty","数量","int","1")
PRICE=field("price","单价（港元）","amount","11.00")
P_LINE=ref("id","采购订单行","poline")
S_LINE=ref("id","销售明细行","saleline")
AMT=field("amount","金额（港元）","amount")
# 把明细名称与列规格组合为表单配置。
# 参数：key；self表示当前服务或控件实例（若有）。
def rows(key,*cols):return key,cols
ACTIONS={
'create_po':spec('登记采购订单','采购与应付','采购员',[P],rows('items',SKU,Q,PRICE)),
'approve_po':spec('审批采购订单','采购与应付','经理',[PO]),
'cancel_po':spec('取消采购订单','采购与应付','经理',[PO,field('note','取消原因')]),
'receive':spec('分批验收入库','采购与应付','仓管员',[PO],rows('items',P_LINE,Q)),
'register_bill':spec('登记供应商发票','采购与应付','应付会计',[P,field('ref','供应商发票号码')],rows('items',P_LINE,Q,PRICE)),
'match_bill':spec('匹配并确认发票','采购与应付','应付会计',[B]),
'pay':spec('支付供应商货款','采购与应付','出纳',[P,BANK],rows('allocations',ref('id','核销发票','bill'),AMT)),
'allocate_ppv':spec('分配采购价格差异','采购与应付','会计',[B,field('note','分配依据')],rows('allocations',SKU,field('inv','库存份额','amount','0'),field('cogs','成本份额','amount','0'))),
'create_sale':spec('登记销售单','销售与退货','销售员',[C,field('due_date','到期日','date','2026-09-20'),field('cash','结算方式','bool')],rows('items',SKU,Q,field('price','成交单价','amount','18.00'))),
'approve_sale':spec('审批社团赊销','销售与退货','经理',[S]),
'deliver':spec('交货并过账','销售与退货','赊销：仓管员；现结：出纳',[S,field('cash_ref','现结流水号（赊销留空）','optional')]),
'collect':spec('收款及核销','销售与退货','出纳',[C,BANK],rows('allocations',ref('id','被核销销售单','sale'),AMT)),
'return_sale':spec('验收可售退货','销售与退货','仓管员',[S],rows('items',S_LINE,Q)),
'post_return':spec('确认退货过账','销售与退货','会计',[R]),
'refund':spec('支付客户退款','销售与退货','出纳',[R,AMT,BANK]),
'revise_draft':spec('修改补货建议','补货与分析','采购员',[PO,Q,field('unit_price','预计单价','amount','11'),field('promised_date','承诺到货日','date','2026-09-15')]),
'claim_po':spec('认领补货草稿','补货与分析','采购员',[PO]),
'forecast_publish':spec('计算并发布补货参数','补货与分析','经理',[ref('product_id','商品','product')]),
'import_forecast_history':spec('导入历史周样本','补货与分析','会计或经理',[ref('product_id','商品','product'),field('rows','历史周数据 CSV','file','需求历史.csv')]),
'import_bank':spec('导入银行对账单','银行与月结','会计',[field('opening','对账单期初','amount','500'),field('closing','对账单期末','amount','600'),field('rows','银行流水 CSV','file','九月银行流水.csv')]),
'review_bank':spec('复核银行调节','银行与月结','会计',[]),
'manual_bank_match':spec('人工配对银行流水','银行与月结','会计',[field('bank_line_id','待查银行行号（见银行调节表）','int'),field('event_id','未达收付事件号（见银行调节表）','int'),field('note','核对证据或回单编号')]),
'prepare_ecl':spec('编制减值测算','银行与月结','会计',[]),
'post_ecl':spec('批准并计提准备','银行与月结','经理',[ref('run_id','减值测算批次','ecl')]),
'scan_audit':spec('扫描审计异常','银行与月结','会计或经理',[]),
'resolve_audit':spec('处理审计预警','银行与月结','会计或经理',[ref('case_id','预警记录','case'),field('note','复核依据与结论')]),
'close_period':spec('复核并锁定期间','银行与月结','经理',[]),
}
CATALOG={
'supplier':('Supplier','SupplierID',['SupplierName']),
'customer':('Customer','CustomerID',['CustomerName']),
'product':('Product','ProductID',['SKU','ProductName']),
'po':('PO','POID',['POStatus','SupplierID']),
'poline':('POLine','POLineID',['POID','ProductID','OrderQty','OrderPrice']),
'bill':('Bill','BillID',['VendorRef','BillStatus']),
'sale':('Sale','SaleID',['CustomerID','SaleStatus']),
'saleline':('SaleLine','SaleLineID',['SaleID','ProductID','Qty','UnitPrice']),
'return':('SaleReturn','ReturnID',['SaleID','ReturnStatus']),
'ecl':('ECLRun','RunID',['RunStatus','TargetAmount']),
'case':('AuditCase','CaseID',['CaseStatus','RuleCode']),
}
CN={'POID':'订单','ProductID':'商品','SaleID':'销售','OrderQty':'订量','Qty':'数量','OrderPrice':'单价','UnitPrice':'单价','SupplierID':'供方','CustomerID':'客户','TargetAmount':'目标'}
STATUS={'Draft':'草稿','Submitted':'待批','Approved':'已批','Held':'挂起','Posted':'已过账','Pending':'待验','Accepted':'已验收','Delivered':'已交货','Open':'开放','Closed':'已关闭','Prepared':'待复核','Cancelled':'已取消'}

