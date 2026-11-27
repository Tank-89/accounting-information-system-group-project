"""Classroom edition. Every run uses private copies of the bundled Access templates."""
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4
import shutil
import tkinter as tk
from tkinter import ttk, messagebox

from app import App, DATA, WORK
from demo import check_september
from entry_ui import ACTIONS
from i18n import tr
from operation_cues import OperationCues
from scenes import INPUTS, SCENES
from widgets import Grid


@contextmanager
def session_directory():
    WORK.mkdir(exist_ok=True)
    with TemporaryDirectory(prefix='stage_', dir=WORK) as folder:
        yield Path(folder).resolve()


class Stage(App):
    guided = True

    def __init__(self, root, folder):
        self.folder = folder
        self.index = -1
        self.job = self.playback = None
        self.continuous = self.paused = False
        self.failed = False
        self.error_values = None
        self.delay = 1500
        self.manual_steps = True
        self.note = ("点击「下一步」开始，每点击一次推进一个操作。", "Click Next step to advance one operation at a time.")
        self.evidence_data = None
        super().__init__(root, self.copy_book("opening"))
        self.tab.hide(self.books)
        self.evidence = ttk.Frame(self.tab, padding=14)
        self.tab.add(self.evidence)
        self.chart = tk.Canvas(self.evidence, height=95, highlightthickness=0, bg="#edf4f3")
        self.table = Grid(self.evidence)
        self.table.pack(fill="both", expand=True)
        bar = ttk.Frame(root, padding=(14, 3))
        bar.pack(fill="x", before=self.tab)
        controls = ttk.Frame(bar)
        controls.pack(fill="x")
        self.screens = {}
        for lang, title in (("zh", "中文大屏"), ("en", "English screen")):
            ttk.Button(controls, text=title, command=lambda l=lang: self.open_screen(l)).pack(side="right", padx=2)
        self.buttons = []
        for names, callback in [
            (("播放下一幕", "Play next"), self.next_scene),
            (("连续播放", "Autoplay"), self.auto),
            (("暂停", "Pause"), self.pause),
        ]:
            w = ttk.Button(controls, command=callback)
            w.pack(side="left", padx=(0, 4))
            self.buttons.append((w, names))
        self.directory = ttk.Combobox(controls, state="readonly", width=32)
        self.directory.pack(side="left", padx=4)
        jump = ttk.Button(controls, command=self.jump)
        jump.pack(side="left")
        self.buttons.append((jump, ("跳转 / 重播", "Jump / replay")))
        self.pace = ttk.Combobox(controls, state="readonly", width=10)
        self.pace.pack(side="right", padx=4)
        self.pace.bind("<<ComboboxSelected>>", lambda _: setattr(self, "delay", (3200, 1500, 600)[self.pace.current()]))
        step_row = ttk.Frame(bar)
        step_row.pack(fill="x", pady=(4, 0))
        self.step_button = ttk.Button(step_row, style="Accent.TButton", command=self.next_step)
        self.step_button.pack(side="left", padx=(0, 12))
        self.headline = ttk.Label(step_row, style="Field.TLabel")
        self.headline.pack(anchor="w", pady=(4, 0))
        self.cue = ttk.Label(bar, wraplength=960)
        self.cue.pack(anchor="w")
        self.notice = ttk.Label(bar, font=("Microsoft YaHei UI", 11, "bold"), padding=(10, 4), wraplength=960)
        self.notice.pack(fill="x", pady=(3, 2))
        self.cues = OperationCues(self)
        self.redraw()
        self.tab.select(self.evidence)
        self.show_table(("课堂展演", "Classroom walkthrough"),
                        [(("九月业务与月结", "September operations and closing"), "01–12"),
                         (("需求预测与策略发布", "Demand forecasting and policy publication"), "13–15"),
                         (("内控实验", "Internal control experiments"), "16–18")])

    def open_screen(self, lang):
        if lang in self.screens:
            self.screens[lang][0].lift()
            return
        i = int(lang == "en")
        win = tk.Toplevel(self.root, bg="#122e32")
        win.title(("课堂事件大屏", "Classroom event screen")[i])
        win.geometry("980x650")
        def close():
            self.screens.pop(lang, None)
            win.destroy()
        win.protocol("WM_DELETE_WINDOW", close)
        win.bind("<Escape>", lambda _: win.attributes("-fullscreen", False))
        toggle = lambda: win.attributes("-fullscreen", not win.attributes("-fullscreen"))
        win.bind("<F11>", lambda _: toggle())
        ttk.Button(win, text=("全屏 / F11", "Full screen / F11")[i], command=toggle).pack(anchor="ne", padx=18, pady=10)
        def label(size, color, bold=False):
            w = tk.Label(win, font=("Microsoft YaHei UI", size, "bold" if bold else "normal"),
                         fg=color, bg="#122e32", anchor="w", justify="left", wraplength=880)
            w.pack(fill="x", padx=36, pady=5)
            return w
        title = label(25, "white", True)
        event = label(18, "#b7e5de")
        label(15, "#fed382", True).configure(text=("系统正在处理", "System activity")[i])
        activity = label(26, "white", True)
        result = label(17, "#b7e5de")
        def resize(e):
            if e.widget is win:
                for w in (title, event, activity, result):
                    w.configure(wraplength=max(200, e.width-82))
        win.bind("<Configure>", resize)
        self.screens[lang] = (win, title, event, activity, result)
        self.refresh_screens()

    def refresh_screens(self):
        from operation_cues import PALETTE
        for lang, (_, title, event, activity, result) in self.screens.items():
            i = int(lang == "en")
            scene = SCENES[self.index] if self.index >= 0 else None
            title.configure(text=f"{self.index+1:02d}   {scene[0][i]}" if scene else ("课堂展演", "Classroom walkthrough")[i])
            event.configure(text=scene[1][i] if scene else ("等待开始", "Waiting to start")[i])
            cue = self.cues.base
            msg = self.note[i]
            if cue:
                widget, kind, caption = cue
                msg = PALETTE[kind][0][i] + "   " + caption[i]
                if kind == "input" and widget.winfo_exists():
                    msg = PALETTE[kind][0][i] + "   " + tr(widget.field_label, lang) + "   " + widget.get()
            activity.configure(text=(("已暂停 · ", "Paused · ")[i] if self.paused else "") + msg)
            result.configure(text=getattr(self, "screen_result", ("", ""))[i])

    def local(self, pair):
        return pair[self.lang == "en"]

    def set_language(self, language, remember=True):
        super().set_language(language, remember)
        if hasattr(self, "directory"):
            self.redraw()
            self.draw_table()

    def redraw(self):
        self.root.title(self.local(("校园文具店 AIS · 课堂展演版", "Campus AIS · Classroom edition")))
        self.tab.tab(self.evidence, text=self.local(("展演结果", "Scene evidence")))
        for btn, names in self.buttons:
            btn.configure(text=self.local(names))
        active = self.playback is not None
        self.step_button.configure(text=self.local(("下一步  ▶", "Next step  ▶")))
        self.step_button.state(["disabled" if self.failed or (self.index == 17 and not active) else "!disabled"])
        self.buttons[0][0].state(["disabled" if active or self.index == 17 or self.failed else "!disabled"])
        self.buttons[1][0].state(["disabled" if self.failed or self.index == 17 else "!disabled"])
        if self.continuous:
            self.buttons[1][0].configure(text=self.local(("本幕后停", "Stop after scene")))
        self.buttons[2][0].state(["!disabled" if active and not self.manual_steps else "disabled"])
        if self.paused:
            self.buttons[2][0].configure(text=self.local(("继续", "Resume")))
        selected = self.directory.current()
        titles = [f"{i:02d}  {self.local(s[0])}" for i, s in enumerate(SCENES, 1)]
        self.directory.configure(values=titles)
        self.directory.current(selected if selected >= 0 else max(0, self.index))
        pace = self.pace.current()
        self.pace.configure(values=[self.local(p) for p in (("慢速", "Slow"), ("标准速度", "Normal"), ("快速", "Fast"))])
        self.pace.current(pace if pace >= 0 else 1)
        self.headline.configure(text=titles[self.index] if self.index >= 0 else self.local(("课堂展演 · 18 幕", "Classroom walkthrough · 18 scenes")))
        self.cue.configure(text=self.local(SCENES[self.index][1]) if self.index >= 0 else "")
        self.cues.render()
        self.refresh_screens()

    def copy_book(self, name):
        path = self.folder / (name + "_" + uuid4().hex[:8] + ".accdb")
        shutil.copyfile(DATA / (name + ".accdb"), path)
        return path

    def open_book(self, path):
        if Path(path).resolve().parent != self.folder:
            raise ValueError("请选择本场展演的独立账套。 / Only this session's books are available.")
        super().open_book(path)

    def close(self):
        self.cancel_timer()
        self.cues.clear()
        super().close()

    def cancel_timer(self):
        if self.job is not None:
            self.root.after_cancel(self.job)
            self.job = None

    def next_step(self):
        self.cancel_timer()
        self.manual_steps = True
        self.continuous = self.paused = False
        if self.playback is not None:
            self.tick()
        elif self.index + 1 < len(SCENES):
            self.start(self.index + 1, rebuild=False)

    def next_scene(self):
        self.manual_steps = False
        if self.playback is None and self.index + 1 < len(SCENES):
            self.start(self.index + 1, rebuild=False)

    def auto(self):
        was_manual = self.manual_steps
        self.manual_steps = False
        self.continuous = not self.continuous
        if not self.continuous and self.playback is None:
            self.cancel_timer()
        self.redraw()
        if self.continuous and self.playback is None:
            self.next_scene()
        elif was_manual and self.playback is not None:
            self.tick()

    def jump(self):
        target = self.directory.current()
        if target >= 0:
            self.continuous = False
            self.start(target, rebuild=True)

    def start(self, index, rebuild):
        self.cancel_timer()
        self.cues.finish_step()
        if self.playback is not None:
            self.playback.close()
        self.screen_result = ("", "")
        self.index = index
        self.failed = False
        self.directory.current(index)
        self.paused = False
        self.playback = self.scene(index, rebuild)
        self.tick()

    def pause(self):
        if self.playback is None:
            return
        self.paused = not self.paused
        self.cancel_timer()
        self.redraw()
        if not self.paused:
            self.tick()

    def tick(self):
        self.job = None
        try:
            wait = next(self.playback)
        except StopIteration:
            self.playback = None
            self.cues.finish_step()
            if self.index == len(SCENES) - 1:
                self.continuous = False
            self.note = ("本幕完成，可查看报表或继续。", "Scene complete. Inspect the reports or continue.")
            self.redraw()
            if self.continuous and self.index < len(SCENES) - 1:
                self.job = self.root.after(self.delay, self.next_scene)
            return
        except Exception as error:
            self.playback = None
            self.cues.clear()
            self.continuous = False
            self.failed = True
            self.note = (f"已停止，请用目录重播本幕。{error}", f"Stopped. Replay this scene from the list. {error}")
            self.redraw()
            return
        self.redraw()
        if not self.manual_steps:
            self.job = self.root.after(wait, self.tick)

    def fill(self, number, reuse=False, visible=True):
        rec = INPUTS[str(number)]
        method = rec["action"]
        self.role.set(rec["role"])
        self.bizdate.set(rec["date"])
        self.update_header()
        if visible:
            self.tab.select(self.entry)
        form = self.entry
        if not reuse or form.method != method:
            form.select(method)
        form.items.clear()
        for _, var, _, value in self.fields(rec):
            var.set(value)
        if ACTIONS[method][4] and not form.add_line():
            raise ValueError(form.result.get())
        return method

    def fields(self, rec):
        form = self.entry
        method = rec["action"]
        _, _, _, fields, line = ACTIONS[method]
        specs = list(fields) + (list(line[1]) if line else [])
        for pos, (spec, value) in enumerate(zip(specs, rec["values"], strict=True)):
            key, _, kind, _ = spec
            if kind.startswith("@"):
                opts = form.options(kind[1:])
                value = next(v for v in opts if v.partition("|")[0].strip() == value)
            elif kind == "file":
                value = str(DATA.parent / "examples" / Path(value).name)
            elif kind == "bool":
                value = self.tr(value)
            variables = form.vars if pos < len(fields) else form.linevars
            var = variables[key]
            yield spec, var, form.inputs[str(var)], value

    def beat(self, factor):
        return max(1, round(self.delay * factor))

    def reveal(self, widget):
        # The field editor scrolls independently from the fixed submit button.
        canvas = self.entry.viewport
        canvas.update_idletasks()
        content = canvas.bbox("all")
        if not content or canvas.winfo_height() < 2:
            return
        y = widget.winfo_rooty() - canvas.winfo_rooty()
        if y < 20 or y + widget.winfo_height() > canvas.winfo_height() - 8:
            canvas.yview_moveto(max(0, canvas.canvasy(0) + y - 36) / max(1, content[3] - content[1]))

    def animate_form(self, number):
        rec = INPUTS[str(number)]
        method, role, date = rec["action"], rec["role"], rec["date"]
        if self.role.get() != role:
            before = self.role.get()
            self.role.set(role)
            self.cues.mark(self.role_box, "switch", (f"岗位   {before} → {role}",
                           f"Role   {tr(before, 'en')} → {tr(role, 'en')}"))
            yield self.beat(.65)
        if self.bizdate.get() != date:
            self.bizdate.set(date)
            self.update_header()
            self.cues.mark(self.date_box, "switch", (f"业务日期   {date}", f"Business date   {date}"))
            yield self.beat(.45)
        if self.tab.select() != str(self.entry):
            self.tab.select(self.entry)
            self.cues.mark(self.tab, "switch", ("打开业务办理", "Open transaction entry"))
            yield self.beat(.45)
        form = self.entry
        form.select(method)
        label = ACTIONS[method][0]
        self.cues.mark(form.menu, "switch", (label, tr(label, "en")))
        token = form.submit_button
        yield self.beat(.5)
        if not token.winfo_exists():
            return False
        for spec, var, widget, value in self.fields(rec):
            _, label, kind, _ = spec
            choice = kind.startswith("@") or kind in ("bool", "file")
            self.reveal(widget)
            if not choice:
                var.set("")
            names = (label, tr(label, "en"))
            self.cues.mark(widget, "switch" if choice else "input", names)
            if not self.manual_steps:
                yield self.beat(.22)
            if not token.winfo_exists():
                return False
            if choice:
                # Use the current language if the presenter switched during a pause.
                if kind.startswith("@"):
                    pk = value.partition("|")[0].strip()
                    value = next(v for v in form.options(kind[1:]) if v.partition("|")[0].strip() == pk)
                if kind == "bool":
                    value = self.tr("散客现结" if value in ("散客现结", "Pay in full") else "社团赊销")
                var.set(value)
                shown = Path(value).name if kind == "file" else value
                if kind == "file":
                    widget.xview_moveto(1)
            else:
                for length in range(1, len(value) + 1):
                    if not token.winfo_exists():
                        return False
                    var.set(value[:length])
                    widget.icursor("end")
                    widget.xview_moveto(1)
                    if not self.manual_steps:
                        yield self.beat(.065)
                shown = value or "—"
            captions = tuple(f"{name}   {shown}" for name in names)
            self.cues.mark(widget, "switch" if choice else "input", captions)
            yield self.beat(.36)
            if not token.winfo_exists():
                return False
        if ACTIONS[method][4]:
            self.reveal(form.add_button)
            self.cues.mark(form.add_button, "click", ("加入明细", "Add line"))
            yield self.beat(.4)
            if not token.winfo_exists():
                return False
            if not form.add_line():
                raise ValueError(form.result.get())
            tree = form.lines_grid.tree
            tree.selection_set(tree.get_children()[-1])
            self.reveal(tree)
            self.cues.mark(tree, "result", ("明细已加入，准备提交", "Line added, ready to submit"))
            yield self.beat(.4)
        if not token.winfo_exists():
            return False
        self.cues.mark(token, "click", (f"提交办理 · {label}", f"Submit · {tr(label, 'en')}"))
        yield self.beat(.55)
        if not token.winfo_exists():
            return False
        # Keep the pressed control in place. Reapply the scenario before the single
        # business call so edits made during discussion cannot alter the case.
        self.fill(number, reuse=True)
        self.last_result = self.submit_step(number)
        held = method == "match_bill" and self.db.scalar("SELECT BillStatus FROM Bill WHERE BillID=?", self.last_result) == "Held"
        msg = form.result.source
        self.screen_result = (msg, tr(msg, "en"))
        self.cues.mark(form.result_label, "held" if held else "result", (msg, tr(msg, "en")))
        return True

    def submit_step(self, number):
        result = self.entry.submit(confirm=False, request_key=f"CLASSROOM-{number}")
        if result is None:
            raise ValueError(self.entry.result.get())
        return result

    def setup_steps(self, index, rebuild):
        # Jumping reconstructs only the prerequisites on a fresh copy. Normal playback
        # keeps the same September ledger through close. October branches off that ledger.
        if index <= 11:
            if rebuild:
                self.open_book(self.copy_book("opening"))
                return [v for scene in SCENES[:index] for v in scene[2] if isinstance(v, int)]
        elif index <= 14:
            if rebuild:
                self.open_book(self.copy_book("september"))
                return [29] if index >= 13 else []
            if index == 12:
                path = self.folder / ("October_" + uuid4().hex[:8] + ".accdb")
                self.db.backup_to(path)
                self.open_book(path)
        else:
            self.open_book(self.copy_book("opening"))
            if index == 17:
                return list(range(1, 10))
        return []

    def scene(self, index, rebuild):
        prerequisites = self.setup_steps(index, rebuild)
        if prerequisites:
            self.show_table(SCENES[index][0], [(("正在准备本幕所需单据", "Preparing prerequisite transactions"), len(prerequisites))])
        for count, number in enumerate(prerequisites, 1):
            progress = f"{count} / {len(prerequisites)}"
            self.note = (f"正在准备前序单据   {progress}", f"Preparing prerequisite transactions   {progress}")
            self.fill(number, visible=False)
            self.submit_step(number)
            if not self.manual_steps:
                yield 1
        date = "2026-10-01" if 12 <= index <= 14 else "2026-09-01" if index == 0 else self.date()
        if self.bizdate.get() != date:
            self.bizdate.set(date)
            self.cues.mark(self.date_box, "switch", (f"业务日期   {date}", f"Business date   {date}"))
            yield self.beat(.45)
        self.update_header()
        for item in SCENES[index][2]:
            if isinstance(item, int):
                while not (yield from self.animate_form(item)):
                    # A presenter opened another form while paused. Restart only
                    # this unfinished action; it has not reached the service yet.
                    pass
            else:
                self.view(item)
                if self.tab.select() == str(self.evidence) and self.evidence_data:
                    rows = self.evidence_data[1]
                    self.screen_result = tuple("   ·   ".join(f"{key[i]}  {val[i] if isinstance(val,tuple) else tr(str(val),lang)}" for key,val in rows[:4]) for i,lang in enumerate(("zh","en")))
                label = item[1:] if item.startswith(("R","L")) else "销售退货" if item == "return" else None
                names = (label, tr(label, "en")) if label else SCENES[index][0]
                self.cues.mark(self.tab, "switch", (f"打开 · {names[0]}", f"Open · {names[1]}"))
                yield self.beat(.5)
                target = self.report_box if item.startswith("R") else self.ledger_box if item.startswith("L") or item == "return" else self.table.tree
                if target is self.table.tree and target.get_children():
                    target.selection_set(target.get_children()[0])
                self.cues.mark(target, "result", names)
            yield self.delay

    def show_table(self, title, rows):
        self.evidence_data = (title, rows)
        self.draw_table()
        self.tab.select(self.evidence)

    def draw_table(self):
        if self.evidence_data:
            title, rows = self.evidence_data
            self.table.show([self.local(title), self.local(("查询结果", "Result"))],
                            [(self.local(k), self.local(v) if isinstance(v, tuple) else v) for k, v in rows])
            self.chart.pack_forget()
            if title == SCENES[13][0] and self.error_values:
                self.chart.pack(fill="x", before=self.table, pady=(0, 6))
                self.chart.delete("all")
                self.chart.create_text(12, 14, anchor="w", text=self.local(("平均每周预测误差（本）", "Mean absolute error in books per week")))
                scale = 300 / max(*self.error_values, 0.01)
                for y, names, value, color in zip((42, 72), (("四周均值", "Four-week mean"), ("校历岭回归", "Calendar ridge")),
                                                  self.error_values, ("#688187", "#14625f")):
                    self.chart.create_text(12, y, anchor="w", text=self.local(names))
                    end = 145 + scale * value
                    self.chart.create_rectangle(145, y - 7, end, y + 7, fill=color, outline="")
                    self.chart.create_text(end + 10, y, anchor="w", text=f"{value:.2f}")

    def counts(self):
        return tuple(self.db.scalar("SELECT Count(*) FROM " + tbl) for tbl in
                     ("LedgerEvent", "JournalHeader", "StockMove", "[PO] WHERE TriggerMoveID Is Not Null"))

    def view(self, step):
        if step.startswith("R"):
            self.report_name.set(step[1:])
            self.tab.select(self.reports)
            self.refresh()
            return
        if step.startswith("L"):
            self.ledger.set(step[1:])
            self.tab.select(self.trace)
            self.show_ledger()
            return
        db = self.db
        if step == "opening":
            gl = db._gl(self.date())
            rows = [(("银行", "Bank"), gl["BANK"]), (("笔记本数量", "Notebooks"), db.stock(1, self.date())[0]),
                    (("库存金额", "Inventory value"), gl["INV"]), (("期初资本", "Opening capital"), -gl["EQUITY"])]
        elif step == "draft":
            draft = db.one("SELECT P.POID,P.POStatus,P.PositionAtTrigger,P.TargetQty,L.OrderQty FROM [PO] AS P INNER JOIN POLine AS L ON P.POID=L.POID WHERE P.TriggerMoveID Is Not Null")
            rows = [(("采购草稿编号", "Draft PO number"), draft["POID"]), (("状态", "Status"), draft["POStatus"]),
                    (("触发时库存位置", "Position at trigger"), draft["PositionAtTrigger"]), (("补至数量", "Target"), draft["TargetQty"]),
                    (("建议采购数量", "Proposed quantity"), draft["OrderQty"])]
        elif step == "return":
            self.ledger.set("销售退货")
            self.eventno.set(str(db.scalar("SELECT EventID FROM SaleReturn WHERE ReturnID=1")))
            self.tab.select(self.trace)
            self.show_ledger()
            self.trace_event()
            # NotebookTabChanged refreshes the index and clears its lower pane.
            self.root.after_idle(self.trace_event)
            return
        elif step == "close":
            report = check_september(db)
            rows = [((k, en), report[k]) for k, en in zip(report, ("Trial balance per side", "Net receivables", "Inventory", "Profit", "Total assets", "Bank"))]
        elif step == "samples":
            valid, calendar, week, _, _ = db._training(1, self.date())
            rows = [(("导入的教学样本行", "Imported synthetic rows"), len(calendar)),
                    (("训练用有效历史周", "Usable historical weeks"), len(valid)),
                    (("预测周", "Forecast week"), week.date())]
            for day, data in sorted(calendar.items())[-5:]:
                flags = " / ".join(str(int(bool(data[k]))) for k in ("TermStart","ExamWeek","ClubFair","IsStockout"))
                rows.append(((f"{day:%Y-%m-%d} 销量 | 开学 / 考试 / 招新 / 缺货", f"{day:%Y-%m-%d} units | term / exam / fair / stockout"), f"{data['UnitsSold']}  |  {flags}"))
        elif step == "model":
            model = db.forecast_preview(self.date(), 1)
            metrics = (model["BaselineMAE"], model["ModelMAE"])
            self.error_values = metrics if None not in metrics else None
            labels = [("有效历史周", "Usable weeks", "HistoryWeeks"), ("四周均值 MAE", "Four-week mean MAE", "BaselineMAE"),
                      ("校历岭回归 MAE", "Calendar ridge MAE", "ModelMAE"), ("预测本数 / 周", "Forecast books per week", "ForecastUnits"),
                      ("安全库存", "Safety stock", "SafetyStock"), ("再订货点", "Reorder point", "ReorderPoint")]
            rows = [(("入选模型", "Selected model"), model["ModelName"])]
            for zh, en, key in labels:
                val = model[key]
                rows.append(((zh, en), round(val, 2) if isinstance(val, float) else val))
        elif step == "policy":
            rows = []
            for date in ("2026-09-30", "2026-10-01"):
                policy = db.forecast_report(date)[1][0]
                rows.append(((f"{date} 安全库存 / 订货点 / 目标", f"{date} safety stock / reorder / target"), " / ".join(map(str, policy[-3:]))))
        elif step == "variance":
            rows = []
            for bill in db.all("SELECT VendorRef,BillStatus FROM Bill ORDER BY BillID"):
                rows.append(((bill["VendorRef"], bill["VendorRef"]), bill["BillStatus"]))
            rows.append((("已过账采购价格差异", "Posted purchase price variance"), db._gl(self.date())["PPV"]))
        elif step in ("first", "retry"):
            counts = self.counts()
            if step == "first":
                self.first_counts, self.first_id = counts, self.last_result
            elif (counts, self.last_result) != (self.first_counts, self.first_id):
                raise ValueError("重复请求改变了账套 / Duplicate submission changed the ledger")
            names = [("事件数", "Events"), ("凭证数", "Journals"), ("库存流水数", "Stock movements"), ("补货草稿数", "Reorder drafts")]
            rows = [(("交货请求编号", "Dispatch request key"), "CLASSROOM-10")]
            for name, old, new in zip(names + [("销售单号", "Sale ID")], (*self.first_counts, self.first_id), (*counts, self.last_result)):
                rows.append((name, f"{old}   →   {new}" if step == "retry" else new))
        else:
            raise ValueError(step)
        self.show_table(SCENES[self.index][0], rows)


def main():
    root = tk.Tk()
    try:
        with session_directory() as folder:
            Stage(root, folder)
            root.mainloop()
    except Exception as error:
        messagebox.showerror("课堂展演 / Classroom walkthrough", str(error))
        raise


if __name__ == "__main__":
    main()




