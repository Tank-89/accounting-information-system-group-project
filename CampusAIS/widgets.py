# 中文阅读说明：公共展示控件：组织表格和CSV导出；显示格式与底层金额计算彼此分离。
# 本次仅补充注释：金额与业务规则以现有代码为准，SQL字符串及可执行语句保持原样。
"""Read-only views used by the desktop application."""
import csv
from datetime import datetime
from decimal import Decimal
from tkinter import filedialog, ttk
import tkinter as tk

# 把日期、金额及空值转换为适合表格阅读的显示形式。
# 参数：value；self表示当前服务或控件实例（若有）。
def display(value):
    if value is None: return "—"
    if isinstance(value,datetime): return value.strftime('%Y-%m-%d %H:%M') if value.hour or value.minute else value.strftime('%Y-%m-%d')
    if isinstance(value,Decimal): return f'{value:,.2f}'
    return str(value)

class Grid(ttk.Frame):
    # 初始化当前对象的状态、连接或控件；具体资源按下方构造步骤建立。
    # 参数：parent、height；self表示当前服务或控件实例（若有）。
    def __init__(self,parent,height=12):
        super().__init__(parent)
        self.tree=ttk.Treeview(self,show='headings',height=height,selectmode='browse')
        vy=ttk.Scrollbar(self,orient='vertical',command=self.tree.yview)
        hx=ttk.Scrollbar(self,orient='horizontal',command=self.tree.xview)
        self.tree.configure(yscrollcommand=vy.set,xscrollcommand=hx.set)
        self.tree.grid(row=0,column=0,sticky='nsew');vy.grid(row=0,column=1,sticky='ns');hx.grid(row=1,column=0,sticky='ew')
        self.columnconfigure(0,weight=1);self.rowconfigure(0,weight=1)
        self.tree.tag_configure('alternate',background='#edf4f3')
        self.cols=[];self.rows=[]
    # 设置表格列及数据行，更新当前查询结果展示。
    # 参数：cols、rows；self表示当前服务或控件实例（若有）。
    def show(self,cols,rows):
        translate=getattr(self.winfo_toplevel(),"translate",lambda value:value)
        self.cols=list(cols);self.rows=list(rows)
        tr=self.tree
        tr.delete(*tr.get_children())
        keys=[f'k{i}' for i in range(len(cols))]
        tr.configure(columns=keys)
        from tkinter.font import Font
        font=Font(family='Microsoft YaHei UI',size=10)
        for i,(k,l) in enumerate(zip(keys,cols)):
            width=max([font.measure(str(translate(l)))+30,70]+[font.measure(translate(display(r[i])))+24 for r in self.rows[:80]])
            tr.heading(k,text=translate(l));tr.column(k,width=min(480,width),minwidth=50,anchor='w',stretch=True)
        for i,row in enumerate(self.rows):
            tr.insert('','end',iid=str(i),values=[translate(display(v)) for v in row],tags=('alternate',) if i%2 else ())
    # 把当前可见表格导出为CSV供复核，不写回业务数据库。
    # 参数：parent、name、footer；self表示当前服务或控件实例（若有）。
    def export(self,parent,name,footer=()):
        dest=filedialog.asksaveasfilename(parent=parent,defaultextension='.csv',filetypes=[('CSV','*.csv')],initialfile=name+'.csv')
        if dest:
            with open(dest,'w',encoding='utf-8-sig',newline='') as f:
                w=csv.writer(f);translate=getattr(parent,'translate',lambda value:value);w.writerow([translate(v) for v in self.cols]);w.writerows([[translate(v) for v in row] for row in self.rows])
                if footer:
                    w.writerow([]);w.writerows([[translate(v) for v in row] for row in footer])
        return dest

