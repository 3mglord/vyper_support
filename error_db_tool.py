import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).parent / "vyper_errors.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS errors (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    os TEXT NOT NULL,
    code TEXT NOT NULL,
    name TEXT NOT NULL,
    category TEXT NOT NULL,
    summary TEXT NOT NULL,
    UNIQUE(os, code)
);

CREATE TABLE IF NOT EXISTS solutions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    error_id INTEGER NOT NULL,
    step_order INTEGER NOT NULL,
    description TEXT NOT NULL,
    FOREIGN KEY (error_id) REFERENCES errors(id) ON DELETE CASCADE
);
"""

SEED_DATA = [
    ("WIN", "0x80070005", "E_ACCESSDENIED", "Permissions",
     "Insufficient permissions for an update, file, or registry operation.",
     [
         "Run Command Prompt / PowerShell as Administrator and retry.",
         "Check folder or registry permissions (ACL) for your user account.",
         "Temporarily pause third-party antivirus/security software during the operation.",
         "Run 'sfc /scannow' to repair corrupted system files."
     ]),
    ("WIN", "0x80070002", "ERROR_FILE_NOT_FOUND", "Windows Update",
     "Missing update cache files or a broken file path.",
     [
         "Restart the Windows Update service (services.msc -> Windows Update).",
         "Stop Windows Update, rename C:\\Windows\\SoftwareDistribution to .old, then restart it.",
         "Run 'DISM /Online /Cleanup-Image /RestoreHealth' followed by 'sfc /scannow'."
     ]),
    ("LNX", "EACCES", "Permission denied", "Permissions",
     "Current user lacks read/write/execute permission on the target.",
     [
         "Check ownership and permissions with 'ls -la <path>'.",
         "Adjust permissions with 'chmod' or ownership with 'chown' as needed.",
         "Re-run the command with 'sudo' if elevated privileges are legitimately required."
     ]),
    ("LNX", "EADDRINUSE", "Address already in use", "Networking",
     "Another process is already bound to the requested IP/port.",
     [
         "Identify the process using the port: 'ss -tulpn | grep :<port>'.",
         "Stop or restart the conflicting service.",
         "Alternatively, configure your app to bind to a different port."
     ]),
]


def init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    for os_name, code, name, category, summary, steps in SEED_DATA:
        cur = conn.execute(
            "INSERT OR IGNORE INTO errors (os, code, name, category, summary) VALUES (?, ?, ?, ?, ?)",
            (os_name, code, name, category, summary),
        )
        if cur.rowcount == 1:
            error_id = cur.lastrowid
            conn.executemany(
                "INSERT INTO solutions (error_id, step_order, description) VALUES (?, ?, ?)",
                [(error_id, idx, text) for idx, text in enumerate(steps, start=1)],
            )
    conn.commit()


def lookup(conn: sqlite3.Connection, query: str) -> None:
    pattern = f"%{query.strip()}%"
    rows = conn.execute(
        """
        SELECT id, os, code, name, category, summary
        FROM errors
        WHERE UPPER(code) LIKE UPPER(?) OR UPPER(name) LIKE UPPER(?)
        ORDER BY CASE WHEN UPPER(code) = UPPER(?) THEN 0 ELSE 1 END, code
        """,
        (pattern, pattern, query.strip()),
    ).fetchall()

    if not rows:
        print(f"\nNo match found for '{query}'. Type 'add' to save it.\n")
        return

    for err_id, os_name, code, name, category, summary in rows:
        print(f"\n[{os_name}] {code} — {name} ({category})")
        print(f"Cause: {summary}")
        print("Possible Solutions:")
        steps = conn.execute(
            "SELECT step_order, description FROM solutions WHERE error_id = ? ORDER BY step_order",
            (err_id,),
        ).fetchall()
        for step_order, desc in steps:
            print(f"  {step_order}. {desc}")
    print()


def list_errors(conn: sqlite3.Connection, os_filter: str | None = None) -> None:
    if os_filter:
        rows = conn.execute(
            "SELECT os, code, name, category FROM errors WHERE UPPER(os) = UPPER(?) ORDER BY os, code",
            (os_filter,),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT os, code, name, category FROM errors ORDER BY os, code"
        ).fetchall()

    if not rows:
        print(f"\nNo error codes found{f' for {os_filter.upper()}' if os_filter else ''}.\n")
        return

    print(f"\nStored Error Codes ({len(rows)}):")
    for os_name, code, name, category in rows:
        print(f"  [{os_name}] {code:<14} — {name} ({category})")
    print()


def add_error(conn: sqlite3.Connection) -> None:
    print("\n--- Add New Error Code ---")
    os_name = input("OS (WIN / LNX / NET): ").strip().upper()
    if os_name not in {"WIN", "LNX", "NET"}:
        print("Cancelled: OS must be WIN, LNX, or NET.\n")
        return

    code = input("Error code (e.g., 0x80070035): ").strip()
    name = input("Short name (e.g., ERROR_BAD_NETPATH): ").strip()
    category = input("Category (e.g., Networking): ").strip()
    summary = input("Cause / Summary: ").strip()

    if not all([code, name, category, summary]):
        print("Cancelled: all fields are required.\n")
        return

    print("Enter solution steps one per line (leave blank and press Enter when done):")
    steps: list[str] = []
    while True:
        step = input(f"  Step {len(steps) + 1}: ").strip()
        if not step:
            break
        steps.append(step)

    if not steps:
        print("Cancelled: add at least one solution step.\n")
        return

    try:
        cur = conn.execute(
            "INSERT INTO errors (os, code, name, category, summary) VALUES (?, ?, ?, ?, ?)",
            (os_name, code, name, category, summary),
        )
        error_id = cur.lastrowid
        conn.executemany(
            "INSERT INTO solutions (error_id, step_order, description) VALUES (?, ?, ?)",
            [(error_id, idx, text) for idx, text in enumerate(steps, start=1)],
        )
        conn.commit()
        print(f"\nSaved [{os_name}] {code} with {len(steps)} solution(s).\n")
    except sqlite3.IntegrityError:
        print(f"\n[{os_name}] {code} already exists in the database.\n")


def main() -> None:
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("PRAGMA foreign_keys = ON;")
        init_db(conn)
        print("=== Vyper Support System ===")
        print("Commands: <error code> to look up | 'list [WIN/LNX/NET]' | 'add' | 'q' to quit.\n")
        while True:
            try:
                raw = input("vyper> ").strip()
            except (KeyboardInterrupt, EOFError):
                print()
                break
            if not raw:
                continue
            low = raw.lower()
            if low in {"q", "quit", "exit"}:
                break
            elif low == "add":
                add_error(conn)
            elif low == "list":
                list_errors(conn)
            elif low.startswith("list "):
                list_errors(conn, raw.split(maxsplit=1)[1].strip())
            else:
                lookup(conn, raw)


if __name__ == "__main__":
    main()