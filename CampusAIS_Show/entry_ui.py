# 中文阅读说明：动态业务表单：依据字段规格生成控件，将显示值转换为业务参数，再调用统一服务。
# 本次仅补充注释：金额与业务规则以现有代码为准，SQL字符串及可执行语句保持原样。
"""Editable, validated transaction forms for the tkinter workstation."""
import csv
from decimal import InvalidOperation
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import uuid
from core import BASE, D, day, RuleError
from i18n import LocalText, static_labels
from forms import ACTIONS, CATALOG, CN, STATUS, field,ref,spec
from widgets import Grid,display

ACTIONS.update({
    'propose_correction':spec('提交供方发票冲销','采购与应付','会计',[ref('event_id','原发票确认事件','billevent'),field('reason','纠错原因')]),
    'post_correction':spec('审批供方发票冲销','采购与应付','经理',[ref('correction_id','冲销申请','correction')]),
})
CATALOG['billevent']=('Bill','EventID',['VendorRef'])
CATALOG['correction']=('CorrectionHeader','CorrectionID',['BillID','CorrectionStatus'])

class EntryForm(ttk.Frame):
    # 初始化当前对象的状态、连接或控件；具体资源按下方构造步骤建立。
    # 参数：app、parent；self表示当前服务或控件实例（若有）。
    def __init__(self,app,parent):
        super().__init__(parent);self.app=app
        self.columnconfigure(1,weight=1);self.rowconfigure(0,weight=1)
        side=ttk.Frame(self,padding=(6,10));side.grid(row=0,column=0,sticky='nsew')
        self.menu=ttk.Treeview(side,show='tree',selectmode='browse',style='Menu.Treeview',height=16)
        self.menu.column('#0',width=248,minwidth=200,stretch=False)
        scroll=ttk.Scrollbar(side,orient='vertical',command=self.menu.yview);self.menu.configure(yscrollcommand=scroll.set)
        self.menu.pack(side='left',fill='y');scroll.pack(side='right',fill='y')
        for key,(label,group,_,__,___) in ACTIONS.items():
            if not self.menu.exists(group):self.menu.insert('','end',iid=group,text=group,open=(group=='采购与应付'))
            self.menu.insert(group,'end',iid=key,text=label)
        self.menu.bind('<<TreeviewSelect>>',self._choose)
        right=ttk.Frame(self);right.grid(row=0,column=1,sticky='nsew')
        self.footer=ttk.Frame(right,padding=(12,0,10,3));self.footer.pack(side='bottom',fill='x')
        viewport=tk.Canvas(right,background='#f6f8f7',highlightthickness=0,width=150,height=140)
        vertical=ttk.Scrollbar(right,orient='vertical',command=viewport.yview)
        vertical.pack(side='right',fill='y');viewport.pack(side='left',fill='both',expand=True)
        viewport.configure(yscrollcommand=vertical.set)
        self.panel=ttk.Frame(viewport,padding=(12,5,5,5))
        item=viewport.create_window((0,0),window=self.panel,anchor='nw')
        viewport.bind('<Configure>',lambda e:viewport.itemconfigure(item,width=e.width))
        self.panel.bind('<Configure>',lambda e:viewport.configure(scrollregion=viewport.bbox('all')))
        self.viewport=viewport
        self.method='create_po';self.select('create_po')

    # 按指定业务键选择并显示对应表单。
    # 参数：key；self表示当前服务或控件实例（若有）。
    def select(self,key):
        self.menu.item(ACTIONS[key][1],open=True);self.menu.selection_set(key);self.menu.see(key)
        self.build(key)
    # 响应业务列表选择，转到对应字段布局。
    # 参数：_；self表示当前服务或控件实例（若有）。
    def _choose(self,_):
        chosen=self.menu.selection()
        if chosen and chosen[0] in ACTIONS and chosen[0]!=self.method:self.build(chosen[0])

    # 读取可引用单据与主数据，生成带编号的选择项。
    # 参数：kind；self表示当前服务或控件实例（若有）。
    def options(self,kind):
        table,pk,attrs=CATALOG[kind]
        query='SELECT '+','.join('['+s+']' for s in [pk]+attrs)+f' FROM [{table}] WHERE [{pk}] IS NOT NULL ORDER BY [{pk}] DESC'
        if kind in ('supplier','product','customer'):query=query[:-4]+'ASC'
        return [str(r[pk])+'  |  '+' · '.join((self.app.tr(CN[c])+' ' if c in CN else '')+self.app.tr(STATUS.get(str(r[c]),display(r[c]))) for c in attrs) for r in self.app.db.all(query)]

    # 依据字段类型创建文本或选择控件，并记录其输入变量。
    # 参数：box、spec、idx、row；self表示当前服务或控件实例（若有）。
    def make_input(self,box,spec,idx,row=0):
        key,label,kind,default=spec
        ttk.Label(box,text=label,style='Field.TLabel').grid(row=row,column=idx,sticky='w',padx=(0,10),pady=(4,3))
        cell=ttk.Frame(box);cell.grid(row=row+1,column=idx,sticky='ew',padx=(0,10))
        box.columnconfigure(idx,weight=1)
        var=tk.StringVar(value=str(default))
        if kind.startswith('@'):
            opts=self.options(kind[1:]);widget=ttk.Combobox(cell,textvariable=var,values=opts,state='readonly',width=18)
            self.ref_widgets.append((kind[1:],widget,var))
            if opts:var.set(opts[0])
        elif kind=='bool':
            widget=ttk.Combobox(cell,textvariable=var,values=('社团赊销','散客现结'),state='readonly',width=13);var.set('社团赊销')
        else:
            if kind=='file':var.set(str(BASE/'examples'/default))
            widget=ttk.Entry(cell,textvariable=var,width=16)
        if kind=='bool':self.bool_widget=(widget,var)
        widget.pack(side='left',fill='x',expand=True)
        self.inputs[str(var)]=widget
        widget.field_label=label
        if kind=='file':
            # 用途由下方原有说明和实现定义；该入口负责本模块中的 select_file 步骤。
            def select_file():
                name=filedialog.askopenfilename(parent=self.app.root,initialdir=BASE/'examples',filetypes=[('CSV','*.csv'),(self.app.tr('所有文件'),'*.*')])
                if name:var.set(name)
            ttk.Button(cell,text='浏览',command=select_file,width=5).pack(side='left')
        return var
    # 按业务规格重建表头和明细控件，各业务可复用同一表单机制。
    # 参数：key；self表示当前服务或控件实例（若有）。
    def build(self,key):
        self.method=key;self.request_key=None;self.last_signature=None
        for w in self.panel.winfo_children()+self.footer.winfo_children():w.destroy()
        self.viewport.yview_moveto(0)
        self.ref_widgets=[];self.bool_widget=None;self.inputs={}
        label,group,roles,fields,lines=ACTIONS[key]
        ttk.Label(self.panel,text=group,style='Kicker.TLabel').pack(anchor='w')
        ttk.Label(self.panel,text=label,style='Page.TLabel').pack(anchor='w',pady=(2,4))
        ttk.Label(self.panel,text='办理岗位  ·  '+roles).pack(anchor='w',pady=(0,8))
        outer=ttk.Frame(self.panel);outer.pack(fill='x')
        self.vars={}
        for i,sp in enumerate(fields):
            self.vars[sp[0]]=self.make_input(outer,sp,i%2,(i//2)*2)
        self.items=[];self.linevars={}
        if lines:
            box=ttk.LabelFrame(self.panel,text='单据明细',padding=7);box.pack(fill='both',expand=True,pady=(10,5))
            editor=ttk.Frame(box);editor.pack(fill='x')
            for j,sp in enumerate(lines[1]):self.linevars[sp[0]]=self.make_input(editor,sp,j)
            strip=ttk.Frame(box);strip.pack(fill='x',pady=6)
            self.add_button=ttk.Button(strip,text='加入明细',command=self.add_line)
            self.add_button.pack(side='left')
            ttk.Button(strip,text='移除选中行',command=self.remove_line).pack(side='left',padx=5)
            self.lines_grid=Grid(box,height=3);self.lines_grid.pack(fill='both',expand=True)
            self.show_lines()
        controls=ttk.Frame(self.footer);controls.pack(fill='x',pady=(4,2))
        self.submit_button=ttk.Button(controls,text='提交办理',style='Accent.TButton',command=self.submit);self.submit_button.pack(side='left')
        if getattr(self.app,'guided',False):
            self.submit_button.state(['disabled'])
        ttk.Button(controls,text='新建同类业务',command=lambda:self.build(key)).pack(side='left',padx=8)
        self.result=LocalText(self.app,'待提交。请核对顶部的业务日期与模拟岗位。')
        self.result_label=ttk.Label(self.footer,textvariable=self.result,style='Result.TLabel',wraplength=650,padding=(6,4))
        self.result_label.pack(fill='x',pady=2)

        self.relabel()

    # 切换语言后刷新标签，保留业务字段对应关系。
    def relabel(self):
        app=self.app
        for key,(label,group,_,__,___) in ACTIONS.items():
            self.menu.item(group,text=app.tr(group));self.menu.item(key,text=app.tr(label))
        self.menu.column('#0',width=258 if app.lang=='en' else 248)
        static_labels(self.panel,app);static_labels(self.footer,app)
        for kind,widget,var in self.ref_widgets:
            selected=var.get().partition('|')[0].strip()
            values=self.options(kind);widget.configure(values=values)
            var.set(next((v for v in values if v.partition('|')[0].strip()==selected),values[0] if values else ''))
        if self.bool_widget:
            widget,var=self.bool_widget;cash=var.get() in ('散客现结','Pay in full')
            options=[app.tr('社团赊销'),app.tr('散客现结')]
            widget.configure(values=options);var.set(options[int(cash)])
        if ACTIONS[self.method][4]:self.show_lines()
        self.result.redraw()

    # 将显示文本转换成编号、数量、金额等实际参数，供服务进一步校验。
    # 参数：spec、var；self表示当前服务或控件实例（若有）。
    def convert(self,spec,var):
        k,lab,kind,default=spec
        v=var.get().strip()
        if kind=='optional':return v or None
        if not v:raise RuleError('请填写或选择：'+lab)
        if kind.startswith('@'):return int(v.split('|')[0].strip())
        try:
            if kind=='amount':return D(v)
            if kind=='int':return int(v)
        except (ValueError,InvalidOperation) as exc:raise RuleError(f'{lab}：请输入有效数字。') from exc
        if kind=='bool':return v in ('散客现结','Pay in full')
        if kind=='date':return day(v).strftime('%Y-%m-%d')
        if kind=='file':
            columns=(['bank_date','reference','signed_amount'] if self.method=='import_bank' else
                ['week_start','units','lead_weeks','term_start','exam_week','club_fair','is_open','stockout'])
            with open(v,encoding='utf-8-sig',newline='') as stream:
                reader=csv.DictReader(stream)
                if not set(columns).issubset(reader.fieldnames or []):raise RuleError('CSV 表头应为 '+','.join(columns))
                return [tuple(row[c].strip() for c in columns) for row in reader]
        return v
    # 将当前明细缓存刷新到表格，尚未提交的行不等于已入账。
    def show_lines(self):
        specs=ACTIONS[self.method][4][1]
        self.lines_grid.show([f[1] for f in specs],[[v for v in values] for values in self.items])
    # 转换并加入一条明细到当前表单缓存，提交前仍可检查。
    def add_line(self):
        try:
            specs=ACTIONS[self.method][4][1]
            self.items.append(tuple(self.convert(s,self.linevars[s[0]]) for s in specs))
            self.show_lines();return True
        except Exception as exc:self.result.set('输入有误  ·  '+str(exc));return False
    # 删除尚未提交的选中明细，不删除数据库已过账记录。
    def remove_line(self):
        sel=self.lines_grid.tree.selection()
        if sel:self.items.pop(int(sel[0]));self.show_lines()
    # 转换表单值并调用配置对应的业务方法；最终授权及会计校验仍在服务端完成。
    # 参数：confirm；self表示当前服务或控件实例（若有）。
    def submit(self,confirm=True,request_key=None):
        rid=None
        try:
            if getattr(self.app,'guided',False) and not request_key:
                return None
            key=self.method;label,group,roles,fields,lines=ACTIONS[key]
            params={sp[0]:self.convert(sp,self.vars[sp[0]]) for sp in fields}
            if lines:
                if not self.items:raise RuleError('请先按「加入明细」，再提交本单。')
                params[lines[0]]=list(self.items)
            actor=self.app.actor_id();date=self.app.date()
            sig=repr((key,actor,date,params))
            if request_key:
                self.request_key=request_key;self.last_signature=sig
            elif sig!=self.last_signature:self.request_key=uuid.uuid4().hex;self.last_signature=sig
            if confirm and key=='close_period' and not messagebox.askyesno(self.app.tr('确认锁期'),self.app.tr('锁定此账套的本期后，不能再录入本期业务。继续？'),parent=self.app.root):return
            rid=getattr(self.app.db,key)(actor,date,**params,request_key=self.request_key)
            msg=f'办理成功  ·  {label}  ·  记录 #{rid}'
            if key=='match_bill':
                b=self.app.db.one('SELECT BillStatus,ReasonText FROM Bill WHERE BillID=?',rid)
                msg=f'发票 #{rid}  ·  '+STATUS.get(b['BillStatus'],b['BillStatus'])+'  ·  '+str(b['ReasonText'] or '数量和价格均通过检查。')
            if key=='deliver':
                m=self.app.db.one('SELECT TOP 1 P.POID,L.OrderQty FROM ([PO] AS P INNER JOIN POLine AS L ON P.POID=L.POID) INNER JOIN StockMove AS M ON P.TriggerMoveID=M.MoveID WHERE M.EventID=(SELECT EventID FROM Sale WHERE SaleID=?)',rid)
                if m: msg+=f"  ·  自动补货草稿 #{m['POID']}，建议 {m['OrderQty']} 本"
            for kind,widget,var in self.ref_widgets:
                selected=var.get().partition('|')[0].strip()
                opts=self.options(kind);widget.configure(values=opts)
                var.set(next((v for v in opts if v.partition('|')[0].strip()==selected),opts[0] if opts else ''))
            self.result.set(msg);self.app.status.set(msg);self.app.update_header()
            return rid
        except Exception as exc:
            if rid is not None:
                self.result.set(f'业务已保存 #{rid}，重新查询可查看详情。{exc}')
                return rid
            msg='未完成  ·  '+str(exc)
            self.result.set(msg);self.app.status.set(msg);return None

