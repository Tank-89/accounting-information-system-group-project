"""Classroom script. Integer steps open and submit a normal transaction form."""
import json
from pathlib import Path

INPUTS = json.loads(Path(__file__).with_name("scene_inputs.json").read_text(encoding="utf-8-sig"))
# A fully received order is shared by the two invoices in the tolerance exercise.
INPUTS["80"] = dict(INPUTS["35"], values=["1", "PPV-OVER", "1", "20", "11.23"])
INPUTS["81"] = dict(INPUTS["36"], values=["1"])
INPUTS["82"] = dict(INPUTS["36"], values=["2"])

# Title, presenter cue, transaction / view steps. Each cue is available in both languages.
SCENES = [
(("期初家底", "Opening balances"), ("先看银行和货架。10 本笔记本值 80 元，加上银行 500 元，正好等于期初投入的 580 元。", "Ten notebooks worth 80 plus 500 in the bank equal the opening capital of 580."), ["opening"]),
(("采购与审批", "Order and approve"), ("采购员订 20 本，每本 11 元。请留意下一步的岗位变成经理，批准订单后才可收货。", "The buyer orders 20 notebooks at 11 each. Watch the role switch to manager for approval."), [1, 2, "L采购订单"]),
(("分批收货", "Partial receipt"), ("只到 12 本。仓库按实物入账，132 元先记为暂估，等待发票匹配。", "Only 12 books arrive. Inventory and the goods-received liability increase by 132."), [3, "R应付与暂估"]),
(("发票为何挂起", "Why the invoice is held"), ("供应商开票 20 本，目前只收到 12 本。留意发票状态和挂起原因。", "The invoice covers 20 books but only 12 have arrived. Read the hold reason."), [4, 5, "L供应商发票"]),
(("补收与重验", "Receive and rematch"), ("补收 8 本后，对同一张发票重做三单匹配。应付账款现在为 220 元。", "Receive the remaining eight and match the same invoice again. Payables now total 220."), [6, 7, "R三单匹配"]),
(("摄影社赊购", "Credit sale approval"), ("摄影社要买 8 本，每本 18 元，稍后付款。销售员登记，经理复核授信。", "The photography club orders eight books at 18 on credit. The manager reviews credit before dispatch."), [8, 9, "L销售单"]),
(("交货与自动补货", "Dispatch and reorder"), ("交货确认收入 144 元、成本 80 元。库存降至 22 本，低于 26 本的订货点，系统建议补至 36 本。", "Dispatch records 144 in revenue and 80 in cost. Stock drops to 22, below 26, so a draft proposes 14 more books."), [10, "draft"]),
(("收款核销", "Collect from customer"), ("摄影社先付 100 元。在应收账龄表中找到余下的 44 元。", "The club pays 100. Find the remaining 44 in the receivables report."), [11, "R应收账龄"]),
(("退回一本", "Return one notebook"), ("先验收，再由会计过账。应收减少 18 元，库存按原销售成本恢复 10 元。", "Warehouse accepts one book. Accounting reverses 18 in receivables and restores 10 of original cost."), [12, 13, "return"]),
(("付款与银行调节", "Payment and bank reconciliation"), ("支付供应商 140 元。看调节表如何把银行对账单与账面余额核对到 460 元。", "Pay the supplier 140. Follow the reconciliation to the book balance of 460."), [14, 15, 16, "R银行调节"]),
(("坏账准备与授信", "Loss allowance and credit"), ("26 元欠款按本例的 5% 计提 1.30 元。先编制，再批准，可收回净额为 24.70 元。", "A 5% allowance on 26 gives 1.30. After review and posting, net receivables are 24.70."), [18, 19, "R坏账准备", "R动态授信"]),
(("九月月结", "September close"), ("先看五项勾稽，再锁期。核对试算借贷各 805.30 元、利润 54.70 元、资产 714.70 元。", "Check five reconciliations before locking September. Trial balance is 805.30 per side, profit 54.70 and assets 714.70."), [20, "R五项勾稽", 22, "R试算平衡", "close"]),
(("机器学习 · 周样本", "ML · Weekly observations"), ("切到十月副本，导入教学用模拟历史。按周观察销量、缺货和校历标记，避免把缺货周误当成低需求。", "Import synthetic weekly history in an October copy. Inspect demand, stockouts and calendar flags before training."), [29, "samples"]),
(("机器学习 · 模型对决", "ML · Compare forecasts"), ("先用过去四周的平均值预测，再看加入校历特征的岭回归。MAE 是每周平均猜错几本，数值越小越好。", "Compare a four-week average with calendar-aware ridge regression. MAE measures the average error in books per week; lower is better."), ["model"]),
(("机器学习 · 发布策略", "ML · Publish the policy"), ("经理发布十月策略。对照两个截止日，说明九月产生的采购草稿为什么仍然有据可查。", "The manager publishes the October policy. Compare two as-of dates to explain why the September reorder remains traceable."), [30, "policy"]),
(("价差边界实验", "Invoice tolerance test"), ("同一批已收齐的货，约定单价 11 元。先看 11.23 元被挂起，再看 11.22 元通过，价差为 4.40 元。", "For a fully received order priced at 11, test 11.23 first and then 11.22. The accepted invoice has a 4.40 variance."), [32, 33, 34, 80, 81, 35, 82, "variance"]),
(("拆单审计", "Split-order audit"), ("同一采购员向同一供应商订货 280 元和 250 元。七天内合计 530 元，扫描后打开预警看依据。", "One buyer places orders for 280 and 250 with one supplier. The seven-day total of 530 triggers a review."), [70, 71, 72, "R审计预警"]),
(("重复点击实验", "Repeat the dispatch"), ("把同一份交货请求提交两次。比较事件、凭证、库存流水和采购草稿数量，并核对两次返回的销售单号。", "Submit the identical dispatch twice. Compare event, journal, movement and draft counts and the two returned sale IDs."), [10, "first", 10, "retry"])
]

