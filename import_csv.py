import csv
import sqlite3
from pathlib import Path

BASE_DIR = Path(__file__).parent
DB_PATH = BASE_DIR / "vyper_errors.db"
CSV_PATH = BASE_DIR / "data" / "linux_net_errors.csv"


def import_errors_from_csv(csv_path: Path = CSV_PATH) -> None:
    if not csv_path.exists():
        print(f"[ERROR] File not found: {csv_path}")
        return

    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA foreign_keys = ON;")

    added = 0
    skipped = 0

    with open(csv_path, mode="r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            os_name = (row.get("os") or "").strip().upper()
            code = (row.get("code") or "").strip()
            name = (row.get("name") or "").strip()
            category = (row.get("category") or "").strip()
            summary = (row.get("summary") or "").strip()
            steps = [s.strip() for s in (row.get("steps") or "").split("|") if s.strip()]

            if not all([os_name, code, name, category, summary]) or not steps:
                skipped += 1
                continue

            existing = conn.execute(
                "SELECT id FROM errors WHERE UPPER(os) = ? AND UPPER(code) = ?",
                (os_name, code.upper()),
            ).fetchone()

            if existing:
                skipped += 1
                continue

            cur = conn.execute(
                "INSERT INTO errors (os, code, name, category, summary) VALUES (?, ?, ?, ?, ?)",
                (os_name, code, name, category, summary),
            )
            error_id = cur.lastrowid
            conn.executemany(
                "INSERT INTO solutions (error_id, step_order, description) VALUES (?, ?, ?)",
                [(error_id, i, step) for i, step in enumerate(steps, start=1)],
            )
            added += 1

    conn.commit()
    conn.close()
    print(f"Done! Added {added} new error code(s), skipped {skipped} duplicate(s).")


if __name__ == "__main__":
    import_errors_from_csv()