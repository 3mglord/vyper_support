import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).parent / "vyper_errors.db"

FIELD_ERRORS = [
    # --- FIRE ALARM (Gent Vigilon, Cooper/Eaton, Conventional/Addressable) ---
    ("FIRE", "EARTH_FLT", "Negative/Positive Earth Fault", "Fire Alarm",
     "Leakage path between loop cabling/device shield and earth.",
     [
         "Isolate which loop is reporting the fault and check for recent wiring changes or water ingress.",
         "Split the loop into radial sections (halve the run) to narrow down the faulty leg.",
         "Disconnect field devices/interface modules one segment at a time and test insulation resistance with a multimeter (power down before testing).",
         "Repair pinched insulation, corroded back-boxes, or damp connectors, then run loop repair/reset."
     ]),
    ("FIRE", "NVM_RO", "NVM is Read Only (Gent Vigilon)", "Fire Alarm",
     "Panel non-volatile memory is write-protected by the back-panel jumper.",
     [
         "Power down the panel safely if required by site procedure, or access the main board carefully.",
         "Locate the NVM write-protect jumper on the back panel and move it from Protected to Unprotected to make config/label changes.",
         "Save labels/configuration changes, then return the jumper to Protected afterward."
     ]),
    ("FIRE", "NVM_CARD", "NVM Fault at Card", "Fire Alarm",
     "Corrupted or unseated loop card / memory module fault (e.g., Gent Vigilon card fault).",
     [
         "Power down the panel (mains and battery) before touching the card.",
         "Reseat the flagged loop card securely in its slot and inspect the connector pins.",
         "Power back up and reload the site configuration if the fault persists.",
         "Replace the faulty loop card if the NVM error returns."
     ]),
    ("FIRE", "WIRE_CHG", "Wire Change at Device", "Fire Alarm",
     "Unexpected resistance or topology change detected on an addressable loop.",
     [
         "Inspect the flagged device and the adjacent devices immediately before and after it.",
         "Check for loose loop terminals, damaged isolators, or uncommissioned spur wiring.",
         "Perform a loop repair/learn once the physical wiring is confirmed secure."
     ]),
    ("FIRE", "OPEN_CCT", "Open Circuit on Loop/Zone", "Fire Alarm",
     "Break in loop wiring, missing End-of-Line (EOL) resistor, or disconnected device.",
     [
         "For conventional zones, verify the EOL resistor/capacitor is fitted at the last device.",
         "For addressable loops, check continuity on both + and - legs from the panel.",
         "Inspect recent ceiling/maintenance work areas for cut or disconnected cables."
     ]),
    ("FIRE", "PSU_BAT", "Battery / Charger Fault", "Fire Alarm",
     "Standby batteries are discharged, disconnected, aging, or the charger voltage is out of range.",
     [
         "Check battery terminal leads and inline fuses for corrosion or looseness.",
         "Measure charging voltage across the disconnected leads (typically ~27.2–27.6V DC on 24V panels).",
         "Load-test the batteries; replace as a matched pair if they fail under load."
     ]),

    # --- CCTV / NVR (Hikvision, Dahua, Uniview, Provision-ISR) ---
    ("CCTV", "HDD_ERR", "HDD Error / Abnormal / No Disk", "CCTV/NVR",
     "NVR hard drive is uninitialized, disconnected, failing, or experiencing power drop.",
     [
         "Check HDD status in Storage/SMART menu on the NVR.",
         "Power down the NVR, reseat both SATA data and power cables, and boot back up.",
         "If it is a new drive, initialize/format it from the NVR Storage menu.",
         "If SMART shows bad sectors or clicking sounds, replace with a surveillance-rated drive (e.g., WD Purple / SkyHawk)."
     ]),
    ("CCTV", "NET_OFF", "Camera Offline / Network Unreachable", "CCTV/NVR",
     "NVR lost IP connectivity or PoE power to the camera.",
     [
         "Check link/PoE LEDs on the NVR back panel or PoE switch port.",
         "Test the camera's IP with ping or a discovery tool (SADP / ConfigTool / NetWatch).",
         "Verify the camera and NVR are on the same subnet and there is no IP conflict.",
         "Test the cable run with a LAN tester and inspect RJ45 crimps for oxidation."
     ]),
    ("CCTV", "PWD_ERR", "Username / Password Incorrect (IPC)", "CCTV/NVR",
     "Camera authentication credentials do not match the NVR channel settings.",
     [
         "Update the camera password inside the NVR Channel Management menu.",
         "Confirm the camera isn't locked out from repeated failed login attempts (wait 15–30 min or reboot).",
         "If credentials are unknown, reset the camera via SADP/ConfigTool or the hardware reset button."
     ]),
    ("CCTV", "NO_VIDEO", "No Video / Video Loss", "CCTV/NVR",
     "No active video stream reaching the NVR or DVR channel.",
     [
         "For analogue cameras, check BNC connectors, baluns, and 12V DC power supply voltage under load.",
         "For IP cameras, confirm the stream URL/RTSP port and ONVIF protocol are enabled.",
         "Swap the camera onto a known-working port/channel to isolate camera vs. cable/port fault."
     ]),
    ("CCTV", "TIME_SYNC", "Time Drift / Playback Mismatch", "CCTV/NVR",
     "NVR or camera system clock is out of sync, causing missed or misaligned playback.",
     [
         "Configure NTP server sync on the NVR (e.g., pool.ntp.org or local gateway NTP).",
         "Verify the correct time zone (GMT+0 for Accra) and disable DST if not applicable.",
         "Sync camera time to the NVR via the NVR system settings."
     ]),

    # --- ACCESS CONTROL & INTERCOMS ---
    ("ACS", "DOOR_FORCED", "Door Forced Open Alarm", "Access Control",
     "Magnetic contact opened without a valid card swipe, PIN, or push-to-exit trigger.",
     [
         "Check door closer tension so the door latches cleanly every time.",
         "Verify magnetic lock alignment and contact gap so vibration doesn't trip the sensor.",
         "Confirm the Push-to-Exit button is wired to the controller's REX input (not just breaking lock power)."
     ]),
    ("ACS", "CARD_DENY", "Access Denied / Invalid Card", "Access Control",
     "Presented Mifare/EM card is unrecognized, expired, or lacks door group permission.",
     [
         "Check the card number and status (Active/Expired) in the access control software (e.g., ZK BioTime / iVMS).",
         "Confirm the user's Access Level includes this door and current time zone.",
         "Re-sync/upload user data to the controller if the terminal is operating offline."
     ]),
    ("ACS", "MAG_WEAK", "Magnetic Lock Not Holding", "Access Control",
     "Maglock loses holding force or stays unlocked continuously.",
     [
         "Measure DC voltage directly at the maglock terminals (check for voltage drop on long runs).",
         "Check armature plate alignment — it should pivot slightly and sit flush against the magnet.",
         "Verify the relay output (NC/COM for fail-safe maglocks) and backup PSU battery condition."
     ]),
    ("ACS", "TERM_OFF", "Intercom / Attendance Terminal Offline", "Access Control",
     "Door station, indoor monitor, or biometric terminal lost connection to server/VMS.",
     [
         "Verify static IP, subnet mask, gateway, and server IP settings on the device.",
         "Ping the terminal from the management PC/NVR and check for switch port/PoE issues.",
         "Reboot the terminal and confirm there are no duplicate IP addresses on the VLAN."
     ]),
]


def run_seed() -> None:
    if not DB_PATH.exists():
        print("vyper_errors.db not found. Run 'python error_db_tool.py' once first.")
        return

    added = 0
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("PRAGMA foreign_keys = ON;")
        for os_name, code, name, category, summary, steps in FIELD_ERRORS:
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
                added += 1
        conn.commit()
        total = conn.execute("SELECT COUNT(*) FROM errors").fetchone()[0]

    print(f"Field seed complete! Added {added} new error codes. Total in database: {total}")


if __name__ == "__main__":
    run_seed()