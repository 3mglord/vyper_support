import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).parent / "vyper_errors.db"

ERROR_ENTRIES = [
    {
        "os": "WIN",
        "code": "0xC004C003",
        "name": "SL_E_CHPA_PRODUCT_KEY_BLOCKED",
        "category": "Activation / Licensing",
        "summary": (
            "The activation server determined that the specified Windows product key "
            "is blocked, invalid, or does not match the installed edition."
        ),
        "steps": [
            "Verify the installed Windows edition in Settings > System > About matches your license.",
            "Run the Activation Troubleshooter in Settings > System > Activation.",
            "Enter a valid, genuine product key or sign in with the Microsoft account linked to your digital license.",
            "Check internet connectivity and date/time sync before retrying activation.",
        ],
    },
    {
        "os": "WIN",
        "code": "27",
        "name": "TPM_INITIALIZATION_FAILED",
        "category": "Boot / Security Hardware",
        "summary": (
            "The Trusted Platform Module (TPM) chip failed to initialize properly. "
            "This can happen during boot, after sleep/hibernate, or from a brief power glitch."
        ),
        "steps": [
            "Perform a full shutdown: turn off the PC, wait 10–15 seconds, and power it back on.",
            "If it persists, enter BIOS/UEFI settings and confirm TPM (fTPM / PTT) is enabled.",
            "Update the motherboard BIOS/UEFI and chipset drivers from the manufacturer.",
            "Check tpm.msc in Windows to verify the TPM status shows 'Ready for use'.",
        ],
    },
]

EVENT_SOLUTIONS = [
    {
        "event_id": "0xC004C003",
        "provider": "Microsoft-Windows-Security-SPP",
        "title": "Windows Product Key Blocked / Invalid",
        "steps": (
            "1. Confirm the installed Windows edition matches your license.\n"
            "2. Run the Activation Troubleshooter (Settings > System > Activation).\n"
            "3. Enter a valid product key or sign into your linked Microsoft account."
        ),
    },
    {
        "event_id": "27",
        "provider": "TPM",
        "title": "TPM Chip Initialization Failed",
        "steps": (
            "1. Shut down completely, wait 10–15 seconds, and power back on.\n"
            "2. Check BIOS/UEFI to ensure TPM (fTPM / PTT) is enabled.\n"
            "3. Update BIOS/chipset drivers and verify status in tpm.msc."
        ),
    },
]


def main() -> None:
    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA foreign_keys = ON;")

    # Seed into Error Lookup (errors + solutions)
    for entry in ERROR_ENTRIES:
        existing = conn.execute(
            "SELECT id FROM errors WHERE UPPER(os) = ? AND UPPER(code) = ?",
            (entry["os"].upper(), entry["code"].upper()),
        ).fetchone()

        if existing:
            print(f"[SKIP] [{entry['os']}] {entry['code']} already exists in errors.")
            continue

        cur = conn.execute(
            "INSERT INTO errors (os, code, name, category, summary) VALUES (?, ?, ?, ?, ?)",
            (entry["os"], entry["code"], entry["name"], entry["category"], entry["summary"]),
        )
        error_id = cur.lastrowid
        conn.executemany(
            "INSERT INTO solutions (error_id, step_order, description) VALUES (?, ?, ?)",
            [(error_id, i, step) for i, step in enumerate(entry["steps"], start=1)],
        )
        print(f"[ADD]  [{entry['os']}] {entry['code']} — {entry['name']}")

    # Seed into Event Logs (event_solutions)
    for ev in EVENT_SOLUTIONS:
        existing = conn.execute(
            "SELECT id FROM event_solutions WHERE event_id = ? AND title = ?",
            (ev["event_id"], ev["title"]),
        ).fetchone()

        if existing:
            print(f"[SKIP] Event solution '{ev['event_id']}' already exists.")
            continue

        conn.execute(
            "INSERT INTO event_solutions (event_id, provider, title, steps) VALUES (?, ?, ?, ?)",
            (ev["event_id"], ev["provider"], ev["title"], ev["steps"]),
        )
        print(f"[ADD]  Event solution for {ev['event_id']} ({ev['provider']})")

    conn.commit()
    conn.close()
    print("Done seeding vyper_errors.db.")


if __name__ == "__main__":
    main()