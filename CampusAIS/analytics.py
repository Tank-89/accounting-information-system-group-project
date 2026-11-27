# 中文阅读说明：需求分析层：预测只提供采购建议，不替代人工审批；历史样本、校历及批准参数分开保存。
# 本次仅补充注释：金额与业务规则以现有代码为准，SQL字符串及可执行语句保持原样。
"""Calendar-aware weekly forecasting, with a rolling out-of-sample baseline comparison."""
from datetime import timedelta
from math import ceil, isfinite, sqrt
from statistics import mean, pstdev, stdev

from core import action, day, RuleError

# 表结构定义：自动编号标识记录，外键字段引用其他表；这是建库规格，不是当前余额。
TABLES = [
    ("ForecastPolicy","PolicyID COUNTER PRIMARY KEY, ProductID LONG NOT NULL, EffectiveAt DATETIME NOT NULL, ModelName TEXT(60) NOT NULL, HistoryWeeks LONG NOT NULL, ForecastUnits DOUBLE NOT NULL, DemandSD DOUBLE NOT NULL, LeadMean DOUBLE NOT NULL, LeadSD DOUBLE NOT NULL, SafetyStock LONG NOT NULL, ReorderPoint LONG NOT NULL, TargetQty LONG NOT NULL, BaselineMAE DOUBLE, ModelMAE DOUBLE, ApprovedBy LONG NOT NULL"),
    ("DemandWeek","HistoryID COUNTER PRIMARY KEY, ProductID LONG NOT NULL, WeekStart DATETIME NOT NULL, UnitsSold LONG, LeadWeeks DOUBLE, TermStart BIT NOT NULL, ExamWeek BIT NOT NULL, ClubFair BIT NOT NULL, IsOpenWeek BIT NOT NULL, IsStockout BIT NOT NULL"),
]
# 唯一索引：由Access阻止指定键重复，补充Python的跨表业务检查。
INDEXES=["CREATE UNIQUE INDEX ux_historyweek ON DemandWeek(ProductID,WeekStart)"]
# 外键清单：依次为子表、子字段、父表和父键，建库时据此建立参照完整性。
FKS=[("ForecastPolicy","ProductID","Product","ProductID"),("ForecastPolicy","ApprovedBy","Employee","EmployeeID"),("DemandWeek","ProductID","Product","ProductID")]


# 把导入的0/1、true/false或中文是/否转换为布尔值，拒绝其他标记。
# 参数：value；self表示当前服务或控件实例（若有）。
def _flag(value):
    if str(value).strip().lower() in ("1","true","是"): return True
    if str(value).strip().lower() in ("0","false","否"): return False
    raise RuleError("校历及缺货开关仅允许0或1。")


# 对训练特征标准化，以固定L2惩罚解岭回归；截距不受惩罚，预测截为非负。
# 参数：samples、features；self表示当前服务或控件实例（若有）。
def _ridge_predict(samples, features):
    """Small standardized ridge with a fixed L2 penalty and an unpenalized intercept."""
    xs=[r[0] for r in samples]; ys=[r[1] for r in samples]; size=len(features)
    centers=[mean(v[j] for v in xs) for j in range(size)]
    scales=[pstdev(v[j] for v in xs) or 1.0 for j in range(size)]
    yc=mean(ys)
    data=[[(v[j]-centers[j])/scales[j] for j in range(size)] for v in xs]
    a=[[sum(x[j]*x[k] for x in data)+(4.0 if j==k else 0.0) for k in range(size)]
       +[sum(x[j]*(y-yc) for x,y in zip(data,ys))] for j in range(size)]
    for j in range(size):
        pivot=max(range(j,size),key=lambda k:abs(a[k][j]))
        a[j],a[pivot]=a[pivot],a[j]
        divisor=a[j][j]
        a[j]=[v/divisor for v in a[j]]
        for k in range(size):
            if j!=k:
                factor=a[k][j]
                a[k]=[v-factor*u for v,u in zip(a[k],a[j])]
    return max(0.0,yc+sum(a[j][-1]*(features[j]-centers[j])/scales[j] for j in range(size)))


