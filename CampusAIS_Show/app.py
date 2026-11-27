# 中文阅读说明：主窗口：收集用户选择并展示业务结果；真正的权限和会计控制仍由业务服务验证。
# 本次仅补充注释：金额与业务规则以现有代码为准，SQL字符串及可执行语句保持原样。
"""Campus stationery accounting workstation. Run with Python 3.14 on Windows."""
import json
import shutil
import sys
import uuid
from datetime import datetime
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from core import BASE, RuleError, day
from service import System
from finance import REPORT_NAMES
from management_reports import NAMES, management_report
from widgets import Grid, display
from i18n import tr, LocalText, static_labels
from entry_ui import EntryForm
from forms import STATUS

DATA=BASE/'data'
WORK=BASE/'workbooks'
ROLES=('采购员','经理','仓管员','应付会计','出纳','销售员','会计')
LEDGERS={
 '采购订单':('PO','POID',['POID','PODate','POStatus','TriggerMoveID','PositionAtTrigger','TargetQty'],['订单','登记日','状态','触发流水','触发时库存位置','补至数量']),
 '采购订单行':('POLine','POLineID',['POLineID','POID','ProductID','OrderQty','OrderPrice','PromisedDate'],['行号','订单','商品','数量','约定单价','承诺日']),
 '供应商发票':('Bill','BillID',['BillID','VendorRef','BillDate','BillStatus','ReasonText','EventID'],['发票','外部号','到票日','状态','处理说明','事件']),
 '销售单':('Sale','SaleID',['SaleID','CustomerID','DueDate','SaleStatus','EventID'],['销售单','客户','到期日','状态','事件']),
 '销售退货':('SaleReturn','ReturnID',['ReturnID','SaleID','AcceptedDate','ReturnStatus','EventID'],['退货单','原销售','验收日','状态','事件']),
 '事件索引':('LedgerEvent','EventID',['EventID','EventKind','BizDate','EmployeeID','ReversalOfEventID','RequestKey'],['事件','类型','业务日','员工','被冲事件','请求号']),
 '成本流水':('StockMove','MoveID',['MoveID','EventID','ProductID','QtyDelta','ValueDelta','MoveKind'],['流水','事件','商品','数量变化','金额变化','类型']),
 '信用快照':('CreditSnapshot','SnapshotID',['CustomerID','EffectiveAt','RiskRating','ProvisionRate','EffectiveLimit'],['客户','生效日','等级','损失率','有效额度']),
 '审批日志':('AuditLog','LogID',['LogID','LoggedAt','EmployeeID','ActionName','Outcome','Detail'],['编号','实际操作时刻','员工','操作','结果','说明']),
}
# 从指定模板创建独立练习文件，模板作为来源保留。
# 参数：template；self表示当前服务或控件实例（若有）。
def new_copy(template):
    if template not in ('opening','september'): raise RuleError('无效模板')
    WORK.mkdir(exist_ok=True)
    tag='期初练习' if template=='opening' else '九月演示'
    dst=WORK/(tag+'_'+datetime.now().strftime('%m%d_%H%M%S')+'_'+uuid.uuid4().hex[:4]+'.accdb')
    shutil.copyfile(DATA/(template+'.accdb'),dst)
    return dst

# 读取上次使用的账套位置，便于重新打开原练习。
def last_book():
    try:
        p=WORK/(WORK/'last.txt').read_text(encoding='utf8').strip()
        if p.parent.resolve()==WORK.resolve() and p.is_file() and p.suffix=='.accdb': return p
    except OSError: pass
    return new_copy('september')

