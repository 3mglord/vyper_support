import csv
import ctypes
import platform
import re
import sqlite3
import subprocess
import sys
import threading
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

if getattr(sys, "frozen", False):
    BASE_DIR = Path(sys.executable).parent
else:
    BASE_DIR = Path(__file__).parent

DB_PATH = BASE_DIR / "vyper_errors.db"

# Dark theme palette
BG = "#12161f"
PANEL = "#1a202c"
INPUT_BG = "#0f141d"
TEXT = "#e2e8f0"
MUTED = "#94a3b8"
ACCENT = "#38bdf8"
SUCCESS = "#22c55e"
WARNING = "#f59e0b"
DANGER = "#ef4444"
BORDER = "#2d3748"

CATEGORIES_OS = ["ALL", "WIN", "LNX", "NET", "CCTV", "ACS"]
OS_OPTIONS = ["WIN", "LNX", "NET", "CCTV", "ACS"]
HEX_CODE_RE = re.compile(r"\b0x[0-9a-fA-F]{6,8}\b")


def extract_lookup_query(event_id: str | int, description: str) -> str:
    """Return the first normalized hex code (e.g. 0x80072EE7), else the Event ID."""
    match = HEX_CODE_RE.search(description or "")
    if match:
        return "0x" + match.group(0)[2:].upper()
    return str(event_id).strip()


# Interactive symptom decision trees (Fire Alarm held off for later)
TROUBLESHOOT_TREES = {
    "CCTV — Camera shows offline / No video": {
        "start": "q1",
        "nodes": {
            "q1": {
                "question": "Are the PoE / link LEDs on the NVR or switch port lit up?",
                "yes": "q2",
                "no": "fix_cable",
            },
            "q2": {
                "question": "Can you ping the camera's IP address or see it in SADP / ConfigTool / NetWatch?",
                "yes": "q3",
                "no": "fix_subnet",
            },
            "q3": {
                "question": "Does the NVR show 'Username / Password incorrect' or auth error?",
                "yes": "fix_pwd",
                "no": "fix_stream",
            },
            "fix_cable": {
                "solution": "Check physical power & cabling first:\n"
                            "1. Test the cable run with a LAN tester and inspect RJ45 crimps.\n"
                            "2. Swap the camera to a known-working PoE port.\n"
                            "3. For analogue cameras, verify 12V DC voltage under load and BNC/balun connections.",
                "related_code": "NO_VIDEO",
            },
            "fix_subnet": {
                "solution": "Network / IP mismatch:\n"
                            "1. Confirm the camera and NVR are on the same subnet.\n"
                            "2. Check for IP conflicts on the LAN.\n"
                            "3. Reboot the PoE switch or camera and re-scan with your discovery tool.",
                "related_code": "NET_OFF",
            },
            "fix_pwd": {
                "solution": "Authentication mismatch:\n"
                            "1. Update the camera password in NVR Channel Management.\n"
                            "2. If locked out, wait 15–30 min or reboot the camera.\n"
                            "3. Reset via SADP/ConfigTool or hardware reset button if password is unknown.",
                "related_code": "PWD_ERR",
            },
            "fix_stream": {
                "solution": "Stream / Protocol issue:\n"
                            "1. Verify RTSP / ONVIF is enabled on the camera.\n"
                            "2. Check video encoding compatibility (H.264 vs H.265) on the NVR.\n"
                            "3. Reboot the camera and re-add it manually by IP.",
                "related_code": "NET_OFF",
            },
        },
    },
    "Windows — PC won't boot / BSOD crash": {
        "start": "q1",
        "nodes": {
            "q1": {
                "question": "Do you see a Blue Screen (BSOD) stop code like INACCESSIBLE_BOOT_DEVICE?",
                "yes": "q2",
                "no": "fix_power",
            },
            "q2": {
                "question": "Was a BIOS setting changed recently (e.g., AHCI vs RAID/RST) or a drive swapped?",
                "yes": "fix_bios",
                "no": "fix_repair",
            },
            "fix_power": {
                "solution": "No POST / No boot:\n"
                            "1. Perform a hard power reset (unplug power, hold power button 20s).\n"
                            "2. Check if the drive is detected in BIOS/UEFI.\n"
                            "3. Reseat RAM sticks if the screen stays black.",
                "related_code": "0x0000007B",
            },
            "fix_bios": {
                "solution": "Storage mode mismatch:\n"
                            "1. Enter BIOS/UEFI and restore storage mode between AHCI and RAID/RST.\n"
                            "2. Confirm the OS drive is set as the primary boot device.\n"
                            "3. Save and reboot.",
                "related_code": "0x0000007B",
            },
            "fix_repair": {
                "solution": "OS corruption / Driver crash:\n"
                            "1. Boot into Windows Recovery (WinRE) -> Troubleshoot -> Startup Repair.\n"
                            "2. Open Command Prompt in WinRE and run 'sfc /scannow' and 'bootrec /rebuildbcd'.\n"
                            "3. Uninstall the most recent driver or Windows update if it started right after an update.",
                "related_code": "0xC000021A",
            },
        },
    },
    "Networking — No internet / Connection refused": {
        "start": "q1",
        "nodes": {
            "q1": {
                "question": "Can you ping your default gateway (router IP) successfully?",
                "yes": "q2",
                "no": "fix_local",
            },
            "q2": {
                "question": "Can you ping 8.8.8.8 (by IP) even if websites won't open?",
                "yes": "fix_dns",
                "no": "fix_isp",
            },
            "fix_local": {
                "solution": "Local link issue:\n"
                            "1. Check Ethernet cable / Wi-Fi connection and IP config ('ipconfig' or 'ip a').\n"
                            "2. Release/renew IP ('ipconfig /release && ipconfig /renew').\n"
                            "3. Verify you are on the right VLAN/subnet.",
                "related_code": "EHOSTUNREACH",
            },
            "fix_dns": {
                "solution": "DNS resolution failure:\n"
                            "1. Run 'ipconfig /flushdns' on Windows.\n"
                            "2. Temporarily set DNS to 1.1.1.1 or 8.8.8.8 to test.\n"
                            "3. Check proxy/VPN settings and the hosts file.",
                "related_code": "0x80072EE7",
            },
            "fix_isp": {
                "solution": "Upstream / Firewall block:\n"
                            "1. Restart the router/modem or check Starlink/ISP link status.\n"
                            "2. Check firewall/ACL rules blocking outbound traffic.\n"
                            "3. If connecting to a specific port, verify the remote service is listening.",
                "related_code": "10060",
            },
        },
    },
    "Access Control — Maglock or Card issue": {
        "start": "q1",
        "nodes": {
            "q1": {
                "question": "Is the issue with a card being rejected (Access Denied) rather than the door lock itself?",
                "yes": "fix_card",
                "no": "q2",
            },
            "q2": {
                "question": "Is the maglock receiving proper DC voltage at its terminals?",
                "yes": "fix_align",
                "no": "fix_psu",
            },
            "fix_card": {
                "solution": "Card / Permission issue:\n"
                            "1. Verify the card status (Active/Expired) in ZK BioTime / iVMS.\n"
                            "2. Confirm the user's Access Level includes this door and time zone.\n"
                            "3. Re-sync user data to the controller if offline.",
                "related_code": "CARD_DENY",
            },
            "fix_align": {
                "solution": "Mechanical / Sensor alignment:\n"
                            "1. Check armature plate alignment — it should sit flush against the magnet.\n"
                            "2. Adjust door closer tension so the door latches cleanly.\n"
                            "3. Verify the Push-to-Exit button is wired to REX input.",
                "related_code": "DOOR_FORCED",
            },
            "fix_psu": {
                "solution": "Power / Relay fault:\n"
                            "1. Measure DC voltage at the maglock terminals (check for voltage drop on long runs).\n"
                            "2. Verify relay wiring (NC/COM for fail-safe maglocks).\n"
                            "3. Check the access control PSU and backup battery.",
                "related_code": "MAG_WEAK",
            },
        },
    },
}


