import argparse
import json
import os
import platform
import sqlite3
import subprocess
from datetime import datetime, timezone
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
DB_PATH = DATA_DIR / "field_logs.db"


def init_db(db_path: Path) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(db_path) as conn:
        conn.execute("""
        CREATE TABLE IF NOT EXISTS scans (
            scan_id INTEGER PRIMARY KEY AUTOINCREMENT,
            hostname TEXT NOT NULL,
            os_type TEXT NOT NULL,
            collected_at TEXT NOT NULL,
            hours_back INTEGER NOT NULL,
            filter_desc TEXT DEFAULT '',
            tech_note TEXT DEFAULT ''
        )
        """)
        conn.execute("""
        CREATE TABLE IF NOT EXISTS events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            scan_id INTEGER NOT NULL,
            time_created TEXT,
            log_name TEXT,
            level INTEGER,
            level_name TEXT,
            provider TEXT,
            event_id INTEGER,
            record_id INTEGER,
            message TEXT,
            UNIQUE(log_name, record_id),
            FOREIGN KEY(scan_id) REFERENCES scans(scan_id)
        )
        """)
        conn.execute("""
        CREATE TABLE IF NOT EXISTS solutions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            event_id INTEGER,
            provider TEXT,
            title TEXT NOT NULL,
            fix_steps TEXT NOT NULL,
            added_at TEXT NOT NULL
        )
        """)
        conn.execute("CREATE INDEX IF NOT EXISTS idx_events_time ON events(time_created)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_events_level ON events(level_name)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_events_eid ON events(event_id)")
        conn.commit()


def fetch_windows_events(
    hours_back: int = 0,
    logs: tuple = ("System", "Application"),
    levels: tuple = (1, 2),
    event_ids: list[int] | None = None,
) -> list[dict]:
    log_list = ",".join(f"'{name}'" for name in logs)
    filter_lines = [f"LogName = @({log_list})"]

    if levels:
        lvl_list = ",".join(str(l) for l in levels)
        filter_lines.append(f"Level = @({lvl_list})")
    if event_ids:
        id_list = ",".join(str(i) for i in event_ids)
        filter_lines.append(f"Id = @({id_list})")
    if hours_back > 0:
        filter_lines.append(f"StartTime = (Get-Date).AddHours(-{hours_back})")

    filter_str = "; ".join(filter_lines)

    ps_script = f"""
    $filter = @{{ {filter_str} }}
    try {{
        $events = Get-WinEvent -FilterHashtable $filter -ErrorAction Stop | Select-Object `
            @{{Name='time_created'; Expression={{$_.TimeCreated.ToUniversalTime().ToString('o')}}}},
            @{{Name='log_name'; Expression={{$_.LogName}}}},
            @{{Name='level'; Expression={{$_.Level}}}},
            @{{Name='level_name'; Expression={{$_.LevelDisplayName}}}},
            @{{Name='provider'; Expression={{$_.ProviderName}}}},
            @{{Name='event_id'; Expression={{$_.Id}}}},
            @{{Name='record_id'; Expression={{$_.RecordId}}}},
            @{{Name='message'; Expression={{$_.Message}}}}
        if ($events) {{
            @($events) | ConvertTo-Json -Depth 3 -Compress
        }} else {{
            '[]'
        }}
    }} catch {{
        if ($_.FullyQualifiedErrorId -like '*NoMatchingEventsFound*') {{
            '[]'
        }} else {{
            throw
        }}
    }}
    """
    cmd = ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_script]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=90)
    if result.returncode != 0:
        raise RuntimeError(f"PowerShell failed: {result.stderr.strip()}")
    raw = result.stdout.strip()
    if not raw:
        return []
    data = json.loads(raw)
    events = data if isinstance(data, list) else [data]
    events.sort(key=lambda x: x.get("time_created") or "", reverse=True)
    return events