class App:
    # 初始化当前对象的状态、连接或控件；具体资源按下方构造步骤建立。
    # 参数：root、path；self表示当前服务或控件实例（若有）。
    def __init__(self,root,path):
        self.root=root; self.db=System(path)
        try:self.lang='en' if (WORK/'language.txt').read_text(encoding='utf8').strip()=='en' else 'zh'
        except OSError:self.lang='zh'
        self.choices=[]
        self.root.translate=self.tr
        root.title('校园文具店 AIS · 会计工作台')
        root.geometry('1100x730');root.minsize(880,610)
        root.protocol('WM_DELETE_WINDOW',self.close)
        self.role=tk.StringVar(value='会计');self.bizdate=tk.StringVar(value='2026-09-30')
        self.status=LocalText(self,'就绪');self.book_label=tk.StringVar()
        st=ttk.Style(root);st.theme_use('clam')
        st.configure('.',font=('Microsoft YaHei UI',10),background='#f6f8f7',foreground='#203638')
        st.configure('TButton',padding=(10,5));st.configure('Accent.TButton',background='#14625f',foreground='white')
        st.map('Accent.TButton',background=[('active','#0d514e')])
        st.configure('Page.TLabel',font=('Microsoft YaHei UI',19,'bold'),foreground='#183a3b')
        st.configure('Kicker.TLabel',foreground='#387574')
        st.configure('Field.TLabel',foreground='#385858')
        st.configure('Result.TLabel',background='#e4f0ea',foreground='#154c46')
        st.configure('Treeview',background='white',fieldbackground='white',rowheight=29)
        st.configure('Treeview.Heading',font=('Microsoft YaHei UI',10,'bold'),background='#dbeae7',padding=(4,5))
        st.configure('Menu.Treeview',rowheight=27);st.configure('TNotebook.Tab',padding=(20,8))
        bar=tk.Frame(root,bg='#184e50',height=60);bar.pack(fill='x')
        tk.Label(bar,text='校园文具店  /  会计工作台',bg='#184e50',fg='white',font=('Microsoft YaHei UI',17,'bold')).pack(side='left',padx=18,pady=12)
        tk.Label(bar,textvariable=self.book_label,bg='#184e50',fg='#d9efea',font=('Microsoft YaHei UI',10)).pack(side='right',padx=14)
        tools=ttk.Frame(root,padding=(16,7));tools.pack(fill='x')
        ttk.Label(tools,text='模拟岗位').pack(side='left')
        self.role_box=self.choice(tools,self.role,ROLES,width=14)
        self.role_box.pack(side='left',padx=(7,14))
        ttk.Label(tools,text='业务 / 截止日期').pack(side='left')
        ent=ttk.Entry(tools,textvariable=self.bizdate,width=13);ent.pack(side='left',padx=7)
        self.date_box=ent
        ent.bind('<Return>',lambda e:self.refresh())
        ttk.Button(tools,text='应用日期',command=self.refresh).pack(side='left')
        langbox=ttk.Combobox(tools,values=('中文','English'),width=8,state='readonly')
        langbox.current(1 if self.lang=='en' else 0)
        langbox.pack(side='right',padx=(4,0))
        langbox.bind('<<ComboboxSelected>>',lambda e:self.set_language('en' if langbox.current()==1 else 'zh'))
        ttk.Label(tools,text='界面语言 / Language').pack(side='right')
        self.langbox=langbox
        self.tab=ttk.Notebook(root);self.tab.pack(fill='both',expand=True,padx=10)
        self.reports=ttk.Frame(self.tab,padding=(12,8));self.tab.add(self.reports,text='报表中心')
        self.entry=EntryForm(self,self.tab);self.tab.add(self.entry,text='业务办理')
        self.trace=ttk.Frame(self.tab,padding=(12,8));self.tab.add(self.trace,text='单据与凭证')
        self.books=ttk.Frame(self.tab,padding=16);self.tab.add(self.books,text='账套管理')
        self.report_name=tk.StringVar(value='五项勾稽')
        row=ttk.Frame(self.reports);row.pack(fill='x',pady=(5,12))
        ttk.Label(row,text='业务报表',style='Page.TLabel').pack(side='left',padx=(0,20))
        rb=self.choice(row,self.report_name,tuple(REPORT_NAMES)+NAMES,24);rb.pack(side='left')
        self.report_box=rb
        rb.bind('<<ComboboxSelected>>',lambda e:self.refresh(),add='+')
        ttk.Button(row,text='查询',command=self.refresh).pack(side='left',padx=6)
        ttk.Button(row,text='导出 CSV',command=self.export).pack(side='right')
        self.rg=Grid(self.reports);self.rg.pack(expand=True,fill='both')
        self.agechart=tk.Canvas(self.reports,height=145,highlightthickness=0,bg='#eff5f2')
        self.report_info=LocalText(self);ttk.Label(self.reports,textvariable=self.report_info,padding=8).pack(anchor='w')
        row=ttk.Frame(self.trace);row.pack(fill='x',pady=(5,8))
        ttk.Label(row,text='单据与凭证',style='Page.TLabel').pack(side='left',padx=(0,16))
        self.ledger=tk.StringVar(value='事件索引')
        lb=self.choice(row,self.ledger,list(LEDGERS),20);lb.pack(side='left')
        self.ledger_box=lb
        lb.bind('<<ComboboxSelected>>',lambda e:self.show_ledger(),add='+')
        ttk.Button(row,text='刷新单据',command=self.show_ledger).pack(side='left',padx=5)
        self.tg=Grid(self.trace,height=6);self.tg.pack(fill='both',expand=True)
        self.tg.tree.bind('<Double-1>',self.drill)
        row=ttk.Frame(self.trace);row.pack(fill='x',pady=6)
        ttk.Label(row,text='追溯事件号').pack(side='left')
        self.eventno=tk.StringVar(value='1');ttk.Entry(row,textvariable=self.eventno,width=8).pack(side='left',padx=5)
        ttk.Button(row,text='查凭证与库存',command=self.trace_event).pack(side='left')
        self.detail=Grid(self.trace,height=5);self.detail.pack(fill='both',expand=True)
        ttk.Label(self.books,text='账套管理',style='Page.TLabel').pack(anchor='w',pady=8)
        self.path_info=LocalText(self);ttk.Label(self.books,textvariable=self.path_info,wraplength=800).pack(anchor='w',pady=(0,14))
        for label,desc,fn in [
            ('新建期初练习','从 9 月 1 日开始录入。银行 500 元，笔记本 10 本。',lambda:self.switch_copy('opening')),
            ('查看九月已结账样例','创建已完成业务的副本，查看九月凭证、试算平衡及五项勾稽。',lambda:self.switch_copy('september')),
            ('打开已有账套','继续先前的练习，或打开从备份还原的副本。',self.open_file),
            ('备份当前账套','关闭数据库连接后复制当前 .accdb，再重新连接当前账套。',self.backup)]:
            line=ttk.Frame(self.books);line.pack(fill='x',pady=7)
            ttk.Button(line,text=label,command=fn,width=22).pack(side='left',padx=(0,12))
            ttk.Label(line,text=desc).pack(side='left')
        ttk.Label(self.books,text='标准模板保存在 data；练习和演示副本保存在 workbooks。岗位切换供课堂演示。',style='Kicker.TLabel').pack(anchor='w',pady=15)
        ttk.Label(root,textvariable=self.status,padding=(15,5)).pack(anchor='w',fill='x')
        self.tab.bind('<<NotebookTabChanged>>',self.tab_changed)
        self.set_language(self.lang,remember=False)
    # 根据所选语言查找显示文本，未知词条保留原文。
    # 参数：value；self表示当前服务或控件实例（若有）。
    def tr(self,value):
        if self.lang=='zh' and isinstance(value,str):return STATUS.get(value,value)
        return tr(value,self.lang)
    # 创建选择控件并连接变量，使界面选择与程序取值对应。
    # 参数：parent、var、values、width；self表示当前服务或控件实例（若有）。
    def choice(self,parent,var,values,width):
        keys=tuple(values)
        combo=ttk.Combobox(parent,state='readonly',values=[self.tr(k) for k in keys],width=width)
        # 用途由下方原有说明和实现定义；该入口负责本模块中的 sync 步骤。
        def sync(*args):
            if var.get() in keys:combo.current(keys.index(var.get()))
        sync();var.trace_add('write',sync)
        combo.bind('<<ComboboxSelected>>',lambda e:var.set(keys[combo.current()]))
        self.choices.append((combo,var,keys))
        return combo
    # 重建显示文本并按需要记住语言偏好，不改变业务记录。
    # 参数：language、remember；self表示当前服务或控件实例（若有）。
    def set_language(self,language,remember=True):
        self.lang=language
        self.langbox.current(1 if language=='en' else 0)
        if remember:
            WORK.mkdir(exist_ok=True)
            (WORK/'language.txt').write_text(language,encoding='utf8')
        self.root.title(self.tr('校园文具店 AIS · 会计工作台'))
        for combo,var,keys in self.choices:
            combo.configure(values=[self.tr(k) for k in keys]);combo.current(keys.index(var.get()))
        for i,name in enumerate(('报表中心','业务办理','单据与凭证','账套管理')):
            self.tab.tab(i,text=self.tr(name))
        static_labels(self.root,self)
        self.entry.relabel()
        self.status.redraw();self.refresh();self.update_header()
        if self.detail.cols and len(self.detail.cols)>1:
            self.tg.show(self.tg.cols,self.tg.rows);self.trace_event()
        else:self.show_ledger()
    # 把模拟岗位转换为演示员工编号，业务服务仍会核验员工及岗位。
    def actor_id(self):return ROLES.index(self.role.get())+1
    # 统一界面日期为YYYY-MM-DD，供业务和历史查询使用。
    def date(self):return day(self.bizdate.get()).strftime('%Y-%m-%d')
    # 刷新账套、日期与期间状态提示，便于用户确认当前操作环境。
    def update_header(self):
        date=self.date()
        state=self.db.scalar('SELECT PeriodStatus FROM FiscalPeriod WHERE StartDate<=? AND EndDate>=?',day(date),day(date),default='—')
        self.book_label.set(self.db.path.stem+'   ·   '+self.tr({'Closed':'已锁期','Open':'期间开放'}.get(state,str(state))))
        self.path_info.set('当前账套   '+str(self.db.path))
    # 响应页签切换，更新相应页面展示。
    # 参数：_；self表示当前服务或控件实例（若有）。
    def tab_changed(self,_):
        current=self.tab.select()
        if current==str(self.reports):self.refresh()
        if current==str(self.trace):self.show_ledger()
    # 按当前日期与报表选项重新查询并显示结果。
    def refresh(self):
        try:
            date=self.date();name=self.report_name.get()
            cols,rows=management_report(self.db,name,date) if name in NAMES else self.db.report(name,date);self.rg.show(cols,rows)
            self.report_info.set(f'{name}    /    截至 {date}    /    {len(rows)} 行')
            self.agechart.pack_forget()
            if name=='应收账龄':self.plot_aging(cols,rows,date)
            self.status.set('已更新查询结果');self.update_header()
        except Exception as e:
            self.rg.show(['查询提示'],[(str(e),)]); self.report_info.set('查询未完成');self.status.set(str(e))
    # 依据当前账龄报告绘制图形，不另改应收记录。
    # 参数：cols、rows、date；self表示当前服务或控件实例（若有）。
    def plot_aging(self,cols,rows,date):
        chart=self.agechart;chart.pack(fill='x');chart.delete('all')
        idx=cols.index('账龄');amt=cols.index('应收原额')
        groups=('未到期','1–30天','31–60天','61–90天','90天以上')
        balances=[sum(r[amt] for r in rows if r[idx]==g) for g in groups]
        peak=max([1]+balances)
        chart.create_text(12,12,anchor='w',text=self.tr('按账龄查看欠款  ·  点击区间筛选，点击「查询」恢复全部'),fill='#285452')
        # 用途由下方原有说明和实现定义；该入口负责本模块中的 show_group 步骤。
        # 参数：group；self表示当前服务或控件实例（若有）。
        def show_group(group):
            selected=[r for r in rows if r[idx]==group]
            self.rg.show(cols,selected);self.report_info.set(f'{date}   /   {group}   /   {len(selected)} 张销售单')
        for i,(group,value) in enumerate(zip(groups,balances)):
            y=34+i*23;tag='age'+str(i);width=int(310*value/peak)
            chart.create_text(12,y,anchor='w',text=self.tr(group),fill='#244849',tags=tag)
            chart.create_rectangle(112,y-7,113+width,y+7,fill='#24766d',outline='',tags=tag)
            chart.create_text(122+width,y,anchor='w',text=f'{value:,.2f}',tags=tag)
            chart.tag_bind(tag,'<Button-1>',lambda event,g=group:show_group(g))
    # 把当前可见表格导出为CSV供复核，不写回业务数据库。
    def export(self):
        footer=[('截止日',self.date()),('生成时刻',datetime.now().strftime('%Y-%m-%d %H:%M')),('账套',self.db.path.name),
                ('口径','报表按业务日截止；预测与计提采用教学模拟参数')]
        dest=self.rg.export(self.root,self.tr(self.report_name.get())+'_'+self.date(),footer)
        if dest:self.status.set('已导出 '+dest)
    # 按所选单据类型读取列表，供进一步追踪事件。
    def show_ledger(self):
        try:
            tb,pk,fields,cols=LEDGERS[self.ledger.get()]
            rs=self.db.all('SELECT '+','.join('['+f+']' for f in fields)+f' FROM [{tb}] ORDER BY [{pk}] DESC')
            self.tg.show(cols,[list(r.values()) for r in rs]);self.detail.show(['追溯提示'],[('输入事件号，或双击含事件号的记录。单据索引显示当前账套全部记录。',)])
        except Exception as e:self.status.set(str(e))
    # 响应列表行选择，将该行关联编号传给详情查看。
    # 参数：_；self表示当前服务或控件实例（若有）。
    def drill(self,_):
        selection=self.tg.tree.selection()
        if not selection or '事件' not in self.tg.cols:return
        val=self.tg.rows[int(selection[0])][self.tg.cols.index('事件')]
        if val:self.eventno.set(str(val));self.trace_event()
    # 依据事件编号联查凭证与库存，解释一个业务的完整影响。
    def trace_event(self):
        try:
            try:eid=int(self.eventno.get().strip())
            except ValueError:raise RuleError('事件号应为整数。')
            e=self.db.one('SELECT * FROM LedgerEvent WHERE EventID=?',eid)
            if not e:raise RuleError('找不到该事件。')
            out=[]
            for r in self.db.all('SELECT * FROM qGLFacts WHERE EventID=? ORDER BY AccountCode',eid):
                out.append(('总账凭证 #'+str(r['JournalID']),r['AccountCode'],r['Debit'],r['Credit']))
            for r in self.db.all('SELECT * FROM StockMove WHERE EventID=?',eid):
                out.append(('库存流水 #'+str(r['MoveID']),'商品 '+str(r['ProductID']),r['QtyDelta'],r['ValueDelta']))
            self.detail.show(['记录','科目 / 商品','借方 / 数量变动','贷方 / 金额变动'],out)
            self.status.set(f"事件 #{eid} · {e['EventKind']} · {display(e['BizDate'])} · 原事件 {e['ReversalOfEventID'] or '—'}")
        except Exception as e:self.status.set(str(e))
    # 切换服务连接到指定账套，并刷新显示，防止混用旧连接。
    # 参数：path；self表示当前服务或控件实例（若有）。
    def open_book(self,path):
        candidate=Path(path).resolve()
        if candidate.parent==DATA.resolve():
            raise RuleError('请通过新建按钮使用模板副本。')
        if candidate==self.db.path:return
        db=System(candidate)
        try:
            for name in ('Employee','LedgerEvent','ForecastPolicy','CorrectionHeader','ActionReceipt'):
                db.scalar(f'SELECT Count(*) FROM [{name}]')
        except Exception:
            db.close();raise RuleError('这不是本系统的完整 Access 账套。')
        self.db.close();self.db=db
        if candidate.parent==WORK.resolve():(WORK/'last.txt').write_text(candidate.name,encoding='utf8')
        self.entry.build('create_po'); self.update_header();self.refresh();self.show_ledger()
        self.status.set('已打开 '+candidate.name)
    # 复制所选模板并打开副本，避免直接在模板上练习。
    # 参数：template；self表示当前服务或控件实例（若有）。
    def switch_copy(self,template):
        try:
            self.open_book(new_copy(template))
            self.bizdate.set('2026-09-02' if template=='opening' else '2026-09-30')
            self.update_header()
            self.tab.select(self.entry if template=='opening' else self.reports)
        except Exception as e:messagebox.showerror(self.tr('账套'),self.tr(str(e)),parent=self.root)
    # 通过文件选择框取得已有账套路径，再交统一打开流程。
    def open_file(self):
        p=filedialog.askopenfilename(parent=self.root,initialdir=WORK,filetypes=[(self.tr('Access 账套'),'*.accdb')])
        if p:
            try:self.open_book(p)
            except Exception as e:messagebox.showerror(self.tr('账套'),self.tr(str(e)),parent=self.root)
    # 收集备份目标并调用数据库备份方法，向用户显示结果。
    def backup(self):
        p=filedialog.asksaveasfilename(parent=self.root,initialdir=WORK,initialfile='备份_'+datetime.now().strftime('%Y%m%d_%H%M%S')+'.accdb',defaultextension='.accdb',filetypes=[(self.tr('Access 账套'),'*.accdb')])
        if not p:return
        dst=Path(p).resolve();source=self.db.path
        if dst==source or dst.parent==DATA.resolve() or dst.exists():
            messagebox.showerror(self.tr('备份'),self.tr('请选择一个新的备份文件名。'));return
        try:
            self.db.backup_to(dst)
            self.status.set('备份已保存 '+str(dst))
        except Exception as e:messagebox.showerror(self.tr('备份'),self.tr(str(e)))
    # 关闭对象持有的连接或窗口资源，具体关闭顺序见下方实现。
    def close(self):
        self.db.close();self.root.destroy()

# 建立应用入口与主窗口，随后进入界面事件循环。
def main():
    root=tk.Tk()
    try:
        path=Path(sys.argv[1]) if len(sys.argv)>1 else last_book()
        if path.resolve().parent==DATA.resolve():raise RuleError('请通过账套管理使用模板的工作副本。')
        app=App(root,path)
        if path.parent.resolve()==WORK.resolve():(WORK/'last.txt').write_text(path.name,encoding='utf8')
        root.mainloop()
    except Exception as e:
        messagebox.showerror('启动失败',str(e),parent=root);root.destroy()
        raise
if __name__=='__main__':
    from show import main as classroom_main
    classroom_main()