# 将任意日期回退到所在周的星期一，以统一周销量的分组边界。
# 参数：value；self表示当前服务或控件实例（若有）。
def _monday(value):
    return day(value)-timedelta(days=day(value).weekday())


# 取前周和前四周均值及当周校历标记；缺少必要历史时不强行补零。
# 参数：week、valid、calendar；self表示当前服务或控件实例（若有）。
def _week_features(week,valid,calendar):
    previous=[valid.get(week-timedelta(weeks=n)) for n in range(1,5)]
    if any(x is None for x in previous): return None
    flags=calendar.get(week,{})
    return [previous[0],mean(previous),*[int(bool(flags.get(k))) for k in ("TermStart","ExamWeek","ClubFair")]]


class Analytics:
    # 校验周一起点、非负销量与已结束周；未来校历不能填未来真实销量。
    # 参数：actor、date、product_id、rows、request_key；self表示当前服务或控件实例（若有）。
    # @action负责共同授权与事务边界；函数内异常会向外传播，撤销本次尚未提交的业务写入。
    @action("会计","经理")
    def import_forecast_history(self,actor,date,product_id,rows,request_key=None):
        product_id=int(product_id)
        if not self.one("SELECT ProductID FROM Product WHERE ProductID=?",product_id):
            raise RuleError("商品不存在。")
        count=0
        for ws,units,lead,term,exam,club,opened,missing in rows:
            week=day(ws)
            if week.weekday()!=0: raise RuleError("周起始日必须为周一。")
            try:
                units=None if units is None or str(units).strip()=="" else int(str(units).strip())
            except ValueError as exc:
                raise RuleError("实际销量须为非负整数，只能导入已结束周；未来校历的销量栏留空。") from exc
            try:
                lead=None if lead is None or str(lead).strip()=="" else float(lead)
            except ValueError as exc:
                raise RuleError("已知提前期必须为正数且须来自已结束周。") from exc
            if units is not None and (units<0 or week+timedelta(days=6)>day(date)):
                raise RuleError("实际销量须为非负整数，只能导入已结束周；未来校历的销量栏留空。")
            if lead is not None and (not isfinite(lead) or lead<=0 or week+timedelta(days=6)>day(date)):
                raise RuleError("已知提前期必须为正数且须来自已结束周。")
            fields=dict(UnitsSold=units,LeadWeeks=lead,TermStart=_flag(term),ExamWeek=_flag(exam),ClubFair=_flag(club),IsOpenWeek=_flag(opened),IsStockout=_flag(missing))
            prior=self.one("SELECT * FROM DemandWeek WHERE ProductID=? AND WeekStart=?",product_id,week)
            if prior:
                if any(prior[k]!=v for k,v in fields.items()): raise RuleError(f"{week:%Y-%m-%d} 已有其他历史输入；为保护训练版本，本次未写入。")
            else:
                self.insert("DemandWeek",ProductID=product_id,WeekStart=week,**fields); count+=1
        return count

    # 整理已结束营业周、实际销售和足额交付提前期，排除缺货或未知需求样本。
    # 参数：product、date；self表示当前服务或控件实例（若有）。
    def _training(self,product,date):
        stop=day(date)+timedelta(days=1)
        weeks=self.all("SELECT * FROM DemandWeek WHERE ProductID=? ORDER BY WeekStart",product)
        calendar={_monday(r["WeekStart"]):r for r in weeks}
        week=_monday(stop)
        valid={w:float(r["UnitsSold"]) for w,r in calendar.items() if w<week and r["UnitsSold"] is not None and r["IsOpenWeek"] and not r["IsStockout"]}
        observed={}
        for r in self.all("SELECT BizDate,QtyDelta FROM qStockFacts WHERE ProductID=? AND MoveKind='SaleIssue' AND BizDate<?",product,week):
            start=_monday(r["BizDate"])
            observed[start]=observed.get(start,0)-r["QtyDelta"]
        for start,qty in observed.items():
            conf=calendar.get(start,{})
            if conf.get("IsOpenWeek",True) and not conf.get("IsStockout",False): valid[start]=float(qty)
        # Absence from both cash register and calendar is missing history, never assumed zero.
        leads=[float(r["LeadWeeks"]) for w,r in calendar.items() if w<week and r["LeadWeeks"] is not None]
        rows=self.all("""SELECT L.POLineID,L.OrderQty,P.ApprovedAt,G.ReceiptDate,R.ReceivedQty
            FROM (((POLine AS L INNER JOIN [PO] AS P ON L.POID=P.POID)
            INNER JOIN GoodsReceiptLine AS R ON L.POLineID=R.POLineID)
            INNER JOIN GoodsReceipt AS G ON R.GoodsReceiptID=G.GoodsReceiptID)
            WHERE L.ProductID=? AND G.ReceiptDate<? AND P.ApprovedAt Is Not Null ORDER BY L.POLineID,G.ReceiptDate,G.GoodsReceiptID""",product,stop)
        totals={}
        for r in rows:
            key=r["POLineID"]; prior=totals.get(key,0); totals[key]=prior+r["ReceivedQty"]
            if prior<r["OrderQty"]<=totals[key]:
                leads.append(max(0,(day(r["ReceiptDate"])-day(r["ApprovedAt"])).days)/7)
        all_lines=self.all("""SELECT L.POLineID,L.OrderQty FROM POLine AS L INNER JOIN [PO] AS P ON L.POID=P.POID
            WHERE L.ProductID=? AND P.ApprovedAt<? AND P.POStatus<>'Cancelled'""",product,stop)
        unfilled=sum(totals.get(r["POLineID"],0)<r["OrderQty"] for r in all_lines)
        return valid,calendar,week,leads,unfilled

    # 按时间滚动验证与基线比较；条件不足时回退，再计算安全库存与订货点。
    # 参数：date、product_id；self表示当前服务或控件实例（若有）。
    def forecast_preview(self,date,product_id):
        product=int(product_id)
        item=self.one("SELECT * FROM Product WHERE ProductID=?",product)
        if not item: raise RuleError("商品不存在。")
        valid,calendar,week,leads,unfilled=self._training(product,date)
        samples=[]
        for w,y in sorted(valid.items()):
            x=_week_features(w,valid,calendar)
            if x is not None: samples.append((x,y))
        pred=_week_features(week,valid,calendar)
        old=self.one("SELECT TOP 1 * FROM ForecastPolicy WHERE ProductID=? AND EffectiveAt<=? ORDER BY EffectiveAt DESC,PolicyID DESC",product,day(date))
        if pred is None:
            ss=int(old["SafetyStock"] if old else item["SafetyStock"]); rp=int(old["ReorderPoint"] if old else item["ReorderPoint"])
            target=int(old["TargetQty"] if old else item["TargetQty"])
            return dict(ModelName="已批参数（样本不足）",HistoryWeeks=len(valid),ForecastUnits=float(old["ForecastUnits"] if old else (rp-ss)/2),
                        DemandSD=float(old["DemandSD"] if old else max(0,ss/3)),LeadMean=float(old["LeadMean"] if old else 2),
                        LeadSD=float(old["LeadSD"] if old else .2),SafetyStock=ss,ReorderPoint=rp,TargetQty=target,
                        BaselineMAE=None,ModelMAE=None)
        model="近4周移动平均"; forecast=pred[1]
        base_errors=[x[1]-y for x,y in samples[-26:]]
        model_errors=[]
        eligible=len(valid)>=104 and len(samples)>=80 and all(sum(x[0][n]!=0 for x in samples)>=2 for n in (2,3,4))
        if eligible:
            holdout=min(26,len(samples)//4)
            base_errors=[]; model_errors=[]
            for k in range(len(samples)-holdout,len(samples)):
                x,y=samples[k];base_errors.append(x[1]-y);model_errors.append(_ridge_predict(samples[:k],x)-y)
            split=holdout//2
            if all(mean(abs(x) for x in model_errors[a:b])<mean(abs(x) for x in base_errors[a:b])
                   for a,b in [(0,split),(split,holdout)]):
                model="校历岭回归（滚动验证）";forecast=_ridge_predict(samples,pred)
        errors=model_errors if model.startswith("校历") else base_errors
        sd=stdev(errors) if len(errors)>=2 else stdev(valid.values()) if len(valid)>1 else 0.0
        if len(leads)>=3:
            mu_l=mean(leads);sd_l=stdev(leads)
        else:
            mu_l=float(old["LeadMean"] if old else 2);sd_l=float(old["LeadSD"] if old else .2)
        ss=ceil(1.65*sqrt(max(0,mu_l*sd**2+forecast**2*sd_l**2)));rp=ceil(forecast*mu_l+ss)
        return dict(ModelName=model,HistoryWeeks=len(valid),ForecastUnits=forecast,DemandSD=sd,LeadMean=mu_l,LeadSD=sd_l,
                    SafetyStock=ss,ReorderPoint=rp,TargetQty=ceil(rp+forecast),
                    BaselineMAE=mean(abs(x) for x in base_errors) if base_errors else None,
                    ModelMAE=mean(abs(x) for x in model_errors) if model_errors else None)

    # 经理发布带生效日的参数版本，保留旧版本以解释历史补货决策。
    # 参数：actor、date、product_id、request_key；self表示当前服务或控件实例（若有）。
    # @action负责共同授权与事务边界；函数内异常会向外传播，撤销本次尚未提交的业务写入。
    @action("经理")
    def forecast_publish(self,actor,date,product_id,request_key=None):
        product=int(product_id)
        if self.scalar("SELECT Count(*) FROM ForecastPolicy WHERE ProductID=? AND EffectiveAt>?",product,day(date)):
            raise RuleError("已有较晚生效的版本，不可倒序发布。")
        values=self.forecast_preview(date,product)
        policy=self.insert("ForecastPolicy",ProductID=product,EffectiveAt=day(date),ApprovedBy=actor,**values)
        self.update("Product","ProductID",product,**{k:values[k] for k in ["SafetyStock","ReorderPoint","TargetQty"]})
        return policy

    # 显示截止日已生效的策略及验证指标，不把未来发布参数套回过去。
    # 参数：asof；self表示当前服务或控件实例（若有）。
    def forecast_report(self,asof):
        result=[]
        for product in self.all("SELECT * FROM Product ORDER BY ProductID"):
            pid=product["ProductID"]
            history=self.one("SELECT TOP 1 * FROM ForecastPolicy WHERE ProductID=? AND EffectiveAt<=? ORDER BY EffectiveAt DESC,PolicyID DESC",pid,day(asof))
            if history:
                model=history["ModelName"]; ss,rp,target=[history[k] for k in ("SafetyStock","ReorderPoint","TargetQty")]
                count=history["HistoryWeeks"]; demand=round(history["ForecastUnits"],2); version=history["PolicyID"]
                base,ml=[round(history[k],2) if history[k] is not None else "—" for k in ("BaselineMAE","ModelMAE")]
            else:
                model="期初人工参数";version="—";ss=product["SafetyStock"];rp=product["ReorderPoint"];target=product["TargetQty"]
                count=0;demand=base=ml="—"
            result.append((pid,product["ProductName"],version,model,count,demand,base,ml,ss,rp,target))
        return ["商品ID","商品","版本","模型","有效周","预测本/周","基线MAE","岭回归MAE","安全库存","再订货点","目标"],result