class VyperSupportGUI:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("Vyper Support System")
        self.root.geometry("1080x680")
        self.root.minsize(880, 560)
        self.root.configure(bg=BG)

        self.conn = sqlite3.connect(DB_PATH)
        self.conn.execute("PRAGMA foreign_keys = ON;")
        self.conn.execute(
            """
            CREATE TABLE IF NOT EXISTS field_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                log_date TEXT NOT NULL,
                site_name TEXT NOT NULL,
                device TEXT NOT NULL,
                fault_code TEXT,
                status TEXT NOT NULL,
                notes TEXT NOT NULL
            )
            """
        )
        self.conn.execute(
            """
            CREATE TABLE IF NOT EXISTS event_solutions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                event_id TEXT NOT NULL,
                provider TEXT,
                title TEXT NOT NULL,
                steps TEXT NOT NULL
            )
            """
        )
        self.conn.commit()

        self.current_error_id: int | None = None
        self.current_plain_text: str = ""
        self.current_log_id: int | None = None
        self.ev_rows: list[dict] = []

        # Troubleshooter state
        self.active_tree_name: str = list(TROUBLESHOOT_TREES.keys())[0]
        self.active_node_id: str = TROUBLESHOOT_TREES[self.active_tree_name]["start"]
        self.history: list[str] = []

        self._setup_styles()
        self._build_ui()
        self.load_errors()
        self.render_troubleshoot_node()
        self.load_logs()

    def _setup_styles(self) -> None:
        style = ttk.Style()
        style.theme_use("clam")
        style.configure("TNotebook", background=BG, borderwidth=0)
        style.configure("TNotebook.Tab", background="#1e2636", foreground=MUTED,
                        padding=[14, 6], font=("Segoe UI", 9, "bold"), borderwidth=0)
        style.map("TNotebook.Tab",
                  background=[("selected", PANEL)],
                  foreground=[("selected", ACCENT)])

        style.configure("Treeview",
                        background=PANEL, foreground=TEXT,
                        fieldbackground=PANEL, rowheight=26,
                        borderwidth=0, font=("Segoe UI", 9))
        style.configure("Treeview.Heading",
                        background="#242c3c", foreground=ACCENT,
                        font=("Segoe UI", 9, "bold"), borderwidth=0)
        style.map("Treeview", background=[("selected", "#2563eb")])

        style.configure("TCombobox",
                        fieldbackground=PANEL, background="#242c3c",
                        foreground=TEXT, arrowcolor=ACCENT)
        style.map("TCombobox",
                  fieldbackground=[("readonly", PANEL)],
                  foreground=[("readonly", TEXT)],
                  selectbackground=[("readonly", "#2563eb")],
                  selectforeground=[("readonly", TEXT)])

    def _build_ui(self) -> None:
        notebook = ttk.Notebook(self.root)
        notebook.pack(fill=tk.BOTH, expand=True, padx=10, pady=(10, 4))

        # Tab 1: Error Lookup
        self.lookup_tab = tk.Frame(notebook, bg=BG)
        notebook.add(self.lookup_tab, text="  Error Lookup  ")
        self._build_lookup_tab(self.lookup_tab)

        # Tab 2: Interactive Troubleshooter
        self.wizard_tab = tk.Frame(notebook, bg=BG)
        notebook.add(self.wizard_tab, text="  Troubleshooter Wizard  ")
        self._build_wizard_tab(self.wizard_tab)

        # Tab 3: Quick Diagnostics
        self.diag_tab = tk.Frame(notebook, bg=BG)
        notebook.add(self.diag_tab, text="  Quick Diagnostics  ")
        self._build_diag_tab(self.diag_tab)

        # Tab 4: Site / Ticket Field Log
        self.log_tab = tk.Frame(notebook, bg=BG)
        notebook.add(self.log_tab, text="  Field Log  ")
        self._build_log_tab(self.log_tab)

        # Tab 5: Event Logs
        self.event_tab = tk.Frame(notebook, bg=BG)
        notebook.add(self.event_tab, text="  Event Logs  ")
        self._build_event_tab(self.event_tab)

        self.notebook = notebook

        # Status bar
        self.status_var = tk.StringVar(value="Ready")
        tk.Label(self.root, textvariable=self.status_var, bg=BG, fg=MUTED,
                 font=("Segoe UI", 9), anchor=tk.W, padx=12, pady=4).pack(fill=tk.X)

    # ------------------------------------------------------------------
    # TAB 1: ERROR LOOKUP
    # ------------------------------------------------------------------
    def _build_lookup_tab(self, parent: tk.Frame) -> None:
        top = tk.Frame(parent, bg=BG, padx=8, pady=10)
        top.pack(fill=tk.X)

        tk.Label(top, text="Search:", bg=BG, fg=MUTED, font=("Segoe UI", 10)).pack(side=tk.LEFT)

        self.search_var = tk.StringVar()
        self.search_var.trace_add("write", lambda *_: self.load_errors())
        entry = tk.Entry(top, textvariable=self.search_var, bg=PANEL, fg=TEXT,
                         insertbackground=TEXT, relief=tk.FLAT, font=("Segoe UI", 10),
                         highlightthickness=1, highlightbackground=BORDER, highlightcolor=ACCENT)
        entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=8, ipady=4)
        entry.focus_set()

        self.os_var = tk.StringVar(value="ALL")
        os_box = ttk.Combobox(top, textvariable=self.os_var, values=CATEGORIES_OS,
                              width=7, state="readonly", font=("Segoe UI", 9))
        os_box.pack(side=tk.LEFT, padx=(0, 8))
        os_box.bind("<<ComboboxSelected>>", lambda _e: self.load_errors())

        tk.Button(top, text="+ Add Error", command=lambda: self.open_editor_dialog(mode="add"),
                  bg=ACCENT, fg="#0b1120", font=("Segoe UI", 9, "bold"),
                  relief=tk.FLAT, padx=12, pady=4, cursor="hand2").pack(side=tk.LEFT)

        paned = tk.PanedWindow(parent, orient=tk.HORIZONTAL, bg=BORDER, sashwidth=4, bd=0)
        paned.pack(fill=tk.BOTH, expand=True, padx=8, pady=(0, 8))

        left = tk.Frame(paned, bg=PANEL)
        columns = ("os", "code", "name")
        self.tree = ttk.Treeview(left, columns=columns, show="headings", selectmode="browse")
        self.tree.heading("os", text="OS/Sys")
        self.tree.heading("code", text="Code")
        self.tree.heading("name", text="Name")
        self.tree.column("os", width=65, anchor=tk.CENTER, stretch=False)
        self.tree.column("code", width=120, stretch=False)
        self.tree.column("name", width=265)

        sb = ttk.Scrollbar(left, orient=tk.VERTICAL, command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        self.tree.bind("<<TreeviewSelect>>", self.show_details)
        paned.add(left, minsize=400)

        right = tk.Frame(paned, bg=PANEL, padx=14, pady=12)

        btn_bar = tk.Frame(right, bg=PANEL)
        btn_bar.pack(fill=tk.X, pady=(0, 8))

        tk.Button(btn_bar, text="Copy Solution", command=self.copy_solution,
                  bg="#242c3c", fg=TEXT, font=("Segoe UI", 9),
                  relief=tk.FLAT, padx=10, pady=3, cursor="hand2").pack(side=tk.LEFT)

        tk.Button(btn_bar, text="Edit", command=self.edit_selected,
                  bg="#242c3c", fg=ACCENT, font=("Segoe UI", 9),
                  relief=tk.FLAT, padx=10, pady=3, cursor="hand2").pack(side=tk.LEFT, padx=6)

        tk.Button(btn_bar, text="Delete", command=self.delete_selected,
                  bg="#242c3c", fg=DANGER, font=("Segoe UI", 9),
                  relief=tk.FLAT, padx=10, pady=3, cursor="hand2").pack(side=tk.LEFT)

        self.detail_text = tk.Text(right, bg=PANEL, fg=TEXT, wrap=tk.WORD,
                                   relief=tk.FLAT, font=("Segoe UI", 10),
                                   state=tk.DISABLED, padx=4, pady=4)
        self.detail_text.tag_configure("header", foreground=ACCENT, font=("Segoe UI", 13, "bold"))
        self.detail_text.tag_configure("meta", foreground=MUTED, font=("Segoe UI", 9, "italic"))
        self.detail_text.tag_configure("label", foreground=TEXT, font=("Segoe UI", 10, "bold"))
        self.detail_text.pack(fill=tk.BOTH, expand=True)
        paned.add(right, minsize=380)

    def load_errors(self, select_id: int | None = None) -> None:
        for item in self.tree.get_children():
            self.tree.delete(item)

        query = self.search_var.get().strip()
        os_filter = self.os_var.get()
        pattern = f"%{query}%"

        sql = (
            "SELECT id, os, code, name FROM errors "
            "WHERE UPPER(os) != 'FIRE' "
            "AND (UPPER(code) LIKE UPPER(?) OR UPPER(name) LIKE UPPER(?) OR UPPER(category) LIKE UPPER(?))"
        )
        params: list[str] = [pattern, pattern, pattern]
        if os_filter != "ALL":
            sql += " AND UPPER(os) = ?"
            params.append(os_filter)
        sql += " ORDER BY os, code"

        rows = self.conn.execute(sql, params).fetchall()
        for err_id, os_name, code, name in rows:
            self.tree.insert("", tk.END, iid=str(err_id), values=(os_name, code, name))

        self.status_var.set(f"Showing {len(rows)} error code(s)")
        if rows:
            target = str(select_id) if select_id and self.tree.exists(str(select_id)) else str(rows[0][0])
            self.tree.selection_set(target)
            self.tree.see(target)
            self.show_details()
        else:
            self.current_error_id = None
            self.current_plain_text = ""
            self._set_detail("No matching error codes found.", "")

    def show_details(self, _event=None) -> None:
        sel = self.tree.selection()
        if not sel:
            return
        err_id = int(sel[0])
        row = self.conn.execute(
            "SELECT os, code, name, category, summary FROM errors WHERE id = ?", (err_id,)
        ).fetchone()
        if not row:
            return

        os_name, code, name, category, summary = row
        steps = self.conn.execute(
            "SELECT step_order, description FROM solutions WHERE error_id = ? ORDER BY step_order",
            (err_id,),
        ).fetchall()

        self.current_error_id = err_id
        plain_lines = [
            f"[{os_name}] {code} — {name}",
            f"Category: {category}",
            f"Cause: {summary}",
            "Possible Solutions:",
            *[f"  {order}. {desc}" for order, desc in steps],
        ]
        self.current_plain_text = "\n".join(plain_lines)

        self.detail_text.configure(state=tk.NORMAL)
        self.detail_text.delete("1.0", tk.END)
        self.detail_text.insert(tk.END, f"[{os_name}] {code} — {name}\n", "header")
        self.detail_text.insert(tk.END, f"Category: {category}\n\n", "meta")
        self.detail_text.insert(tk.END, "Cause:\n", "label")
        self.detail_text.insert(tk.END, f"{summary}\n\n")
        self.detail_text.insert(tk.END, "Possible Solutions:\n", "label")
        for order, desc in steps:
            self.detail_text.insert(tk.END, f"  {order}. {desc}\n")
        self.detail_text.configure(state=tk.DISABLED)

    def _set_detail(self, title: str, body: str) -> None:
        self.detail_text.configure(state=tk.NORMAL)
        self.detail_text.delete("1.0", tk.END)
        self.detail_text.insert(tk.END, title, "meta")
        if body:
            self.detail_text.insert(tk.END, f"\n{body}")
        self.detail_text.configure(state=tk.DISABLED)

    def copy_solution(self) -> None:
        if not self.current_plain_text:
            self.status_var.set("Nothing to copy.")
            return
        self.root.clipboard_clear()
        self.root.clipboard_append(self.current_plain_text)
        self.status_var.set("Copied error details & solutions to clipboard.")

    def edit_selected(self) -> None:
        if self.current_error_id is None:
            messagebox.showinfo("No Selection", "Select an error code to edit.")
            return
        self.open_editor_dialog(mode="edit", error_id=self.current_error_id)

    def delete_selected(self) -> None:
        if self.current_error_id is None:
            messagebox.showinfo("No Selection", "Select an error code to delete.")
            return
        row = self.conn.execute(
            "SELECT os, code FROM errors WHERE id = ?", (self.current_error_id,)
        ).fetchone()
        if not row:
            return
        confirm = messagebox.askyesno(
            "Confirm Delete",
            f"Delete [{row[0]}] {row[1]} and all its solutions from the database?"
        )
        if not confirm:
            return
        self.conn.execute("DELETE FROM errors WHERE id = ?", (self.current_error_id,))
        self.conn.commit()
        self.status_var.set(f"Deleted [{row[0]}] {row[1]}.")
        self.load_errors()

    def open_editor_dialog(self, mode: str = "add", error_id: int | None = None,
                           default_code: str = "") -> None:
        win = tk.Toplevel(self.root)
        win.title("Add New Error Code" if mode == "add" else "Edit Error Code")
        win.geometry("480x520")
        win.configure(bg=BG)
        win.grab_set()

        existing = None
        existing_steps: list[str] = []
        if mode == "edit" and error_id is not None:
            existing = self.conn.execute(
                "SELECT os, code, name, category, summary FROM errors WHERE id = ?", (error_id,)
            ).fetchone()
            existing_steps = [
                r[0] for r in self.conn.execute(
                    "SELECT description FROM solutions WHERE error_id = ? ORDER BY step_order",
                    (error_id,)
                ).fetchall()
            ]

        def row(label: str, widget_type: str = "entry", values=None):
            tk.Label(win, text=label, bg=BG, fg=MUTED, anchor=tk.W,
                     font=("Segoe UI", 9)).pack(fill=tk.X, padx=14, pady=(8, 2))
            if widget_type == "combo":
                w = ttk.Combobox(win, values=values, state="readonly", font=("Segoe UI", 9))
                w.set(values[0])
            else:
                w = tk.Entry(win, bg=INPUT_BG, fg=TEXT, insertbackground=TEXT, relief=tk.FLAT,
                             highlightthickness=1, highlightbackground=BORDER, highlightcolor=ACCENT,
                             font=("Segoe UI", 9))
            w.pack(fill=tk.X, padx=14, ipady=4)
            return w

        f_os = row("OS / System", "combo", OS_OPTIONS)
        f_code = row("Error Code (e.g., 0x80070035)")
        f_name = row("Short Name")
        f_cat = row("Category (e.g., CCTV/NVR, Networking)")
        f_sum = row("Cause / Summary")

        tk.Label(win, text="Solutions (one step per line):", bg=BG, fg=MUTED, anchor=tk.W,
                 font=("Segoe UI", 9)).pack(fill=tk.X, padx=14, pady=(8, 2))
        sol_box = tk.Text(win, height=6, bg=INPUT_BG, fg=TEXT, insertbackground=TEXT, relief=tk.FLAT,
                          highlightthickness=1, highlightbackground=BORDER, highlightcolor=ACCENT,
                          font=("Segoe UI", 9), padx=6, pady=6)
        sol_box.pack(fill=tk.BOTH, expand=True, padx=14)

        if existing:
            f_os.set(existing[0])
            f_code.insert(0, existing[1])
            f_name.insert(0, existing[2])
            f_cat.insert(0, existing[3])
            f_sum.insert(0, existing[4])
            sol_box.insert("1.0", "\n".join(existing_steps))
        elif default_code:
            f_code.insert(0, default_code)

        def save() -> None:
            os_name = f_os.get().strip().upper()
            code = f_code.get().strip()
            if code.lower().startswith("0x"):
                code = "0x" + code[2:].upper()
            name = f_name.get().strip()
            cat = f_cat.get().strip()
            summary = f_sum.get().strip()
            steps = [s.strip() for s in sol_box.get("1.0", tk.END).splitlines() if s.strip()]

            if not all([os_name, code, name, cat, summary]) or not steps:
                messagebox.showwarning("Missing Info", "Fill in all fields and at least one solution step.", parent=win)
                return

            try:
                if mode == "add":
                    cur = self.conn.execute(
                        "INSERT INTO errors (os, code, name, category, summary) VALUES (?, ?, ?, ?, ?)",
                        (os_name, code, name, cat, summary),
                    )
                    target_id = cur.lastrowid
                else:
                    self.conn.execute(
                        "UPDATE errors SET os=?, code=?, name=?, category=?, summary=? WHERE id=?",
                        (os_name, code, name, cat, summary, error_id),
                    )
                    self.conn.execute("DELETE FROM solutions WHERE error_id = ?", (error_id,))
                    target_id = error_id

                self.conn.executemany(
                    "INSERT INTO solutions (error_id, step_order, description) VALUES (?, ?, ?)",
                    [(target_id, i, text) for i, text in enumerate(steps, start=1)],
                )
                self.conn.commit()
                self.load_errors(select_id=target_id)
                self.status_var.set(f"{'Added' if mode == 'add' else 'Updated'} [{os_name}] {code}.")
                win.destroy()
            except sqlite3.IntegrityError:
                messagebox.showerror("Duplicate", f"[{os_name}] {code} already exists.", parent=win)
            except sqlite3.Error as exc:
                messagebox.showerror("Database Error", f"Could not save [{os_name}] {code}:\n{exc}", parent=win)

        tk.Button(win, text="Save Error Code" if mode == "add" else "Save Changes",
                  command=save, bg=ACCENT, fg="#0b1120", font=("Segoe UI", 9, "bold"),
                  relief=tk.FLAT, pady=7, cursor="hand2").pack(fill=tk.X, padx=14, pady=12)

    # ------------------------------------------------------------------
    # TAB 2: TROUBLESHOOTER WIZARD
    # ------------------------------------------------------------------
    def _build_wizard_tab(self, parent: tk.Frame) -> None:
        top = tk.Frame(parent, bg=BG, padx=14, pady=12)
        top.pack(fill=tk.X)

        tk.Label(top, text="Select Symptom:", bg=BG, fg=MUTED,
                 font=("Segoe UI", 10)).pack(side=tk.LEFT)

        self.symptom_var = tk.StringVar(value=self.active_tree_name)
        combo = ttk.Combobox(top, textvariable=self.symptom_var,
                             values=list(TROUBLESHOOT_TREES.keys()),
                             state="readonly", width=44, font=("Segoe UI", 10))
        combo.pack(side=tk.LEFT, padx=10)
        combo.bind("<<ComboboxSelected>>", self.on_symptom_change)

        tk.Button(top, text="Restart", command=self.restart_wizard,
                  bg="#242c3c", fg=TEXT, font=("Segoe UI", 9),
                  relief=tk.FLAT, padx=12, pady=4, cursor="hand2").pack(side=tk.LEFT)

        card = tk.Frame(parent, bg=PANEL, padx=24, pady=22,
                        highlightthickness=1, highlightbackground=BORDER)
        card.pack(fill=tk.BOTH, expand=True, padx=14, pady=(0, 14))

        self.wizard_stage_label = tk.Label(card, text="STEP 1", bg=PANEL, fg=ACCENT,
                                           font=("Segoe UI", 9, "bold"), anchor=tk.W)
        self.wizard_stage_label.pack(fill=tk.X)

        self.wizard_text = tk.Text(card, bg=PANEL, fg=TEXT, wrap=tk.WORD, relief=tk.FLAT,
                                   font=("Segoe UI", 12), height=10, state=tk.DISABLED)
        self.wizard_text.pack(fill=tk.BOTH, expand=True, pady=(10, 16))

        self.wizard_btn_frame = tk.Frame(card, bg=PANEL)
        self.wizard_btn_frame.pack(fill=tk.X)

    def on_symptom_change(self, _event=None) -> None:
        self.active_tree_name = self.symptom_var.get()
        self.restart_wizard()

    def restart_wizard(self) -> None:
        self.active_node_id = TROUBLESHOOT_TREES[self.active_tree_name]["start"]
        self.history.clear()
        self.render_troubleshoot_node()

    def go_to_node(self, node_id: str) -> None:
        self.history.append(self.active_node_id)
        self.active_node_id = node_id
        self.render_troubleshoot_node()

    def go_back(self) -> None:
        if self.history:
            self.active_node_id = self.history.pop()
            self.render_troubleshoot_node()

    def jump_to_code(self, code: str) -> None:
        self.os_var.set("ALL")
        self.search_var.set(code)
        self.notebook.select(self.lookup_tab)
        self.status_var.set(f"Jumped to related error code: {code}")

    def render_troubleshoot_node(self) -> None:
        for w in self.wizard_btn_frame.winfo_children():
            w.destroy()

        tree = TROUBLESHOOT_TREES[self.active_tree_name]
        node = tree["nodes"][self.active_node_id]

        self.wizard_text.configure(state=tk.NORMAL)
        self.wizard_text.delete("1.0", tk.END)

        if "question" in node:
            self.wizard_stage_label.configure(text=f"STEP {len(self.history) + 1} — CHECK", fg=ACCENT)
            self.wizard_text.insert(tk.END, node["question"])

            tk.Button(self.wizard_btn_frame, text="Yes",
                      command=lambda: self.go_to_node(node["yes"]),
                      bg=SUCCESS, fg="#052e16", font=("Segoe UI", 10, "bold"),
                      relief=tk.FLAT, padx=22, pady=6, cursor="hand2").pack(side=tk.LEFT, padx=(0, 8))

            tk.Button(self.wizard_btn_frame, text="No",
                      command=lambda: self.go_to_node(node["no"]),
                      bg=DANGER, fg="#ffffff", font=("Segoe UI", 10, "bold"),
                      relief=tk.FLAT, padx=22, pady=6, cursor="hand2").pack(side=tk.LEFT, padx=(0, 8))
        else:
            self.wizard_stage_label.configure(text="RECOMMENDED ACTION", fg=SUCCESS)
            self.wizard_text.insert(tk.END, node["solution"])

            if "related_code" in node:
                code = node["related_code"]
                tk.Button(self.wizard_btn_frame, text=f"Open '{code}' in Error Lookup",
                          command=lambda c=code: self.jump_to_code(c),
                          bg=ACCENT, fg="#0b1120", font=("Segoe UI", 9, "bold"),
                          relief=tk.FLAT, padx=14, pady=6, cursor="hand2").pack(side=tk.LEFT, padx=(0, 8))

        if self.history:
            tk.Button(self.wizard_btn_frame, text="← Back", command=self.go_back,
                      bg="#242c3c", fg=TEXT, font=("Segoe UI", 9),
                      relief=tk.FLAT, padx=14, pady=6, cursor="hand2").pack(side=tk.RIGHT)

        self.wizard_text.configure(state=tk.DISABLED)

    # ------------------------------------------------------------------
    # TAB 3: QUICK DIAGNOSTICS
    # ------------------------------------------------------------------
    def _build_diag_tab(self, parent: tk.Frame) -> None:
        top = tk.Frame(parent, bg=BG, padx=12, pady=10)
        top.pack(fill=tk.X)

        tk.Label(top, text="Target IP / Host:", bg=BG, fg=MUTED,
                 font=("Segoe UI", 9)).pack(side=tk.LEFT)

        self.diag_target_var = tk.StringVar(value="8.8.8.8")
        tk.Entry(top, textvariable=self.diag_target_var, bg=PANEL, fg=TEXT,
                 insertbackground=TEXT, relief=tk.FLAT, font=("Segoe UI", 10),
                 width=20, highlightthickness=1, highlightbackground=BORDER,
                 highlightcolor=ACCENT).pack(side=tk.LEFT, padx=(6, 12), ipady=3)

        tk.Label(top, text="Port:", bg=BG, fg=MUTED,
                 font=("Segoe UI", 9)).pack(side=tk.LEFT)

        self.diag_port_var = tk.StringVar(value="80")
        tk.Entry(top, textvariable=self.diag_port_var, bg=PANEL, fg=TEXT,
                 insertbackground=TEXT, relief=tk.FLAT, font=("Segoe UI", 10),
                 width=7, highlightthickness=1, highlightbackground=BORDER,
                 highlightcolor=ACCENT).pack(side=tk.LEFT, padx=(6, 12), ipady=3)

        tk.Button(top, text="Clear Output", command=self._clear_diag,
                  bg="#242c3c", fg=MUTED, font=("Segoe UI", 9),
                  relief=tk.FLAT, padx=10, pady=3, cursor="hand2").pack(side=tk.RIGHT)

        btn_row = tk.Frame(parent, bg=BG, padx=12)
        btn_row.pack(fill=tk.X, pady=(0, 8))

        actions = [
            ("Ping Target", self._diag_ping, ACCENT, "#0b1120"),
            ("Check Port", self._diag_port, ACCENT, "#0b1120"),
            ("ipconfig /all", lambda: self._run_cmd(["ipconfig", "/all"]), "#242c3c", TEXT),
            ("Flush DNS", lambda: self._run_cmd(["ipconfig", "/flushdns"]), "#242c3c", TEXT),
            ("netstat -ano", lambda: self._run_cmd(["netstat", "-ano"]), "#242c3c", TEXT),
            ("ARP Table", lambda: self._run_cmd(["arp", "-a"]), "#242c3c", TEXT),
        ]
        for label, cmd, bg_c, fg_c in actions:
            tk.Button(btn_row, text=label, command=cmd,
                      bg=bg_c, fg=fg_c, font=("Segoe UI", 9, "bold"),
                      relief=tk.FLAT, padx=10, pady=4, cursor="hand2").pack(side=tk.LEFT, padx=(0, 6))

        out_frame = tk.Frame(parent, bg=INPUT_BG, padx=8, pady=8,
                             highlightthickness=1, highlightbackground=BORDER)
        out_frame.pack(fill=tk.BOTH, expand=True, padx=12, pady=(0, 10))

        self.diag_output = tk.Text(out_frame, bg=INPUT_BG, fg=TEXT, wrap=tk.WORD,
                                   relief=tk.FLAT, font=("Consolas", 9),
                                   state=tk.DISABLED)
        sb = ttk.Scrollbar(out_frame, orient=tk.VERTICAL, command=self.diag_output.yview)
        self.diag_output.configure(yscrollcommand=sb.set)
        self.diag_output.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        sb.pack(side=tk.RIGHT, fill=tk.Y)

    def _append_diag(self, text: str) -> None:
        self.diag_output.configure(state=tk.NORMAL)
        self.diag_output.insert(tk.END, text + "\n")
        self.diag_output.see(tk.END)
        self.diag_output.configure(state=tk.DISABLED)

    def _clear_diag(self) -> None:
        self.diag_output.configure(state=tk.NORMAL)
        self.diag_output.delete("1.0", tk.END)
        self.diag_output.configure(state=tk.DISABLED)

    def _run_cmd(self, cmd: list[str]) -> None:
        self._append_diag(f"\n> {' '.join(cmd)}")
        self.status_var.set(f"Running: {' '.join(cmd)}...")

        def worker() -> None:
            try:
                proc = subprocess.run(
                    cmd, capture_output=True, text=True, timeout=20,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                out = (proc.stdout or "") + (proc.stderr or "")
                result = out.strip() if out.strip() else "(no output)"
            except subprocess.TimeoutExpired:
                result = "Error: Command timed out after 20 seconds."
            except Exception as exc:
                result = f"Error: {exc}"

            self.root.after(0, lambda: self._append_diag(result))
            self.root.after(0, lambda: self.status_var.set("Diagnostic check complete."))

        threading.Thread(target=worker, daemon=True).start()

    def _diag_ping(self) -> None:
        target = self.diag_target_var.get().strip()
        if not target:
            messagebox.showwarning("Missing Target", "Enter an IP address or hostname to ping.")
            return
        self._run_cmd(["ping", "-n", "4", target])

    def _diag_port(self) -> None:
        target = self.diag_target_var.get().strip()
        port_str = self.diag_port_var.get().strip()
        if not target or not port_str.isdigit():
            messagebox.showwarning("Invalid Input", "Enter a valid IP/host and numeric port.")
            return
        cmd = [
            "powershell", "-NoProfile", "-Command",
            f"Test-NetConnection -ComputerName '{target}' -Port {int(port_str)}"
        ]
        self._run_cmd(cmd)

    # ------------------------------------------------------------------
    # TAB 4: SITE / TICKET FIELD LOG
    # ------------------------------------------------------------------
    def _build_log_tab(self, parent: tk.Frame) -> None:
        top = tk.Frame(parent, bg=BG, padx=8, pady=10)
        top.pack(fill=tk.X)

        tk.Label(top, text="Search:", bg=BG, fg=MUTED, font=("Segoe UI", 10)).pack(side=tk.LEFT)

        self.log_search_var = tk.StringVar()
        self.log_search_var.trace_add("write", lambda *_: self.load_logs())
        tk.Entry(top, textvariable=self.log_search_var, bg=PANEL, fg=TEXT,
                 insertbackground=TEXT, relief=tk.FLAT, font=("Segoe UI", 10),
                 highlightthickness=1, highlightbackground=BORDER,
                 highlightcolor=ACCENT).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=8, ipady=4)

        self.log_status_filter = tk.StringVar(value="ALL")
        status_box = ttk.Combobox(top, textvariable=self.log_status_filter,
                                  values=["ALL", "Open", "In Progress", "Resolved"],
                                  width=11, state="readonly", font=("Segoe UI", 9))
        status_box.pack(side=tk.LEFT, padx=(0, 8))
        status_box.bind("<<ComboboxSelected>>", lambda _e: self.load_logs())

        tk.Button(top, text="+ New Log", command=lambda: self.open_log_dialog(mode="add"),
                  bg=ACCENT, fg="#0b1120", font=("Segoe UI", 9, "bold"),
                  relief=tk.FLAT, padx=12, pady=4, cursor="hand2").pack(side=tk.LEFT, padx=(0, 6))

        tk.Button(top, text="Export CSV", command=self.export_logs_csv,
                  bg="#242c3c", fg=TEXT, font=("Segoe UI", 9),
                  relief=tk.FLAT, padx=10, pady=4, cursor="hand2").pack(side=tk.LEFT)

        paned = tk.PanedWindow(parent, orient=tk.HORIZONTAL, bg=BORDER, sashwidth=4, bd=0)
        paned.pack(fill=tk.BOTH, expand=True, padx=8, pady=(0, 8))

        left = tk.Frame(paned, bg=PANEL)
        cols = ("date", "site", "code", "status")
        self.log_tree = ttk.Treeview(left, columns=cols, show="headings", selectmode="browse")
        self.log_tree.heading("date", text="Date")
        self.log_tree.heading("site", text="Site / Client")
        self.log_tree.heading("code", text="Fault")
        self.log_tree.heading("status", text="Status")
        self.log_tree.column("date", width=95, stretch=False)
        self.log_tree.column("site", width=165)
        self.log_tree.column("code", width=90, stretch=False)
        self.log_tree.column("status", width=85, anchor=tk.CENTER, stretch=False)

        sb = ttk.Scrollbar(left, orient=tk.VERTICAL, command=self.log_tree.yview)
        self.log_tree.configure(yscrollcommand=sb.set)
        self.log_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        self.log_tree.bind("<<TreeviewSelect>>", self.show_log_details)
        paned.add(left, minsize=430)

        right = tk.Frame(paned, bg=PANEL, padx=14, pady=12)
        btn_bar = tk.Frame(right, bg=PANEL)
        btn_bar.pack(fill=tk.X, pady=(0, 8))

        tk.Button(btn_bar, text="Edit Log", command=self.edit_selected_log,
                  bg="#242c3c", fg=ACCENT, font=("Segoe UI", 9),
                  relief=tk.FLAT, padx=10, pady=3, cursor="hand2").pack(side=tk.LEFT)

        tk.Button(btn_bar, text="Delete", command=self.delete_selected_log,
                  bg="#242c3c", fg=DANGER, font=("Segoe UI", 9),
                  relief=tk.FLAT, padx=10, pady=3, cursor="hand2").pack(side=tk.LEFT, padx=6)

        self.log_detail_text = tk.Text(right, bg=PANEL, fg=TEXT, wrap=tk.WORD,
                                       relief=tk.FLAT, font=("Segoe UI", 10),
                                       state=tk.DISABLED, padx=4, pady=4)
        self.log_detail_text.tag_configure("header", foreground=ACCENT, font=("Segoe UI", 12, "bold"))
        self.log_detail_text.tag_configure("meta", foreground=MUTED, font=("Segoe UI", 9, "italic"))
        self.log_detail_text.tag_configure("label", foreground=TEXT, font=("Segoe UI", 10, "bold"))
        self.log_detail_text.pack(fill=tk.BOTH, expand=True)
        paned.add(right, minsize=320)

    def load_logs(self, select_id: int | None = None) -> None:
        for item in self.log_tree.get_children():
            self.log_tree.delete(item)

        q = f"%{self.log_search_var.get().strip()}%"
        st = self.log_status_filter.get()
        sql = (
            "SELECT id, log_date, site_name, fault_code, status FROM field_logs "
            "WHERE (UPPER(site_name) LIKE UPPER(?) OR UPPER(device) LIKE UPPER(?) "
            "OR UPPER(COALESCE(fault_code, '')) LIKE UPPER(?) OR UPPER(notes) LIKE UPPER(?))"
        )
        params: list[str] = [q, q, q, q]
        if st != "ALL":
            sql += " AND status = ?"
            params.append(st)
        sql += " ORDER BY id DESC"

        rows = self.conn.execute(sql, params).fetchall()
        for log_id, log_date, site_name, fault_code, status in rows:
            self.log_tree.insert("", tk.END, iid=str(log_id),
                                 values=(log_date, site_name, fault_code or "—", status))

        if rows:
            target = str(select_id) if select_id and self.log_tree.exists(str(select_id)) else str(rows[0][0])
            self.log_tree.selection_set(target)
            self.log_tree.see(target)
            self.show_log_details()
        else:
            self.current_log_id = None
            self.log_detail_text.configure(state=tk.NORMAL)
            self.log_detail_text.delete("1.0", tk.END)
            self.log_detail_text.insert(tk.END, "No field logs yet. Click '+ New Log' to record a site visit.", "meta")
            self.log_detail_text.configure(state=tk.DISABLED)

    def show_log_details(self, _event=None) -> None:
        sel = self.log_tree.selection()
        if not sel:
            return
        log_id = int(sel[0])
        row = self.conn.execute(
            "SELECT log_date, site_name, device, fault_code, status, notes FROM field_logs WHERE id = ?",
            (log_id,)
        ).fetchone()
        if not row:
            return

        self.current_log_id = log_id
        log_date, site_name, device, fault_code, status, notes = row
        self.log_detail_text.configure(state=tk.NORMAL)
        self.log_detail_text.delete("1.0", tk.END)
        self.log_detail_text.insert(tk.END, f"{site_name}\n", "header")
        self.log_detail_text.insert(tk.END, f"Date: {log_date}  |  Status: {status}\n\n", "meta")
        self.log_detail_text.insert(tk.END, "Device / System:\n", "label")
        self.log_detail_text.insert(tk.END, f"{device}\n\n")
        self.log_detail_text.insert(tk.END, "Fault Code:\n", "label")
        self.log_detail_text.insert(tk.END, f"{fault_code or 'N/A'}\n\n")
        self.log_detail_text.insert(tk.END, "Resolution / Notes:\n", "label")
        self.log_detail_text.insert(tk.END, f"{notes}\n")
        self.log_detail_text.configure(state=tk.DISABLED)

    def edit_selected_log(self) -> None:
        if self.current_log_id is None:
            messagebox.showinfo("No Selection", "Select a field log to edit.")
            return
        self.open_log_dialog(mode="edit", log_id=self.current_log_id)

    def delete_selected_log(self) -> None:
        if self.current_log_id is None:
            return
        if not messagebox.askyesno("Confirm Delete", "Delete this field log entry?"):
            return
        self.conn.execute("DELETE FROM field_logs WHERE id = ?", (self.current_log_id,))
        self.conn.commit()
        self.status_var.set("Deleted field log entry.")
        self.load_logs()

    def open_log_dialog(self, mode: str = "add", log_id: int | None = None) -> None:
        win = tk.Toplevel(self.root)
        win.title("New Field Log" if mode == "add" else "Edit Field Log")
        win.geometry("480x560")
        win.configure(bg=BG)
        win.grab_set()

        existing = None
        if mode == "edit" and log_id is not None:
            existing = self.conn.execute(
                "SELECT log_date, site_name, device, fault_code, status, notes FROM field_logs WHERE id = ?",
                (log_id,)
            ).fetchone()

        def row(label: str, widget_type: str = "entry", values=None):
            tk.Label(win, text=label, bg=BG, fg=MUTED, anchor=tk.W,
                     font=("Segoe UI", 9)).pack(fill=tk.X, padx=14, pady=(8, 2))
            if widget_type == "combo":
                w = ttk.Combobox(win, values=values, state="readonly", font=("Segoe UI", 9))
                w.set(values[0])
            else:
                w = tk.Entry(win, bg=INPUT_BG, fg=TEXT, insertbackground=TEXT, relief=tk.FLAT,
                             highlightthickness=1, highlightbackground=BORDER, highlightcolor=ACCENT,
                             font=("Segoe UI", 9))
            w.pack(fill=tk.X, padx=14, ipady=4)
            return w

        f_date = row("Date (YYYY-MM-DD)")
        f_date.insert(0, datetime.now().strftime("%Y-%m-%d"))
        f_site = row("Site / Client Name")
        f_dev = row("Device / Model")
        f_code = row("Fault / Error Code (optional)")
        f_stat = row("Status", "combo", ["Open", "In Progress", "Resolved"])

        tk.Label(win, text="Resolution / Field Notes:", bg=BG, fg=MUTED, anchor=tk.W,
                 font=("Segoe UI", 9)).pack(fill=tk.X, padx=14, pady=(8, 2))
        notes_box = tk.Text(win, height=6, bg=INPUT_BG, fg=TEXT, insertbackground=TEXT, relief=tk.FLAT,
                            highlightthickness=1, highlightbackground=BORDER, highlightcolor=ACCENT,
                            font=("Segoe UI", 9), padx=6, pady=6)
        notes_box.pack(fill=tk.BOTH, expand=True, padx=14)

        if existing:
            f_date.delete(0, tk.END)
            f_date.insert(0, existing[0])
            f_site.insert(0, existing[1])
            f_dev.insert(0, existing[2])
            f_code.insert(0, existing[3] or "")
            f_stat.set(existing[4])
            notes_box.insert("1.0", existing[5])

        def save() -> None:
            log_date = f_date.get().strip()
            site = f_site.get().strip()
            dev = f_dev.get().strip()
            code = f_code.get().strip()
            status = f_stat.get().strip()
            notes = notes_box.get("1.0", tk.END).strip()

            if not all([log_date, site, dev, status, notes]):
                messagebox.showwarning("Missing Info", "Fill in Date, Site, Device, Status, and Notes.", parent=win)
                return

            try:
                if mode == "add":
                    cur = self.conn.execute(
                        "INSERT INTO field_logs (log_date, site_name, device, fault_code, status, notes) "
                        "VALUES (?, ?, ?, ?, ?, ?)",
                        (log_date, site, dev, code, status, notes),
                    )
                    target_id = cur.lastrowid
                else:
                    self.conn.execute(
                        "UPDATE field_logs SET log_date=?, site_name=?, device=?, fault_code=?, status=?, notes=? "
                        "WHERE id=?",
                        (log_date, site, dev, code, status, notes, log_id),
                    )
                    target_id = log_id

                self.conn.commit()
                self.load_logs(select_id=target_id)
                self.status_var.set(f"{'Logged' if mode == 'add' else 'Updated'} visit for {site}.")
                win.destroy()
            except sqlite3.Error as exc:
                messagebox.showerror("Database Error", f"Could not save log:\n{exc}", parent=win)

        tk.Button(win, text="Save Log" if mode == "add" else "Save Changes",
                  command=save, bg=ACCENT, fg="#0b1120", font=("Segoe UI", 9, "bold"),
                  relief=tk.FLAT, pady=7, cursor="hand2").pack(fill=tk.X, padx=14, pady=12)

    def export_logs_csv(self) -> None:
        rows = self.conn.execute(
            "SELECT log_date, site_name, device, fault_code, status, notes FROM field_logs ORDER BY id DESC"
        ).fetchall()
        if not rows:
            messagebox.showinfo("No Logs", "There are no field logs to export yet.")
            return
        path = filedialog.asksaveasfilename(
            defaultextension=".csv",
            filetypes=[("CSV files", "*.csv")],
            initialfile=f"vyper_field_log_{datetime.now().strftime('%Y%m%d')}.csv",
        )
        if not path:
            return
        with open(path, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["Date", "Site/Client", "Device/Model", "Fault Code", "Status", "Notes"])
            writer.writerows(rows)
        self.status_var.set(f"Exported {len(rows)} field log(s) to CSV.")

    # ------------------------------------------------------------------
    # TAB 5: EVENT LOGS (WINDOWS / LINUX)
    # ------------------------------------------------------------------
    def _is_admin(self) -> bool:
        if platform.system().lower() != "windows":
            return True
        try:
            return bool(ctypes.windll.shell32.IsUserAnAdmin())
        except Exception:
            return False

    def _relaunch_as_admin(self) -> None:
        if platform.system().lower() != "windows":
            return
        script = str(Path(__file__).resolve())
        params = f'"{script}"'
        try:
            ret = ctypes.windll.shell32.ShellExecuteW(
                None, "runas", sys.executable, params, str(Path(__file__).parent), 1
            )
            if ret > 32:
                self.root.destroy()
            else:
                messagebox.showwarning("Admin Cancelled", "Could not relaunch as Administrator.")
        except Exception as exc:
            messagebox.showerror("Error", f"Failed to relaunch as Admin:\n{exc}")

    def _build_event_tab(self, parent: tk.Frame) -> None:
        top = tk.Frame(parent, bg=BG, padx=8, pady=10)
        top.pack(fill=tk.X)

        tk.Label(top, text="Log:", bg=BG, fg=MUTED, font=("Segoe UI", 9)).pack(side=tk.LEFT)
        self.ev_channel_var = tk.StringVar(value="Security")
        ttk.Combobox(
            top, textvariable=self.ev_channel_var,
            values=["Security", "System", "Application"],
            width=11, state="readonly", font=("Segoe UI", 9)
        ).pack(side=tk.LEFT, padx=(6, 10))

        tk.Label(top, text="Level:", bg=BG, fg=MUTED, font=("Segoe UI", 9)).pack(side=tk.LEFT)
        self.ev_level_var = tk.StringVar(value="ALL")
        level_box = ttk.Combobox(
            top, textvariable=self.ev_level_var,
            values=["ALL", "Error", "Warning", "Information"],
            width=10, state="readonly", font=("Segoe UI", 9)
        )
        level_box.pack(side=tk.LEFT, padx=(6, 10))
        level_box.bind("<<ComboboxSelected>>", lambda _e: self._render_event_rows())

        tk.Label(top, text="Event ID / Filter:", bg=BG, fg=MUTED, font=("Segoe UI", 9)).pack(side=tk.LEFT)
        self.ev_filter_var = tk.StringVar(value="")
        tk.Entry(top, textvariable=self.ev_filter_var, bg=PANEL, fg=TEXT,
                 insertbackground=TEXT, relief=tk.FLAT, font=("Segoe UI", 9),
                 width=12, highlightthickness=1, highlightbackground=BORDER,
                 highlightcolor=ACCENT).pack(side=tk.LEFT, padx=(6, 10), ipady=3)

        tk.Button(top, text="Fetch Events", command=self.fetch_events,
                  bg=ACCENT, fg="#0b1120", font=("Segoe UI", 9, "bold"),
                  relief=tk.FLAT, padx=12, pady=4, cursor="hand2").pack(side=tk.LEFT, padx=(0, 6))

        # Quick presets for Security events
        tk.Button(top, text="4624 OK", command=lambda: self._ev_preset("Security", "4624"),
                  bg="#242c3c", fg=SUCCESS, font=("Segoe UI", 8, "bold"),
                  relief=tk.FLAT, padx=8, pady=4, cursor="hand2").pack(side=tk.LEFT, padx=2)
        tk.Button(top, text="4625 Fail", command=lambda: self._ev_preset("Security", "4625"),
                  bg="#242c3c", fg=DANGER, font=("Segoe UI", 8, "bold"),
                  relief=tk.FLAT, padx=8, pady=4, cursor="hand2").pack(side=tk.LEFT, padx=2)
        tk.Button(top, text="4720 New User", command=lambda: self._ev_preset("Security", "4720"),
                  bg="#242c3c", fg=ACCENT, font=("Segoe UI", 8, "bold"),
                  relief=tk.FLAT, padx=8, pady=4, cursor="hand2").pack(side=tk.LEFT, padx=2)

        if platform.system().lower() == "windows" and not self._is_admin():
            tk.Button(
                top, text="Relaunch as Admin", command=self._relaunch_as_admin,
                bg="#7c2d12", fg="#fed7aa", font=("Segoe UI", 8, "bold"),
                relief=tk.FLAT, padx=8, pady=4, cursor="hand2"
            ).pack(side=tk.RIGHT)

        paned = tk.PanedWindow(parent, orient=tk.HORIZONTAL, bg=BORDER, sashwidth=4, bd=0)
        paned.pack(fill=tk.BOTH, expand=True, padx=8, pady=(0, 8))

        left = tk.Frame(paned, bg=PANEL)
        cols = ("time", "id", "level", "source")
        self.ev_tree = ttk.Treeview(left, columns=cols, show="headings", selectmode="browse")
        self.ev_tree.heading("time", text="Time")
        self.ev_tree.heading("id", text="Event ID")
        self.ev_tree.heading("level", text="Level")
        self.ev_tree.heading("source", text="Source / Channel")
        self.ev_tree.column("time", width=130, stretch=False)
        self.ev_tree.column("id", width=70, anchor=tk.CENTER, stretch=False)
        self.ev_tree.column("level", width=85, stretch=False)
        self.ev_tree.column("source", width=215)

        self.ev_tree.tag_configure("Error", foreground=DANGER)
        self.ev_tree.tag_configure("Warning", foreground=WARNING)
        self.ev_tree.tag_configure("Information", foreground=TEXT)

        sb = ttk.Scrollbar(left, orient=tk.VERTICAL, command=self.ev_tree.yview)
        self.ev_tree.configure(yscrollcommand=sb.set)
        self.ev_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        self.ev_tree.bind("<<TreeviewSelect>>", self.on_select_event)
        paned.add(left, minsize=480)

        right = tk.Frame(paned, bg=PANEL, padx=14, pady=12)
        btn_bar = tk.Frame(right, bg=PANEL)
        btn_bar.pack(fill=tk.X, pady=(0, 8))

        tk.Button(btn_bar, text="+ Save Fix for Event", command=self.open_add_fix_dialog,
                  bg="#242c3c", fg=ACCENT, font=("Segoe UI", 9),
                  relief=tk.FLAT, padx=10, pady=3, cursor="hand2").pack(side=tk.LEFT)

        tk.Button(btn_bar, text="Find Fix in Lookup", command=self.lookup_selected_event,
                  bg=ACCENT, fg="#0b1120", font=("Segoe UI", 9, "bold"),
                  relief=tk.FLAT, padx=10, pady=3, cursor="hand2").pack(side=tk.LEFT, padx=(8, 0))

        self.ev_detail_text = tk.Text(right, bg=PANEL, fg=TEXT, wrap=tk.WORD,
                                      relief=tk.FLAT, font=("Consolas", 9),
                                      state=tk.DISABLED, padx=4, pady=4)
        self.ev_detail_text.pack(fill=tk.BOTH, expand=True)
        paned.add(right, minsize=340)

    def _ev_preset(self, channel: str, event_id: str) -> None:
        self.ev_channel_var.set(channel)
        self.ev_filter_var.set(event_id)
        self.ev_level_var.set("ALL")
        self.fetch_events()

    def _render_event_rows(self) -> None:
        for item in self.ev_tree.get_children():
            self.ev_tree.delete(item)

        level_filter = self.ev_level_var.get()
        shown = 0
        first_iid = None

        for idx, ev in enumerate(self.ev_rows):
            lvl = ev.get("level", "")
            if level_filter != "ALL" and lvl.lower() != level_filter.lower():
                continue
            tag = lvl if lvl in ("Error", "Warning", "Information") else "Information"
            iid = str(idx)
            self.ev_tree.insert(
                "", tk.END, iid=iid,
                values=(ev["time"], ev["id"], lvl, ev["source"]),
                tags=(tag,)
            )
            if first_iid is None:
                first_iid = iid
            shown += 1

        if first_iid is not None:
            self.ev_tree.selection_set(first_iid)
            self.ev_tree.see(first_iid)
            self.on_select_event()
        self.status_var.set(f"Showing {shown} of {len(self.ev_rows)} loaded event(s).")

    def lookup_selected_event(self) -> None:
        """Jump from the selected Event Log row directly to Error Lookup."""
        sel = self.ev_tree.selection()
        if not sel:
            messagebox.showinfo("No Event Selected", "Select an event log entry first.")
            return

        ev = self.ev_rows[int(sel[0])]
        query = extract_lookup_query(ev.get("id", ""), ev.get("raw", ""))

        # Switch to Error Lookup and filter
        self.os_var.set("ALL")
        self.notebook.select(self.lookup_tab)
        self.search_var.set(query)  # triggers load_errors() via trace_add

        items = self.tree.get_children()
        if items:
            first = items[0]
            self.tree.selection_set(first)
            self.tree.focus(first)
            self.tree.see(first)
            self.show_details()
            self.status_var.set(f"Matched '{query}' in Error Lookup.")
        else:
            self.status_var.set(f"No entry for '{query}' yet. Click '+ Add Error' to save it.")

    def fetch_events(self) -> None:
        channel = self.ev_channel_var.get().strip() or "Security"
        filt = self.ev_filter_var.get().strip()
        self.status_var.set(f"Querying {channel} events (filter: {filt or 'ALL'})...")

        def worker() -> None:
            is_win = platform.system().lower() == "windows"
            rows: list[dict] = []
            error_msg = ""

            if is_win:
                cmd = ["wevtutil", "qe", channel, "/c:40", "/rd:true", "/f:text"]
                if filt.isdigit():
                    cmd += [f"/q:*[System[(EventID={filt})]]"]
                try:
                    proc = subprocess.run(
                        cmd, capture_output=True, text=True, timeout=20,
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                    )
                    if proc.returncode != 0 and proc.stderr.strip():
                        error_msg = proc.stderr.strip()
                    else:
                        blocks = proc.stdout.split("Event[")
                        for blk in blocks[1:]:
                            ev = {"time": "", "id": "", "level": "", "source": channel, "raw": "Event[" + blk.strip()}
                            for line in blk.splitlines():
                                s = line.strip()
                                if s.startswith("Date:"):
                                    ev["time"] = s.split(":", 1)[1].strip()[:19]
                                elif s.startswith("Event ID:"):
                                    ev["id"] = s.split(":", 1)[1].strip()
                                elif s.startswith("Level:"):
                                    ev["level"] = s.split(":", 1)[1].strip()
                                elif s.startswith("Source:"):
                                    ev["source"] = s.split(":", 1)[1].strip()
                            if not filt or filt.isdigit() or filt.lower() in ev["raw"].lower():
                                rows.append(ev)
                except Exception as exc:
                    error_msg = str(exc)
            else:
                cmd = ["journalctl", "-n", "50", "--no-pager"]
                try:
                    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
                    for line in proc.stdout.splitlines():
                        if not filt or filt.lower() in line.lower():
                            rows.append({"time": line[:15], "id": "SYS", "level": "Information", "source": "journalctl", "raw": line})
                except Exception as exc:
                    error_msg = str(exc)

            def apply_ui() -> None:
                self.ev_rows = rows
                if error_msg:
                    for item in self.ev_tree.get_children():
                        self.ev_tree.delete(item)
                    self.ev_detail_text.configure(state=tk.NORMAL)
                    self.ev_detail_text.delete("1.0", tk.END)
                    self.ev_detail_text.insert(
                        tk.END,
                        f"Could not read {channel} log:\n{error_msg}\n\n"
                        "Note: Reading Windows Security logs requires running as Administrator."
                    )
                    self.ev_detail_text.configure(state=tk.DISABLED)
                    self.status_var.set("Event query failed (check permissions).")
                else:
                    self._render_event_rows()
                    self.status_var.set(f"Loaded {len(rows)} event(s) from {channel}.")

            self.root.after(0, apply_ui)

        threading.Thread(target=worker, daemon=True).start()

    def on_select_event(self, _event=None) -> None:
        sel = self.ev_tree.selection()
        if not sel:
            return
        idx = int(sel[0])
        if idx >= len(self.ev_rows):
            return
        ev = self.ev_rows[idx]

        saved_fixes = self.conn.execute(
            "SELECT title, steps FROM event_solutions WHERE event_id = ? ORDER BY id DESC",
            (str(ev["id"]),)
        ).fetchall()

        self.ev_detail_text.configure(state=tk.NORMAL)
        self.ev_detail_text.delete("1.0", tk.END)
        self.ev_detail_text.insert(tk.END, ev["raw"])
        if saved_fixes:
            self.ev_detail_text.insert(tk.END, "\n\n--- SAVED FIXES ---\n")
            for title, steps in saved_fixes:
                self.ev_detail_text.insert(tk.END, f"\n[{title}]\n{steps}\n")
        self.ev_detail_text.configure(state=tk.DISABLED)

    def open_add_fix_dialog(self) -> None:
        win = tk.Toplevel(self.root)
        win.title("Save Fix for Event ID")
        win.geometry("460x420")
        win.configure(bg=BG)
        win.grab_set()

        default_eid = ""
        default_prov = ""
        sel = self.ev_tree.selection()
        if sel:
            ev = self.ev_rows[int(sel[0])]
            default_eid = str(ev["id"])
            default_prov = str(ev["source"])

        def row(label: str, default: str = "") -> tk.Entry:
            tk.Label(win, text=label, bg=BG, fg=MUTED, anchor=tk.W,
                     font=("Segoe UI", 9)).pack(fill=tk.X, padx=14, pady=(8, 2))
            e = tk.Entry(win, bg=INPUT_BG, fg=TEXT, insertbackground=TEXT, relief=tk.FLAT,
                         highlightthickness=1, highlightbackground=BORDER, highlightcolor=ACCENT,
                         font=("Segoe UI", 9))
            e.insert(0, default)
            e.pack(fill=tk.X, padx=14, ipady=4)
            return e

        f_eid = row("Event ID (e.g., 4625 or 0x80072EE7)", default_eid)
        f_prov = row("Provider / Source", default_prov)
        f_title = row("Fix Title")

        tk.Label(win, text="Steps:", bg=BG, fg=MUTED, anchor=tk.W,
                 font=("Segoe UI", 9)).pack(fill=tk.X, padx=14, pady=(8, 2))
        steps_box = tk.Text(win, height=7, bg=INPUT_BG, fg=TEXT, insertbackground=TEXT, relief=tk.FLAT,
                            highlightthickness=1, highlightbackground=BORDER, highlightcolor=ACCENT,
                            font=("Segoe UI", 9), padx=6, pady=6)
        steps_box.pack(fill=tk.BOTH, expand=True, padx=14)

        def save() -> None:
            eid = f_eid.get().strip()
            if eid.lower().startswith("0x"):
                eid = "0x" + eid[2:].upper()
            title = f_title.get().strip()
            steps = steps_box.get("1.0", tk.END).strip()
            if not eid or not title or not steps:
                messagebox.showwarning("Missing Info", "Fill in Event ID, Title, and Steps.", parent=win)
                return
            try:
                self.conn.execute(
                    "INSERT INTO event_solutions (event_id, provider, title, steps) VALUES (?, ?, ?, ?)",
                    (eid, f_prov.get().strip(), title, steps),
                )
                self.conn.commit()
            except sqlite3.Error as exc:
                messagebox.showerror("Database Error", f"Could not save fix for {eid}:\n{exc}", parent=win)
                return
            win.destroy()
            self.on_select_event()
            self.status_var.set(f"Saved fix for Event ID {eid}.")

        tk.Button(win, text="Save Fix", command=save,
                  bg=ACCENT, fg="#0b1120", font=("Segoe UI", 9, "bold"),
                  relief=tk.FLAT, pady=7, cursor="hand2").pack(fill=tk.X, padx=14, pady=12)


if __name__ == "__main__":
    root = tk.Tk()
    app = VyperSupportGUI(root)
    root.mainloop()