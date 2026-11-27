# 中文阅读说明：管理报表：复用同一历史总账与信用事实，汇总利润、资产负债及可用额度。
# 本次仅补充注释：金额与业务规则以现有代码为准，SQL字符串及可执行语句保持原样。
"""Management statements computed from the same closed or historical ledger."""
from decimal import Decimal
from core import money

NAMES=('资产负债与利润','动态授信')

# 从历史总账与信用服务派生管理结果，避免另维护一套手工余额。
# 参数：db、name、date；self表示当前服务或控件实例（若有）。
def management_report(db,name,date):
    if name=='动态授信':
        rows=[]
        for customer in db.all('SELECT CustomerID,CustomerName,CreditLimit FROM Customer ORDER BY CustomerID'):
            c=db.credit_status(customer['CustomerID'],date)
            rows.append((customer['CustomerName'],c['rating'],customer['CreditLimit'],c['gross_ar'],c['over30'],
                         f"{c['rate']:.2%}",c['effective'],c['available'],'冻结' if c['frozen'] else '可申请'))
        return ['客户','风险','基础额度','欠款原额','超30天余额','损失率','有效额度','可用额度','赊销'],rows
    net=db._gl(date)
    # 取单个总账科目净额并统一金额精度，缺少科目时按零处理。
    # 参数：key；self表示当前服务或控件实例（若有）。
    def bal(key):return money(net.get(key,Decimal(0)))
    bank,ar,allow,inv=bal('BANK'),bal('AR'),-bal('ALLOW'),bal('INV')
    revenue,returns,cogs,ppv,loss=-bal('SALES'),bal('RET'),bal('COGS'),bal('PPV'),bal('ECL')
    profit=revenue-returns-cogs-ppv-loss
    liabilities=-sum(bal(k) for k in ('AP','GRNI','REFUND'))
    assets=bank+ar-allow+inv; equity=-bal('EQUITY')+profit
    return ['类别','项目','金额（港元）'],[
        ('经营','净销售收入',revenue-returns),('经营','净销售成本',cogs),('经营','毛利',revenue-returns-cogs),
        ('经营','信用减值损失',loss),('经营','尚未分配的采购价差',ppv),('经营','累计利润',profit),
        ('资产','银行存款',bank),('资产','应收原额',ar),('资产','减：坏账准备',allow),('资产','应收净额',ar-allow),
        ('资产','库存商品',inv),('资产','资产合计',assets),('负债权益','负债合计',liabilities),
        ('负债权益','权益（含累计利润）',equity),('负债权益','负债与权益合计',liabilities+equity),
        ('核对','资产 − 负债 − 权益',assets-liabilities-equity)]