def fetch_linux_events(hours_back: int = 0, mode: str = "errors") -> list[dict]:
    cmd = ["journalctl", "-o", "json", "--no-pager"]
    if hours_back > 0:
        cmd += ["--since", f"{hours_back} hours ago"]

    if mode == "errors":
        cmd += ["-p", "err"]
    elif mode == "logins":
        cmd += ["-u", "ssh", "-u", "sshd", "-u", "systemd-logind"]

    result = subprocess.run(cmd, capture_output=True, text=True, timeout=90)
    if result.returncode != 0:
        raise RuntimeError(f"journalctl failed: {result.stderr.strip()}")

    events = []
    for idx, line in enumerate(result.stdout.splitlines(), start=1):
        if not line.strip():
            continue
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            continue

        ts_usec = entry.get("__REALTIME_TIMESTAMP")
        if ts_usec:
            dt = datetime.fromtimestamp(int(ts_usec) / 1_000_000, tz=timezone.utc).isoformat()
        else:
            dt = ""

        prio = int(entry.get("PRIORITY", 6))
        lvl_map = {0: "Emergency", 1: "Alert", 2: "Critical", 3: "Error", 4: "Warning", 5: "Notice", 6: "Info", 7: "Debug"}
        events.append({
            "time_created": dt,
            "log_name": "journald" if mode != "logins" else "auth",
            "level": prio,
            "level_name": lvl_map.get(prio, str(prio)),
            "provider": entry.get("SYSLOG_IDENTIFIER") or entry.get("_COMM") or "system",
            "event_id": 0,
            "record_id": int(entry.get("__CURSOR", str(idx)).encode("utf-8").__hash__() & 0x7FFFFFFF),
            "message": str(entry.get("MESSAGE", "")),
        })

    events.sort(key=lambda x: x.get("time_created") or "", reverse=True)
    return events


def save_events(
    db_path: Path,
    events: list[dict],
    hours_back: int,
    filter_desc: str = "",
    tech_note: str = "",
) -> tuple[int, int]:
    hostname = platform.node() or os.environ.get("COMPUTERNAME", "UNKNOWN")
    os_type = platform.system()
    collected_at = datetime.now(timezone.utc).isoformat()
    inserted = 0

    with sqlite3.connect(db_path) as conn:
        cur = conn.execute(
            "INSERT INTO scans (hostname, os_type, collected_at, hours_back, filter_desc, tech_note) VALUES (?, ?, ?, ?, ?, ?)",
            (hostname, os_type, collected_at, hours_back, filter_desc, tech_note),
        )
        scan_id = cur.lastrowid

        for ev in events:
            res = conn.execute(
                """
                INSERT OR IGNORE INTO events
                    (scan_id, time_created, log_name, level, level_name, provider, event_id, record_id, message)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    scan_id,
                    ev.get("time_created"),
                    ev.get("log_name"),
                    ev.get("level"),
                    ev.get("level_name"),
                    ev.get("provider"),
                    ev.get("event_id"),
                    ev.get("record_id"),
                    ev.get("message") or "",
                ),
            )
            if res.rowcount > 0:
                inserted += 1

        conn.commit()
    return scan_id, inserted


def main() -> None:
    parser = argparse.ArgumentParser(description="Offline Cross-Platform Log Collector into SQLite.")
    parser.add_argument("--hours", type=int, default=48, help="Hours back (0 = all history)")
    parser.add_argument("--all", action="store_true", help="Pull all available history")
    parser.add_argument("--mode", choices=["errors", "logins", "custom"], default="errors", help="Preset filter mode")
    parser.add_argument("--logs", nargs="+", default=None, help="Windows log names (e.g. System Application Security)")
    parser.add_argument("--event-id", type=int, nargs="+", default=None, help="Specific Windows Event IDs (e.g. 4624 4625)")
    parser.add_argument("--note", type=str, default="", help="Optional technician note")
    parser.add_argument("--db", type=str, default=str(DB_PATH), help="Path to SQLite DB")
    args = parser.parse_args()

    hours = 0 if args.all else args.hours
    db_path = Path(args.db)
    init_db(db_path)

    os_type = platform.system()
    if os_type == "Windows":
        if args.mode == "logins":
            logs = tuple(args.logs) if args.logs else ("Security",)
            levels = ()
            eids = args.event_id if args.event_id else [4624, 4625]
        elif args.mode == "custom":
            logs = tuple(args.logs) if args.logs else ("System", "Application")
            levels = ()
            eids = args.event_id
        else:
            logs = tuple(args.logs) if args.logs else ("System", "Application")
            levels = (1, 2)
            eids = args.event_id

        events = fetch_windows_events(hours_back=hours, logs=logs, levels=levels, event_ids=eids)
        filter_desc = f"mode={args.mode}, logs={logs}, event_ids={eids}"
    else:
        events = fetch_linux_events(hours_back=hours, mode=args.mode)
        filter_desc = f"mode={args.mode}"

    scan_id, inserted = save_events(db_path, events, hours_back=hours, filter_desc=filter_desc, tech_note=args.note)
    print(f"[+] Scan #{scan_id} ({os_type}) complete. Found {len(events)}, inserted {inserted} new events.")


if __name__ == "__main__":
    main()