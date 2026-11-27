"""Exercise the actual Tk controls and the Access ledger in a disposable session."""
from decimal import Decimal
import time
import tkinter as tk
from show import Stage, session_directory


def check_visual_steps(app):
    # Advance the Tk timer one beat at a time to catch states too brief to inspect
    # after the full walkthrough: an intermediate digit and a pre-commit click.
    toolbar_button = app.buttons[0][0]
    toolbar_button.event_generate("<ButtonPress-1>", x=3, y=3)
    assert app.cues.manual[:2] == (toolbar_button, "click")
    app.directory.event_generate("<<ComboboxSelected>>")
    assert app.cues.manual[:2] == (app.directory, "switch")
    app.cues.clear()
    toolbar_button.state(["!pressed"])
    app.directory.current(1)
    app.jump()
    seen = []
    timer_panel = app.buttons[2][0]
    while app.playback is not None:
        cue = app.cues.base
        if cue:
            widget, kind, caption = cue
            assert widget.winfo_exists() and str(widget.cget("style")).startswith("Show" + kind)
            assert app.local(caption) in app.notice.cget("text")
            if kind == "input" and widget.field_label == "数量":
                seen.append(widget.get())
                if widget.get() == "2":
                    timer_panel.invoke()
                    assert app.paused and app.job is None
                    app.set_language("en", remember=False)
                    assert "Paused" in app.notice.cget("text") and widget.get() == "2"
                    app.set_language("zh", remember=False)
                    timer_panel.invoke()
                    continue
            if kind == "click" and widget is app.entry.submit_button and app.entry.method == "create_po":
                assert app.db.scalar("SELECT Count(*) FROM [PO]") == 0
                seen.append("submit")
            if kind == "result" and widget is app.entry.result_label and app.entry.method == "create_po":
                assert app.db.scalar("SELECT Count(*) FROM [PO]") == 1
                seen.append("saved")
        app.cancel_timer()
        app.tick()
    assert seen.index("2") < seen.index("20") < seen.index("submit") < seen.index("saved")
    assert not app.cues.original and not app.failed
    app.directory.current(0)
    app.jump()
    finish(app)


def finish(stage):
    deadline = time.monotonic() + 100
    while stage.playback is not None:
        stage.root.update()
        if time.monotonic() > deadline:
            raise AssertionError(("Timeout", stage.index, stage.note))
        time.sleep(.001)
    assert stage.note[1].startswith("Scene complete"), (stage.index + 1, stage.note)


def main():
    with session_directory() as folder:
        root = tk.Tk()
        root.withdraw()
        app = Stage(root, folder)
        app.open_screen("zh")
        app.open_screen("en")
        for win, *_ in app.screens.values():
            win.withdraw()
        app.delay = 2
        try:
            for _ in range(1500):
                app.step_button.invoke()
                root.update()
                assert app.job is None and not app.failed, app.note
                if app.index == 17 and app.playback is None:
                    break
            assert app.index == 17 and app.playback is None and app.step_button.instate(["disabled"])
            print("PASS all 18 scenes by individual clicks without a playback timer")
            app.manual_steps = False
            app.directory.current(0)
            app.jump()
            finish(app)
            check_visual_steps(app)
            print("PASS incremental typing, localized pause, target styles and single real submission")
            for i in range(1,18):
                app.buttons[0][0].invoke()
                if i == 1:
                    app.buttons[2][0].invoke()
                    assert app.paused and app.job is None
                    app.set_language("en", remember=False)
                    app.buttons[2][0].invoke()
                finish(app)
                db = app.db
                if i == 3:
                    assert db.scalar("SELECT BillStatus FROM Bill") == "Held"
                if i == 6:
                    assert app.counts()[-1] == 1 and db.stock(1, app.date())[0] == 22
                if i == 8:
                    assert len(app.detail.cols) == 4 and len(app.detail.rows) >= 3
                if i == 12:
                    assert db.scalar("SELECT Count(*) FROM DemandWeek") == 122
                if i == 13:
                    m = db.forecast_preview(app.date(), 1)
                    assert (m["HistoryWeeks"], round(m["BaselineMAE"], 2), round(m["ModelMAE"], 2), round(m["ForecastUnits"], 2)) == (121, 2.88, 1.11, 10.55)
                    assert len(app.chart.find_all()) == 7
                if i == 14:
                    for date, factors in [("2026-09-30", (6, 26, 36)), ("2026-10-01", (5, 26, 37))]:
                        assert tuple(db.forecast_report(date)[1][0][-3:]) == factors
                if i == 15:
                    assert [r["BillStatus"] for r in db.all("SELECT BillStatus FROM Bill ORDER BY BillID")] == ["Held", "Posted"]
                    assert db._gl(app.date())["PPV"] == Decimal("4.4")
                if i == 16:
                    assert db.scalar("SELECT Count(*) FROM AuditCase WHERE RuleCode='SPLIT'") == 1
                print("PASS scene", i + 1, flush=True)
            app.set_language("zh", remember=False)
            for i in (13, 6):
                app.directory.current(i)
                app.buttons[3][0].invoke()
                finish(app)
                assert app.index == i
            app.directory.current(15)
            app.jump()
            finish(app)
            app.auto()
            limit = time.monotonic() + 60
            while app.continuous:
                root.update()
                if time.monotonic() > limit:
                    raise AssertionError("Autoplay timed out")
                time.sleep(.002)
            assert app.index == 17 and app.first_counts == app.counts()
            assert app.playback is None and not app.failed
        finally:
            app.close()
    print("PASS bilingual, pause/resume, jump/replay, isolated branches and duplicate dispatch")


if __name__ == "__main__":
    main()




