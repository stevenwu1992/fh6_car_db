"""FH6 数据更新工具（桌面端）

用法：python tools/updater/app.py
"""

from __future__ import annotations

import queue
import sys
import threading
import traceback
import webbrowser
from datetime import datetime
from pathlib import Path
from tkinter import BOTH, END, LEFT, RIGHT, X, Y, StringVar, Tk, Toplevel, filedialog, messagebox
from tkinter import ttk

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import core  # noqa: E402

FONT = ("Microsoft YaHei UI", 9)
MONO = ("Consolas", 9)


class App:
    def __init__(self, root: Tk) -> None:
        self.root = root
        self.q: queue.Queue = queue.Queue()
        self.diff = None
        root.title("FH6 车辆数据库 · 更新工具")
        root.geometry("1080x760")
        root.minsize(920, 640)

        style = ttk.Style()
        try:
            style.theme_use("vista")
        except Exception:
            pass
        style.configure(".", font=FONT)
        style.configure("Treeview", rowheight=24, font=FONT)
        style.configure("Treeview.Heading", font=("Microsoft YaHei UI", 9, "bold"))
        style.configure("Title.TLabel", font=("Microsoft YaHei UI", 15, "bold"))
        style.configure("Sub.TLabel", foreground="#666")
        style.configure("Go.TButton", font=("Microsoft YaHei UI", 10, "bold"))

        self.old_db = StringVar()
        self.new_db = StringVar()
        self.thumbs = StringVar()
        self.map_dir = StringVar(value=str(core.MAP_DEFAULT))
        self.version = StringVar(value="")
        self.db_time = StringVar(value=datetime.now().strftime("%Y-%m-%d %H:%M"))
        self.status = StringVar(value="")

        self._build_header()
        self.nb = ttk.Notebook(root)
        self.nb.pack(fill=BOTH, expand=True, padx=12, pady=(0, 10))
        self._build_update_tab()
        self._build_backup_tab()
        self._refresh_stats()
        self._refresh_backups()
        self.root.after(120, self._drain)

    # ------------------------------------------------------------------ UI
    def _build_header(self) -> None:
        bar = ttk.Frame(self.root, padding=(14, 12, 14, 8))
        bar.pack(fill=X)
        ttk.Label(bar, text="FH6 车辆数据库 · 更新工具", style="Title.TLabel").pack(side=LEFT)
        self.lbl_stats = ttk.Label(bar, text="", style="Sub.TLabel")
        self.lbl_stats.pack(side=RIGHT)

    def _row_file(self, parent, label, var, kind) -> None:
        row = ttk.Frame(parent)
        row.pack(fill=X, pady=3)
        ttk.Label(row, text=label, width=12, anchor="w").pack(side=LEFT)
        ttk.Entry(row, textvariable=var).pack(side=LEFT, fill=X, expand=True, padx=(0, 8))
        ttk.Button(row, text="浏览…", width=8,
                   command=lambda: self._pick(var, kind)).pack(side=LEFT)

    def _pick(self, var: StringVar, kind: str) -> None:
        if kind == "file":
            p = filedialog.askopenfilename(title="选择 SQLite 数据库",
                                           filetypes=[("SQLite", "*.sqlite"), ("所有文件", "*.*")])
        else:
            p = filedialog.askdirectory(title="选择缩略图目录")
        if p:
            var.set(p)

    def _build_update_tab(self) -> None:
        tab = ttk.Frame(self.nb, padding=12)
        self.nb.add(tab, text="  数据更新  ")

        box = ttk.LabelFrame(tab, text=" 文件与发布信息 ", padding=10)
        box.pack(fill=X)
        self._row_file(box, "旧数据库", self.old_db, "file")
        self._row_file(box, "新数据库", self.new_db, "file")
        self._row_file(box, "缩略图目录", self.thumbs, "dir")
        self._row_file(box, "地图数据目录", self.map_dir, "dir")

        meta = ttk.Frame(box)
        meta.pack(fill=X, pady=(6, 0))
        ttk.Label(meta, text="游戏版本号", width=12, anchor="w").pack(side=LEFT)
        ttk.Entry(meta, textvariable=self.version, width=26).pack(side=LEFT)
        ttk.Label(meta, text="   数据库更新时间", width=15, anchor="w").pack(side=LEFT)
        ttk.Entry(meta, textvariable=self.db_time, width=22).pack(side=LEFT)
        ttk.Label(meta, text="  例：2026-12-01 03:00", style="Sub.TLabel").pack(side=LEFT)

        acts = ttk.Frame(tab)
        acts.pack(fill=X, pady=8)
        self.btn_scan = ttk.Button(acts, text="① 扫描比对", command=self.on_scan)
        self.btn_scan.pack(side=LEFT)
        self.btn_apply = ttk.Button(acts, text="② 执行更新并重建页面", style="Go.TButton",
                                    command=self.on_apply, state="disabled")
        self.btn_apply.pack(side=LEFT, padx=8)
        ttk.Button(acts, text="仅同步地图", command=self.on_map_only).pack(side=LEFT, padx=(0, 6))
        ttk.Button(acts, text="打开网站首页", command=self.open_site).pack(side=LEFT)
        ttk.Button(acts, text="打开输出目录", command=lambda: self._open(core.OUT)).pack(side=LEFT, padx=6)
        self.lbl_scan = ttk.Label(acts, text="", style="Sub.TLabel")
        self.lbl_scan.pack(side=LEFT, padx=10)

        self.res = ttk.Notebook(tab)
        self.res.pack(fill=BOTH, expand=True)
        self.tree_new = self._tree(self.res, "新增车辆",
                                   [("id", "ID", 60), ("year", "年份", 60), ("brand", "品牌", 110),
                                    ("name", "完整车名", 300), ("cls", "等级", 55), ("pi", "PI", 55)],
                                   [60, 60, 110, 300, 55, 55])
        self.res.add(self.tree_new.master, text=" 新增车辆 ")
        self.tree_chg = self._tree(self.res, "数据变动",
                                   [("car", "车辆", 220), ("field", "字段", 140),
                                    ("old", "旧值", 140), ("new", "新值", 140), ("delta", "变化", 80)],
                                   [220, 140, 140, 140, 80])
        self.res.add(self.tree_chg.master, text=" 已有车辆数据变动 ")
        self.tree_tab = self._tree(self.res, "其他表",
                                   [("t", "数据表", 280), ("old", "旧行数", 80), ("new", "新行数", 80),
                                    ("add", "新增", 70), ("chg", "修改", 70)],
                                   [280, 80, 80, 70, 70])
        self.res.add(self.tree_tab.master, text=" 其他数据表 ")
        self.tree_acq = self._tree(self.res, "获取方式",
                                   [("id", "ID", 60), ("name", "车辆", 260),
                                    ("acq", "获取方式", 170), ("sea", "赛季", 70),
                                    ("src", "推断依据", 180)],
                                   [60, 260, 170, 70, 180])
        self.tree_acq._parent_frame.configure(takefocus=True)
        self.res.add(self.tree_acq.master, text=" 获取方式 / 赛季 ")
        self.tree_acq.bind("<Double-1>", lambda e: self._edit_acq())
        self.tree_rows = self._tree(self.res, "逐车数据",
                                    [("car", "车辆", 230), ("t", "数据表", 190),
                                     ("key", "行键", 110), ("op", "操作", 60),
                                     ("chg", "数据变化", 360)],
                                    [230, 190, 110, 60, 360])
        self.res.add(self.tree_rows.master, text=" 旧车数据变化 ")

        logbox = ttk.LabelFrame(tab, text=" 日志 ", padding=6)
        logbox.pack(fill=BOTH, expand=False, pady=(8, 0))
        self.log = ttk.Treeview  # 占位避免误用
        from tkinter import Text
        self.txt = Text(logbox, height=7, font=MONO, wrap="none", background="#111114",
                        foreground="#e9e9ee", insertbackground="#e9e9ee")
        self.txt.pack(fill=BOTH, expand=True)
        self.txt.configure(state="disabled")

    def _tree(self, parent, name, cols, widths):
        frame = ttk.Frame(parent)
        tv = ttk.Treeview(frame, columns=[c[0] for c in cols], show="headings", height=8)
        for (key, title, _w), width in zip(cols, widths):
            tv.heading(key, text=title)
            tv.column(key, width=width, anchor="w", stretch=(key in ("name", "car", "t")))
        sb = ttk.Scrollbar(frame, orient="vertical", command=tv.yview)
        tv.configure(yscrollcommand=sb.set)
        tv.pack(side=LEFT, fill=BOTH, expand=True)
        sb.pack(side=RIGHT, fill=Y)
        tv._parent_frame = frame
        return tv

    def _build_backup_tab(self) -> None:
        tab = ttk.Frame(self.nb, padding=12)
        self.nb.add(tab, text="  备份与回滚  ")
        tip = ("每次执行更新前会自动备份（保留最近 3 个版本）。回滚会恢复页面、站点数据库、"
               "构建脚本与更新记录，并清理之后新增的缩略图。")
        ttk.Label(tab, text=tip, style="Sub.TLabel", wraplength=980).pack(fill=X, pady=(0, 8))

        bar = ttk.Frame(tab)
        bar.pack(fill=X, pady=(0, 8))
        ttk.Button(bar, text="立即备份", command=self.on_backup).pack(side=LEFT)
        ttk.Button(bar, text="刷新列表", command=self._refresh_backups).pack(side=LEFT, padx=6)
        self.btn_rollback = ttk.Button(bar, text="回滚到选中版本", command=self.on_rollback, state="disabled")
        self.btn_rollback.pack(side=LEFT, padx=6)

        self.tree_bk = ttk.Treeview(tab, columns=("name", "created", "version", "cars", "size"),
                                    show="headings", height=8)
        for key, title, w in (("name", "备份文件", 260), ("created", "备份时间", 160),
                              ("version", "游戏版本", 140), ("cars", "车辆数", 80), ("size", "大小", 100)):
            self.tree_bk.heading(key, text=title)
            self.tree_bk.column(key, width=w, anchor="w")
        self.tree_bk.pack(fill=BOTH, expand=True)
        self.tree_bk.bind("<<TreeviewSelect>>", lambda e: self.btn_rollback.configure(
            state="normal" if self.tree_bk.selection() else "disabled"))

    # --------------------------------------------------------------- utils
    def _stat(self) -> None:
        s = core.site_stats()
        self.lbl_stats.configure(text=f"当前站点：{s['cars']} 台车 · 版本 {s['version'] or '—'} · 数据 {s['updated'] or '—'}")

    def _refresh_stats(self) -> None:
        self._stat()

    def _refresh_backups(self) -> None:
        self.tree_bk.delete(*self.tree_bk.get_children())
        for b in core.list_backups():
            self.tree_bk.insert("", END, iid=b["path"], values=(
                b["name"], b["created"] or "—", b["version"] or "—",
                b["cars"] or "—", f"{b['size'] / 1024 / 1024:.1f} MB"))
        self.btn_rollback.configure(state="disabled")

    def logln(self, msg: str) -> None:
        self.txt.configure(state="normal")
        self.txt.insert(END, msg + "\n")
        self.txt.see(END)
        self.txt.configure(state="disabled")

    def _open(self, p: Path) -> None:
        import os
        os.startfile(str(p))  # noqa: S606  Windows 资源管理器

    def open_site(self) -> None:
        webbrowser.open((core.OUT / "zh-hans.html").as_uri())

    def _drain(self) -> None:
        try:
            while True:
                kind, payload = self.q.get_nowait()
                if kind == "log":
                    self.logln(payload)
                elif kind == "scan_done":
                    self._fill_scan(payload)
                elif kind == "apply_done":
                    self._apply_done(payload)
                elif kind == "error":
                    self._busy(False)
                    messagebox.showerror("出错了", payload)
                    self.logln("✗ " + payload.splitlines()[0])
        except queue.Empty:
            pass
        self.root.after(120, self._drain)

    def _busy(self, flag: bool) -> None:
        self.btn_scan.configure(state="disabled" if flag else "normal")
        self.btn_apply.configure(state="disabled" if (flag or not self.diff) else "normal")

    def _thread(self, fn) -> None:
        def run():
            try:
                fn()
            except Exception:
                self.q.put(("error", traceback.format_exc(limit=3)))
        threading.Thread(target=run, daemon=True).start()

    # --------------------------------------------------------------- scan
    def on_scan(self) -> None:
        old, new = Path(self.old_db.get()), Path(self.new_db.get())
        if not old.exists() or not new.exists():
            messagebox.showwarning("缺少文件", "请先选择旧数据库与新数据库。")
            return
        self.logln(f"扫描 {old.name} → {new.name} …")
        self._busy(True)

        def job():
            self.q.put(("log", "比对中…"))
            d = core.preview_update(old, new)
            self.q.put(("scan_done", d))
        self._thread(job)

    def _fill_scan(self, d) -> None:
        self.diff = d
        self.tree_new.delete(*self.tree_new.get_children())
        for c in d["new_cars"]:
            self.tree_new.insert("", END, values=(c["id"], c["year"], c["brand"], c["name"], c["cls"], c["pi"]))
        self.tree_chg.delete(*self.tree_chg.get_children())
        for c in d["changed_cars"]:
            for ch in c["changes"]:
                delta = "" if ch["delta"] is None else f"{ch['delta']:+g}"
                self.tree_chg.insert("", END, values=(c.get("name") or f"车辆 {c['id']}", ch["cn"],
                                                      ch["old"], ch["new"], delta))
        self.tree_tab.delete(*self.tree_tab.get_children())
        for t in d["tables"]:
            self.tree_tab.insert("", END, values=(t["cn"] or t["t"], t["old"], t["new"],
                                                  t.get("added", "—"), t.get("changed", "—")))
        self.tree_rows.delete(*self.tree_rows.get_children())
        names = d.get("names") or {}
        shown = 0
        new_ids = set(d.get("new_ids") or [])
        for cid, rows in (d.get("car_rows") or {}).items():
            if cid in new_ids:
                continue
            for r in rows:
                if shown >= 3000:
                    break
                if r.get("op") == "changed":
                    chg = "；".join(f'{x["cn"]} {x["old"]}→{x["new"]}' for x in r.get("changes") or [])
                else:
                    chg = ("新增 " if r.get("op") == "added" else "删除 ") + "；".join(
                        f'{x["cn"]}={x["v"]}' for x in r.get("fields") or [] if x.get("v") not in (0, 0.0, "", None))[:240]
                self.tree_rows.insert("", END, values=(
                    names.get(cid, f"车辆 {cid}"), r.get("cn") or r.get("t"),
                    r.get("key"), {"added": "新增", "removed": "删除", "changed": "修改"}.get(r.get("op"), ""),
                    chg[:240]))
                shown += 1
            if shown >= 3000:
                break
        self.acq_map = {c["id"]: {"acq": c.get("acq", ""), "sea": list(c.get("sea") or []),
                                  "cp": c.get("cp", 0), "src": c.get("src", "")}
                        for c in d["new_cars"]}
        self._paint_acq()
        self.lbl_scan.configure(text=f"新增 {len(d['new_ids'])} 台 · 数据变动 {len(d['changed_cars'])} 台 · "
                                     f"表变化 {len(d['tables'])} 张")
        self.logln(f"✓ 新增 {len(d['new_ids'])} 台，数据变动 {len(d['changed_cars'])} 台，"
                   f"其他表变化 {len(d['tables'])} 张")
        self._busy(False)
        self.btn_apply.configure(state="normal")

    def _paint_acq(self) -> None:
        self.tree_acq.delete(*self.tree_acq.get_children())
        for cid, rec in getattr(self, "acq_map", {}).items():
            name = next((c["name"] for c in self.diff["new_cars"] if c["id"] == cid), "")
            sea = "/".join(str(x) for x in rec.get("sea") or []) or "—"
            self.tree_acq.insert("", END, iid=str(cid),
                                 values=(cid, name, rec.get("acq") or "—", sea, rec.get("src") or ""))

    def _edit_acq(self) -> None:
        sel = self.tree_acq.selection()
        if not sel:
            return
        cid = int(sel[0])
        rec = self.acq_map.get(cid, {})
        win = Toplevel(self.root)
        win.title("修改获取方式")
        win.transient(self.root)
        win.resizable(False, False)
        frm = ttk.Frame(win, padding=14)
        frm.pack(fill=BOTH, expand=True)
        ttk.Label(frm, text="获取方式").grid(row=0, column=0, sticky="w", pady=4)
        acq = StringVar(value=rec.get("acq") or "Autoshow / Wheelspin")
        cb = ttk.Combobox(frm, textvariable=acq, width=30, values=(
            "Car Pass", "Autoshow / Wheelspin", "Autoshow", "Wheelspin",
            "车房宝物", "赛季赛奖励", "通用"))
        cb.grid(row=0, column=1, sticky="w", pady=4)
        ttk.Label(frm, text="赛季号").grid(row=1, column=0, sticky="w", pady=4)
        season = StringVar(value="/".join(str(x) for x in (rec.get("sea") or [1])))
        ttk.Entry(frm, textvariable=season, width=12).grid(row=1, column=1, sticky="w", pady=4)
        ttk.Label(frm, text="多个赛季用 / 分隔，例如 7/8", style="Sub.TLabel").grid(
            row=2, column=1, sticky="w")

        def save() -> None:
            try:
                seas = [int(x) for x in season.get().replace("，", "/").split("/") if x.strip()]
            except ValueError:
                messagebox.showwarning("赛季格式", "赛季号需为数字，多个用 / 分隔。", parent=win)
                return
            self.acq_map[cid] = {"acq": acq.get().strip(), "sea": seas,
                                 "cp": 1 if "car pass" in acq.get().lower() else 0,
                                 "src": "手工调整"}
            self._paint_acq()
            win.destroy()

        bar = ttk.Frame(frm)
        bar.grid(row=3, column=0, columnspan=2, sticky="e", pady=(10, 0))
        ttk.Button(bar, text="确定", command=save).pack(side=LEFT, padx=4)
        ttk.Button(bar, text="取消", command=win.destroy).pack(side=LEFT)
        win.grab_set()

    # -------------------------------------------------------------- apply
    def on_apply(self) -> None:
        if not self.diff:
            messagebox.showinfo("先比对", "请先点「扫描比对」确认改动。")
            return
        version = self.version.get().strip()
        db_time = self.db_time.get().strip()
        if not version or not db_time:
            messagebox.showwarning("发布信息", "请填写游戏版本号与数据库更新时间，用于网站标注。")
            return
        d = self.diff
        if not messagebox.askyesno("确认更新", (
                f"将执行：\n\n"
                f"· 备份当前网站（保留 3 版）\n"
                f"· 用新库替换站点数据（保留字典）\n"
                f"· 新增 {len(d['new_ids'])} 台车、导入 {len(d['new_ids'])} 张缩略图\n"
                f"· 写入更新记录：{version} / {db_time}\n"
                f"· 重建本地页面（不会发布到线上）\n\n继续？")):
            return
        self._busy(True)
        self.nb.select(0)

        def job():
            res = core.apply_update(Path(self.old_db.get()), Path(self.new_db.get()),
                                    Path(self.thumbs.get()) if self.thumbs.get().strip() else None,
                                    version, db_time, log=lambda m: self.q.put(("log", m)),
                                    acq=getattr(self, "acq_map", None),
                                    map_dir=Path(self.map_dir.get()) if self.map_dir.get().strip() else None)
            self.q.put(("apply_done", res))
        self._thread(job)

    def _apply_done(self, res) -> None:
        self._busy(False)
        self._refresh_stats()
        self._refresh_backups()
        e = res["entry"]
        self.logln(f"✓ 完成：{e['version']} · 新增 {len(e['new_cars'])} 台 · 重建页面成功")
        messagebox.showinfo("更新完成", (
            f"版本：{e['version']}\n数据库时间：{e['db_time']}\n"
            f"车辆：{e['cars_before']} → {e['cars_after']}（新增 {len(e['new_cars'])} 台）\n"
            f"缩略图：{e['thumbs']} 张\n\n"
            "页面已重建为本地版本，线上未发布。"))

    # ------------------------------------------------------------- backup
    def on_backup(self) -> None:
        def job():
            core.make_backup(version=self.version.get().strip(),
                             log=lambda m: self.q.put(("log", m)))
            self.q.put(("log", "✓ 备份完成"))
        self._thread(job)
        self.root.after(800, self._refresh_backups)

    def on_map_only(self) -> None:
        if not messagebox.askyesno("同步地图", "将备份当前网站，同步最新点位与底图并重建页面（不改车辆数据库）。继续？"):
            return
        self._busy(True)

        def job():
            core.apply_map_only(Path(self.map_dir.get()) if self.map_dir.get().strip() else None,
                                log=lambda m: self.q.put(("log", m)))
            self.q.put(("apply_done", {"entry": {"version": "仅地图更新", "db_time": "—",
                                                 "cars_before": "-", "cars_after": "-",
                                                 "new_cars": [], "thumbs": 0}}))
        self._thread(job)

    def on_rollback(self) -> None:
        sel = self.tree_bk.selection()
        if not sel:
            return
        if not messagebox.askyesno("确认回滚", "将用该备份覆盖当前页面、数据库与构建脚本，并重建页面。继续？"):
            return
        self._busy(True)

        def job():
            core.rollback(Path(sel[0]), log=lambda m: self.q.put(("log", m)))
            self.q.put(("apply_done", {"entry": {"version": "回滚", "db_time": "—",
                                                 "cars_before": "-", "cars_after": "-",
                                                 "new_cars": [], "thumbs": 0}}))
        self._thread(job)


def _write_crash(text: str) -> None:
    try:
        (HERE / "启动错误.log").write_text(text, encoding="utf-8")
    except Exception:
        pass


def main() -> None:
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)  # type: ignore[attr-defined]
    except Exception:
        pass
    root = Tk()
    App(root)

    def report(exc_type, exc, tb) -> None:
        text = "".join(traceback.format_exception(exc_type, exc, tb))
        _write_crash(text)
        try:
            messagebox.showerror("运行出错", text[-1800:])
        except Exception:
            pass

    root.report_callback_exception = report
    # 自检：启动后自动退出，供启动脚本/CI 验证环境是否可用
    import os
    if os.environ.get("FH6_UI_SELFTEST") == "1":
        root.after(900, root.destroy)
    root.mainloop()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        import traceback as _tb
        text = _tb.format_exc()
        _write_crash(text)
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(0, text[-1800:], "FH6 更新工具启动失败", 0x10)
        except Exception:
            pass
        raise
