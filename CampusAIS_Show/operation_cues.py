"""Paint the actual operated control and its caption without moving keyboard focus."""
from tkinter import TclError, ttk


PALETTE = {
    # Short action names, foreground on the badge, and a light field background.
    "switch": (("切换", "SWITCH"), "#164c91", "#d9eaff"),
    "input": (("输入", "TYPE"), "#774a00", "#ffdf82"),
    "click": (("点击", "CLICK"), "#663293", "#e9d7ff"),
    "result": (("结果", "RESULT"), "#15593f", "#c7efda"),
    "held": (("挂起", "HELD"), "#8d4415", "#ffdfbc"),
}


class OperationCues:
    def __init__(self, app):
        self.app = app
        self.style = ttk.Style(app.root)
        self.base = self.manual = self.timer = None
        self.original = {}
        self.styles = set()
        for event in ("<ButtonPress-1>", "<KeyRelease>", "<<ComboboxSelected>>", "<<Paste>>"):
            app.root.bind(event, self.on_input, add="+")

    def mark(self, widget, kind, caption):
        self.base = (widget, kind, caption)
        self.render()

    def clear(self):
        self.base = self.manual = None
        if self.timer is not None:
            self.app.root.after_cancel(self.timer)
            self.timer = None
        self.render()

    def finish_step(self):
        self.base = None
        self.render()

    def render(self):
        # Manual feedback can temporarily cover a paused scripted step. Removing
        # it restores that step, even when both refer to the same control.
        targets = {}
        for cue in (self.base, self.manual):
            if cue and cue[0] is not None and cue[0].winfo_exists():
                targets[cue[0]] = cue[1]
        for widget in list(self.original):
            if widget not in targets:
                original = self.original.pop(widget)
                if widget.winfo_exists():
                    widget.configure(style=original)
        for widget, kind in targets.items():
            original = self.original.setdefault(widget, str(widget.cget("style")))
            name = f"Show{kind}.{original or widget.winfo_class()}"
            if name not in self.styles:
                self.configure_style(name, widget.winfo_class(), kind)
                self.styles.add(name)
            widget.configure(style=name)
        cue = self.manual or self.base
        label = self.app.notice
        prefix = self.app.local(("已暂停  ·  ", "Paused  ·  ")) if self.app.paused else ""
        if cue:
            _, kind, caption = cue
            words, dark, _ = PALETTE[kind]
            label.configure(background=dark, foreground="white",
                            text=prefix + self.app.local(words) + "   |   " + self.app.local(caption))
        else:
            label.configure(background="#e4ecea", foreground="#203638",
                            text=prefix + self.app.local(self.app.note))

    def configure_style(self, name, cls, kind):
        _, dark, light = PALETTE[kind]
        settings = dict(background=light, foreground="#15282b", bordercolor=dark,
                        lightcolor=dark, darkcolor=dark)
        if cls == "TNotebook":
            self.style.map(name + ".Tab", background=[("selected", dark)], foreground=[("selected", "white")])
        elif cls == "Treeview":
            self.style.configure(name, bordercolor=dark)
            self.style.map(name, background=[("selected", dark)], foreground=[("selected", "white")])
        elif cls in ("TEntry", "TCombobox"):
            self.style.configure(name, **settings, fieldbackground=light)
            self.style.map(name, fieldbackground=[("readonly", light), ("!disabled", light)],
                           foreground=[("readonly", "#15282b")], bordercolor=[("!disabled", dark)])
        else:
            self.style.configure(name, **settings, relief="sunken" if cls == "TButton" else "solid")
            self.style.map(name, background=[("disabled", dark), ("!disabled", dark)],
                           foreground=[("disabled", "white"), ("!disabled", "white")])

    def release_manual(self):
        self.manual = self.timer = None
        self.render()

    def on_input(self, event):
        w = event.widget
        if not isinstance(w, ttk.Widget) or w.instate(["disabled"]):
            return
        kind = None
        if isinstance(w, ttk.Combobox):
            kind, detail = "switch", w.get()
        elif isinstance(w, ttk.Entry):
            kind = "input"
            label = self.app.tr(getattr(w, "field_label", "业务 / 截止日期" if w is self.app.date_box else "追溯事件号"))
            detail = f"{label}   {w.get()}"
        elif isinstance(w, ttk.Button) and getattr(event, "keysym", "??") in ("??", "space", "Return"):
            kind, detail = "click", str(w.cget("text"))
        elif isinstance(w, ttk.Notebook):
            try:
                tab = w.index(f"@{event.x},{event.y}") if event.x >= 0 else w.index("current")
            except TclError:
                return
            kind, detail = "switch", w.tab(tab, "text")
        elif isinstance(w, ttk.Treeview):
            row = w.identify_row(event.y) if event.y >= 0 else w.focus()
            if row:
                detail = w.item(row, "text") or " · ".join(map(str, w.item(row, "values")[:2]))
                kind = "switch"
        if kind:
            if self.timer is not None:
                self.app.root.after_cancel(self.timer)
            self.manual = (w, kind, (detail, detail))
            self.render()
            self.timer = self.app.root.after(650, self.release_manual)
