import csv
import sqlite3
from pathlib import Path

BASE_DIR = Path(__file__).parent
DB_PATH = BASE_DIR / "vyper_errors.db"
CSV_PATH = BASE_DIR / "data" / "updated_detailed_events.csv"


def clean(val: str | None) -> str:
    return (val or "").strip()


def import_detailed_events(csv_path: Path = CSV_PATH) -> None:
    if not csv_path.exists():
        print(f"[ERROR] File not found: {csv_path}")
        return

    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA foreign_keys = ON;")

    added_errors = 0
    added_events = 0
    skipped = 0

    with open(csv_path, mode="r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            event_id = clean(row.get("Event_ID"))
            if not event_id:
                skipped += 1
                continue

            name = clean(row.get("Event Summary")) or clean(row.get("Event_Summary")) or f"Windows Event {event_id}"
            category = clean(row.get("Category and Subcategory")) or "Windows Security"
            ev_type = clean(row.get("Type"))
            criticality = clean(row.get("Potential_Criticality"))
            desc = clean(row.get("Description"))
            example = clean(row.get("Event Example"))
            url = clean(row.get("URL"))
            legacy_id = clean(row.get("Legacy_Event_ID"))

            # Build cause/summary for Error Lookup
            meta_parts = []
            if ev_type:
                meta_parts.append(f"Type: {ev_type}")
            if criticality:
                meta_parts.append(f"Criticality: {criticality}")
            if legacy_id:
                meta_parts.append(f"Legacy ID: {legacy_id}")
            meta_line = " | ".join(meta_parts)

            summary = desc if desc else (example if example else name)
            if meta_line:
                summary = f"{meta_line}\n{summary}"

            # Build actionable investigation steps
            steps = [
                f"Review the event details in Windows Event Viewer (Security log) for Event ID {event_id}.",
            ]
            if example:
                steps.append(f"Compare against expected log structure: {example[:180].replace(chr(10), ' ').replace(chr(13), ' ')}...")
            if criticality:
                steps.append(f"Assess impact based on criticality level: {criticality}.")
            if url:
                steps.append(f"Reference documentation: {url}")

            # 1. Insert into errors + solutions (Error Lookup tab)
            exists_err = conn.execute(
                "SELECT id FROM errors WHERE UPPER(os) = 'WIN' AND UPPER(code) = ?",
                (event_id.upper(),),
            ).fetchone()

            if not exists_err:
                cur = conn.execute(
                    "INSERT INTO errors (os, code, name, category, summary) VALUES (?, ?, ?, ?, ?)",
                    ("WIN", event_id, name, category, summary),
                )
                err_id = cur.lastrowid
                conn.executemany(
                    "INSERT INTO solutions (error_id, step_order, description) VALUES (?, ?, ?)",
                    [(err_id, i, s) for i, s in enumerate(steps, start=1)],
                )
                added_errors += 1
            else:
                skipped += 1

            # 2. Insert into event_solutions (Event Logs tab)
            exists_ev = conn.execute(
                "SELECT id FROM event_solutions WHERE event_id = ? AND title = ?",
                (event_id, name),
            ).fetchone()

            if not exists_ev:
                conn.execute(
                    "INSERT INTO event_solutions (event_id, provider, title, steps) VALUES (?, ?, ?, ?)",
                    (event_id, "Windows Security", name, "\n".join(f"{i}. {s}" for i, s in enumerate(steps, start=1))),
                )
                added_events += 1

    conn.commit()
    conn.close()
    print(f"Done! Added {added_errors} Error Lookup entries and {added_events} Event Log solutions (skipped {skipped} duplicates).")


if __name__ == "__main__":
    import_detailed_events()