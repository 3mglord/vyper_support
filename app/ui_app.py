import sqlite3
import tkinter as tk
from datetime import datetime, timezone
from pathlib import Path
from tkinter import messagebox, ttk

from log_collector import DB_PATH, fetch_linux_events, fetch_windows_events, init_db, save_events
import platform


class FieldDiagnosticsApp:
    def __init__(self, root: tk.Tk, db_path: Path = DB_PATH):
        self.root = root
        self.db_path = db_path
        init_db(self.db_path)

        self.root.title("Vyper Field Diagnostics — Offline Toolkit")
        self.root.geometry("1100x680")

        self._build_ui()
        self.load_events()

    def _build_ui(self) -> None:
        # Top control bar
        top = ttk.Frame(self.root, padding=8)
        top.pack(fill=tk.X)

        ttk.Label(top, text="Scan Mode:").pack(side=tk.LEFT, padx=(0, 4))
        self.mode_var = tk.StringVar(value="errors")
        ttk.Combobox(
            top, textvariable=self.mode_var, values=["errors", "logins"], width=10, state="readonly"
        ).pack(side=tk.LEFT, padx=(0, 10))

        ttk.Label(top, text="Hours Back (0=All):").pack(side=tk.LEFT, padx=(0, 4))
        self.hours_var = tk.StringVar(value="48")
        ttk.Entry(top, textvariable=self.hours_var, width=6).pack(side=tk.LEFT, padx=(0, 10))

        ttk.Button(top, text="Run Scan", command=self.run_scan).pack(side=tk.LEFT, padx=(0, 16))

        ttk.Label(top, text="Search:").pack(side=tk.LEFT, padx=(0, 4))
        self.search_var = tk.StringVar()
        self.search_var.trace_add("write", lambda *_: self.load_events())
        ttk.Entry(top, textvariable=self.search_var, width=28).pack(side=tk.LEFT, padx=(0, 10))

        ttk.Button(top, text="+ Add Fix", command=self.open_add_fix_dialog).pack(side=tk.RIGHT)

        # Events table
        mid = ttk.Frame(self.root, padding=(8, 0, 8, 8))
        mid.pack(fill=tk.BOTH, expand=True)

        cols = ("time", "log", "level", "event_id", "provider", "message")
        self.tree = ttk.Treeview(mid, columns=cols, show="headings", height=16)
        for col, width, label in [
            ("time", 160, "Time (UTC)"),
            ("log", 95, "Log"),
            ("level", 85, "Level"),
            ("event_id", 75, "Event ID"),
            ("provider", 160, "Provider"),
            ("message", 480, "Message"),
        ]:
            self.tree.heading(col, text=label)
            self.tree.column(col, width=width, anchor=tk.W)

        yscroll = ttk.Scrollbar(mid, orient=tk.VERTICAL, command=self.tree.yview)
        self.tree.configure(yscrollcommand=yscroll.set)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        yscroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.tree.bind("<<TreeviewSelect>>", self.on_select_event)

        # Bottom detail tabs
        bottom = ttk.Notebook(self.root)
        bottom.pack(fill=tk.BOTH, expand=False, padx=8, pady=(0, 8))

        self.detail_text = tk.Text(bottom, height=9, wrap=tk.WORD)
        self.fix_text = tk.Text(bottom, height=9, wrap=tk.WORD)
        bottom.add(self.detail_text, text="Event Message")
        bottom.add(self.fix_text, text="Known Fixes")

    def run_scan(self) -> None:
        try:
            hours = int(self.hours_var.get().strip() or "0")
        except ValueError:
            messagebox.showerror("Invalid Input", "Hours Back must be a number (0 for all history).")
            return

        mode = self.mode_var.get()
        try:
            if platform.system() == "Windows":
                if mode == "logins":
                    events = fetch_windows_events(hours_back=hours, logs=("Security",), levels=(), event_ids=[4624, 4625])
                else:
                    events = fetch_windows_events(hours_back=hours, logs=("System", "Application"), levels=(1, 2))
            else:
                events = fetch_linux_events(hours_back=hours, mode=mode)

            scan_id, inserted = save_events(self.db_path, events, hours_back=hours, filter_desc=f"gui:{mode}")
            messagebox.showinfo("Scan Complete", f"Scan #{scan_id}: Found {len(events)}, inserted {inserted} new events.")
            self.load_events()
        except Exception as exc:
            messagebox.showerror("Scan Error", str(exc))

    def load_events(self) -> None:
        for row in self.tree.get_children():
            self.tree.delete(row)

        q = self.search_var.get().strip()
        sql = "SELECT time_created, log_name, level_name, event_id, provider, message FROM events"
        params = []
        if q:
            like = f"%{q}%"
            sql += " WHERE CAST(event_id AS TEXT) LIKE ? OR provider LIKE ? OR message LIKE ? OR log_name LIKE ?"
            params = [like, like, like, like]
        sql += " ORDER BY time_created DESC LIMIT 500"

        with sqlite3.connect(self.db_path) as conn:
            rows = conn.execute(sql, params).fetchall()

        for r in rows:
            short_msg = (r[5] or "").replace("\r", " ").replace("\n", " ")[:180]
            self.tree.insert("", tk.END, values=(r[0], r[1], r[2], r[3], r[4], short_msg))

    def on_select_event(self, _event=None) -> None:
        sel = self.tree.selection()
        if not sel:
            return
        vals = self.tree.item(sel[0], "values")
        time_created, log_name, level_name, event_id, provider, _ = vals

        with sqlite3.connect(self.db_path) as conn:
            row = conn.execute(
                "SELECT message FROM events WHERE time_created=? AND log_name=? AND event_id=? LIMIT 1",
                (time_created, log_name, event_id),
            ).fetchone()
            fixes = conn.execute(
                "SELECT title, fix_steps, added_at FROM solutions WHERE event_id=? OR provider=? ORDER BY id DESC",
                (event_id, provider),
            ).fetchall()

        self.detail_text.delete("1.0", tk.END)
        self.detail_text.insert(tk.END, row[0] if row else "")

        self.fix_text.delete("1.0", tk.END)
        if not fixes:
            self.fix_text.insert(tk.END, "No documented fix yet. Click '+ Add Fix' to add one.")
        else:
            for title, steps, added_at in fixes:
                self.fix_text.insert(tk.END, f"[{added_at}] {title}\n{steps}\n{'-'*50}\n")

    def open_add_fix_dialog(self) -> None:
        sel = self.tree.selection()
        default_eid = ""
        default_prov = ""
        if sel:
            vals = self.tree.item(sel[0], "values")
            default_eid = str(vals[3])
            default_prov = str(vals[4])

        win = tk.Toplevel(self.root)
        win.title("Add Solution")
        win.geometry("460x340")

        ttk.Label(win, text="Event ID:").pack(anchor=tk.W, padx=10, pady=(10, 0))
        eid_var = tk.StringVar(value=default_eid)
        ttk.Entry(win, textvariable=eid_var).pack(fill=tk.X, padx=10)

        ttk.Label(win, text="Provider:").pack(anchor=tk.W, padx=10, pady=(8, 0))
        prov_var = tk.StringVar(value=default_prov)
        ttk.Entry(win, textvariable=prov_var).pack(fill=tk.X, padx=10)

        ttk.Label(win, text="Fix Title:").pack(anchor=tk.W, padx=10, pady=(8, 0))
        title_var = tk.StringVar()
        ttk.Entry(win, textvariable=title_var).pack(fill=tk.X, padx=10)

        ttk.Label(win, text="Fix Steps:").pack(anchor=tk.W, padx=10, pady=(8, 0))
        steps_box = tk.Text(win, height=7)
        steps_box.pack(fill=tk.BOTH, expand=True, padx=10)

        def save() -> None:
            title = title_var.get().strip()
            steps = steps_box.get("1.0", tk.END).strip()
            if not title or not steps:
                messagebox.showwarning("Missing Fields", "Title and Fix Steps are required.")
                return
            try:
                eid = int(eid_var.get().strip()) if eid_var.get().strip() else 0
            except ValueError:
                eid = 0
            with sqlite3.connect(self.db_path) as conn:
                conn.execute(
                    "INSERT INTO solutions (event_id, provider, title, fix_steps, added_at) VALUES (?, ?, ?, ?, ?)",
                    (eid, prov_var.get().strip(), title, steps, datetime.now(timezone.utc).isoformat()),
                )
                conn.commit()
            win.destroy()
            self.on_select_event()

        ttk.Button(win, text="Save Fix", command=save).pack(pady=10)


if __name__ == "__main__":
    root = tk.Tk()
    FieldDiagnosticsApp(root)
    root.mainloop()