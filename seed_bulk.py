import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).parent / "vyper_errors.db"

BULK_ERRORS = [
    # --- WINDOWS: UPDATE, SYSTEM & PERMISSIONS ---
    ("WIN", "0x80070422", "ERROR_SERVICE_DISABLED", "Windows Update",
     "A required Windows service (such as Windows Update or BITS) is disabled.",
     [
         "Press Win+R, type 'services.msc', and press Enter.",
         "Locate 'Windows Update' and 'Background Intelligent Transfer Service'.",
         "Set Startup Type to 'Manual' or 'Automatic', then click 'Start'.",
         "Retry the update or installation."
     ]),
    ("WIN", "0x8007000E", "E_OUTOFMEMORY", "System/Memory",
     "Insufficient memory or virtual address space to complete the operation.",
     [
         "Close heavy background apps in Task Manager and retry.",
         "Check disk space on C: so the page file can expand.",
         "Increase virtual memory (sysdm.cpl -> Advanced -> Performance Settings).",
         "Restart the machine to clear memory leaks."
     ]),
    ("WIN", "0x80070070", "ERROR_DISK_FULL", "Storage",
     "Not enough free disk space on the target drive (common during updates).",
     [
         "Run Disk Cleanup ('cleanmgr') and select 'Clean up system files'.",
         "Delete temporary files in %TEMP% and C:\\Windows\\Temp.",
         "Free at least 15-20 GB on C: before retrying major Windows feature updates."
     ]),
    ("WIN", "0x800F0922", "CBS_E_INSTALLERS_FAILED", "Windows Update",
     "Update could not connect to Windows Update servers or the System Reserved partition is too small.",
     [
         "Disconnect from any VPN and check internet connectivity.",
         "Ensure .NET Framework 3.5 / 4.8 is enabled in 'Turn Windows features on or off'.",
         "Run 'DISM /Online /Cleanup-Image /RestoreHealth' and 'sfc /scannow'."
     ]),
    ("WIN", "0x80240017", "WU_E_NOT_APPLICABLE", "Windows Update",
     "The update is not applicable to this Windows version or is already installed.",
     [
         "Check your Windows version/build with 'winver'.",
         "Confirm the KB number matches your exact Windows build and architecture (x64).",
         "Check Update History to verify it isn't already installed."
     ]),
    ("WIN", "0xC000007B", "STATUS_INVALID_IMAGE_FORMAT", "App/Runtime",
     "32-bit vs 64-bit DLL mismatch or missing Visual C++ Redistributable.",
     [
         "Reinstall both x86 and x64 Microsoft Visual C++ Redistributables.",
         "Reinstall DirectX End-User Runtime if launching a game or graphics app.",
         "Reinstall the affected application cleanly."
     ]),
    ("WIN", "0xC000021A", "WINLOGON_FATAL_ERROR", "Boot/Crash",
     "Critical Windows subsystem (winlogon.exe or csrss.exe) terminated unexpectedly.",
     [
         "Boot into Windows Recovery Environment (WinRE) -> Troubleshoot -> Startup Repair.",
         "Run 'sfc /scannow' from the Recovery Command Prompt.",
         "Uninstall the most recent Windows update or driver via WinRE."
     ]),
    ("WIN", "0x80070020", "ERROR_SHARING_VIOLATION", "Files/Locks",
     "Another process (often antivirus or backup agent) is currently locking the file.",
     [
         "Close programs that may be accessing the file.",
         "Temporarily pause antivirus real-time scanning and retry.",
         "Reboot into Safe Mode if the file remains locked."
     ]),
    ("WIN", "0x80070490", "ERROR_NOT_FOUND", "Windows Update",
     "Corrupted Component-Based Servicing (CBS) manifest in Windows.",
     [
         "Run 'DISM /Online /Cleanup-Image /RestoreHealth'.",
         "Run 'sfc /scannow' after DISM finishes.",
         "Reset Windows Update components or run the Windows Update Troubleshooter."
     ]),
    ("WIN", "0x80072EE7", "ERROR_WINHTTP_NAME_NOT_RESOLVED", "Networking",
     "DNS failed to resolve the server hostname.",
     [
         "Run 'ipconfig /flushdns' in an elevated Command Prompt.",
         "Verify DNS settings (try 1.1.1.1 or 8.8.8.8 temporarily to test).",
         "Check proxy/VPN settings and C:\\Windows\\System32\\drivers\\etc\\hosts."
     ]),

    # --- WINDOWS: BSOD / STOP CODES ---
    ("WIN", "0x0000000A", "IRQL_NOT_LESS_OR_EQUAL", "BSOD/Driver",
     "A kernel-mode driver attempted to access invalid memory at too high IRQL.",
     [
         "Boot into Safe Mode and roll back recently updated drivers.",
         "Run 'mdsched.exe' (Windows Memory Diagnostic) to test RAM.",
         "Update BIOS/UEFI and chipset drivers from the manufacturer."
     ]),
    ("WIN", "0x0000001E", "KMODE_EXCEPTION_NOT_HANDLED", "BSOD/Kernel",
     "A kernel-mode program generated an unhandled exception.",
     [
         "Update or uninstall recently added drivers or security software.",
         "Run 'sfc /scannow' and 'chkdsk /f /r' on the OS drive.",
         "Inspect C:\\Windows\\Minidump with WinDbg to identify the faulty .sys driver."
     ]),
    ("WIN", "0x00000050", "PAGE_FAULT_IN_NONPAGED_AREA", "BSOD/Memory",
     "Invalid system memory was referenced by a driver, antivirus, or bad RAM.",
     [
         "Test RAM sticks using Windows Memory Diagnostic or MemTest86.",
         "Run 'chkdsk C: /f /r' to check for NTFS/disk corruption.",
         "Temporarily remove third-party antivirus or disk filter drivers."
     ]),
    ("WIN", "0x0000007B", "INACCESSIBLE_BOOT_DEVICE", "BSOD/Boot",
     "Windows lost access to the system boot partition during startup.",
     [
         "Check BIOS/UEFI storage mode (switch between AHCI and RAID/RST if recently changed).",
         "Verify the boot drive is detected in BIOS/UEFI and cables are seated.",
         "Run Startup Repair from WinRE or rebuild BCD using 'bootrec /rebuildbcd'."
     ]),
    ("WIN", "0x0000007E", "SYSTEM_THREAD_EXCEPTION_NOT_HANDLED", "BSOD/Driver",
     "A system thread generated an exception the error handler did not catch.",
     [
         "Boot into Safe Mode and roll back recent GPU, Wi-Fi, or chipset drivers.",
         "Run 'sfc /scannow' and check free space on the system drive.",
         "Test RAM with Windows Memory Diagnostic."
     ]),
    ("WIN", "0x000000D1", "DRIVER_IRQL_NOT_LESS_OR_EQUAL", "BSOD/Driver",
     "A driver (commonly network or GPU) accessed pageable memory improperly.",
     [
         "Update or clean-reinstall the network/Wi-Fi and graphics drivers.",
         "Check Event Viewer or minidump for the exact offending .sys file.",
         "Disable overclocking/XMP if enabled."
     ]),
    ("WIN", "0x000000EF", "CRITICAL_PROCESS_DIED", "BSOD/Kernel",
     "A critical Windows process crashed or was terminated.",
     [
         "Boot into WinRE and run 'sfc /scannow' and 'DISM /Online /Cleanup-Image /RestoreHealth'.",
         "Run System Restore to revert to a prior working restore point.",
         "Check drive health (SMART status) for SSD/HDD failure."
     ]),
    ("WIN", "0x00000116", "VIDEO_TDR_FAILURE", "BSOD/GPU",
     "Display driver stopped responding and failed to recover in time.",
     [
         "Clean-install the latest GPU driver (use DDU in Safe Mode if needed).",
         "Check GPU temperatures and ensure cooling fans/vents are clear.",
         "Roll back to the OEM-provided driver version on laptops."
     ]),

    # --- WINDOWS: DEVICE MANAGER & WINSOCK ---
    ("WIN", "CODE10", "Device cannot start", "Device Manager",
     "Driver failed to start the hardware device.",
     [
         "Uninstall the device in Device Manager (do not delete driver first), then reboot.",
         "Download and install the latest driver directly from the manufacturer.",
         "Check for hardware conflicts or BIOS settings disabling the device."
     ]),
    ("WIN", "CODE43", "Device reported problems", "Device Manager",
     "Windows stopped the device because it reported a hardware or driver failure.",
     [
         "Perform a full power cycle (shut down, unplug power for 30s, boot back up).",
         "Update or roll back the device driver in Device Manager.",
         "Test the device on another port/PC to rule out physical failure."
     ]),
    ("WIN", "10048", "WSAEADDRINUSE", "Networking",
     "Only one usage of each socket address (IP/port) is normally permitted.",
     [
         "Find the PID using the port: 'netstat -ano | findstr :<port>'.",
         "Identify the process with 'tasklist /FI \"PID eq <pid>\"'.",
         "Stop the conflicting app or change the listening port."
     ]),
    ("WIN", "10054", "WSAECONNRESET", "Networking",
     "An existing connection was forcibly closed by the remote host.",
     [
         "Check if a firewall, antivirus, or router reset the TCP connection.",
         "Verify the remote service is stable and not crashing mid-session.",
         "Inspect MTU/cable stability if happening across multiple apps."
     ]),
    ("WIN", "10060", "WSAETIMEDOUT", "Networking",
     "Connection attempt timed out because the target did not respond.",
     [
         "Verify IP address, port, and reachability with 'ping' or 'Test-NetConnection -Port <p>'.",
         "Check Windows Defender Firewall and network/router ACLs.",
         "Confirm the destination server/service is powered on and listening."
     ]),
    ("WIN", "10061", "WSAECONNREFUSED", "Networking",
     "The target machine actively refused the connection (nothing listening on that port).",
     [
         "Confirm the target service is running on the destination host.",
         "Check it is listening on the right interface/port ('netstat -ano').",
         "Verify firewall rules aren't explicitly rejecting the connection."
     ]),

    # --- LINUX: ERRNO & SYSTEM ---
    ("LNX", "EPERM", "Operation not permitted", "Permissions",
     "Current user lacks the required capability/root privilege for this action.",
     [
         "Verify whether the command requires 'sudo' / root privileges.",
         "Check immutable file flags with 'lsattr <file>' (remove with 'chattr -i').",
         "Confirm container/AppArmor/SELinux policies aren't blocking the syscall."
     ]),
    ("LNX", "ENOENT", "No such file or directory", "Filesystem",
     "Referenced file, directory, or symlink target does not exist.",
     [
         "Verify the exact path and case sensitivity (Linux paths are case-sensitive).",
         "Check for broken symlinks with 'ls -la'.",
         "Ensure parent directories exist before creating or moving files."
     ]),
    ("LNX", "ESRCH", "No such process", "Processes",
     "The specified PID does not exist or has already exited.",
     [
         "Refresh running processes with 'ps aux | grep <name>' or 'pgrep <name>'.",
         "Confirm you are targeting the current PID and not a stale PID file."
     ]),
    ("LNX", "EIO", "Input/output error", "Hardware/Storage",
     "Low-level read/write error on a disk, USB device, or network share.",
     [
         "Inspect kernel messages immediately with 'dmesg | tail -n 30'.",
         "Check disk health with 'smartctl -a /dev/<disk>'.",
         "Unmount and check cables/USB port; run 'fsck' on unmounted partitions."
     ]),
    ("LNX", "ENOMEM", "Cannot allocate memory", "Memory",
     "System or process ran out of available RAM and swap.",
     [
         "Check memory usage with 'free -h' and identify top consumers via 'htop' / 'top'.",
         "Check if the OOM killer triggered using 'dmesg | grep -i oom'.",
         "Stop unnecessary services or add/expand swap space."
     ]),
    ("LNX", "EBUSY", "Device or resource busy", "Storage/Devices",
     "A file, mount point, or device is currently in use by another process.",
     [
         "Find what is holding it open: 'lsof <path>' or 'fuser -vm <mountpoint>'.",
         "Close the listed processes or stop the service before unmounting.",
         "If unmounting safely fails, verify no shell's working directory is inside it."
     ]),
    ("LNX", "EROFS", "Read-only file system", "Storage",
     "Filesystem was mounted read-only (often triggered automatically after disk errors).",
     [
         "Check mount flags with 'mount | grep <device>' and 'dmesg | tail -n 30'.",
         "If caused by corruption, run 'fsck' from a live USB or recovery mode.",
         "If intentional, remount read-write: 'sudo mount -o remount,rw <mountpoint>'."
     ]),
    ("LNX", "ENOSPC", "No space left on device", "Storage",
     "Disk partition is full or all inodes are exhausted.",
     [
         "Check disk space with 'df -h' and inode usage with 'df -i'.",
         "Find largest directories: 'du -sh /* 2>/dev/null | sort -h'.",
         "Clean logs/caches: 'sudo journalctl --vacuum-time=7d' and 'sudo apt clean'."
     ]),
    ("LNX", "ECONNREFUSED", "Connection refused", "Networking",
     "No service is listening on the destination IP and port.",
     [
         "Check if the target service is active: 'sudo systemctl status <service>'.",
         "Confirm listening sockets with 'ss -tulpn'.",
         "Verify the service binds to 0.0.0.0 (not only 127.0.0.1) if connecting remotely."
     ]),
    ("LNX", "ECONNRESET", "Connection reset by peer", "Networking",
     "Remote host or firewall abruptly closed the TCP connection.",
     [
         "Check server logs for crashes, timeouts, or rate limiting.",
         "Inspect firewall/NAT rules and MTU settings along the path.",
         "Test stability with 'curl -v' or 'tcpdump'."
     ]),
    ("LNX", "ETIMEDOUT", "Connection timed out", "Networking",
     "No response received from the remote host within the timeout window.",
     [
         "Test reachability with 'ping <host>' and 'traceroute <host>'.",
         "Check local firewall ('sudo ufw status' or 'iptables -L -n').",
         "Verify default gateway and routing table with 'ip route'."
     ]),
    ("LNX", "EHOSTUNREACH", "No route to host", "Networking",
     "Kernel has no valid route or ARP resolution failed for the destination IP.",
     [
         "Check your IP and subnet with 'ip a' and routes with 'ip route'.",
         "Verify the target is powered on and on the right VLAN/subnet.",
         "Check physical link status or Wi-Fi connection."
     ]),
    ("LNX", "126", "Permission denied (cannot execute)", "Shell",
     "The file exists but does not have the executable permission bit set.",
     [
         "Add execute permission: 'chmod +x <script>'.",
         "Verify the filesystem isn't mounted with 'noexec'."
     ]),
    ("LNX", "127", "Command not found", "Shell",
     "Executable is missing or not in your current $PATH.",
     [
         "Check if installed with 'which <cmd>' or 'type <cmd>'.",
         "Install the missing package via 'sudo apt install <pkg>'.",
         "If running a script in the current directory, use './<script>'."
     ]),
    ("LNX", "137", "Killed (SIGKILL / OOM)", "Processes/Memory",
     "Process was forcefully killed (exit code 128+9), often by the OOM killer or 'kill -9'.",
     [
         "Check 'dmesg | grep -i -E \"oom|killed\"' to confirm Out-Of-Memory kill.",
         "Monitor RAM usage or increase container/VM memory limits.",
         "Inspect application logs right before termination."
     ]),
    ("LNX", "139", "Segmentation fault (SIGSEGV)", "Processes/App",
     "Program attempted to access invalid memory (exit code 128+11).",
     [
         "Check for incompatible libraries or corrupted binaries; reinstall the package.",
         "Test system RAM if multiple unrelated apps segfault.",
         "Run under 'gdb' or inspect core dumps with 'coredumpctl' for debugging."
     ]),

    # --- GENERAL NETWORKING / HTTP ---
    ("NET", "401", "Unauthorized", "HTTP/Auth",
     "Missing or invalid authentication credentials.",
     [
         "Verify username, password, or API token/key is correct and not expired.",
         "Check the 'Authorization' header format (e.g., Bearer <token>)."
     ]),
    ("NET", "403", "Forbidden", "HTTP/Auth",
     "Server understood the request but refuses to authorize it.",
     [
         "Verify the user/account has permission for that specific resource.",
         "Check IP allowlists, WAF rules, or file permissions on the web server."
     ]),
    ("NET", "404", "Not Found", "HTTP/Web",
     "The requested URL or endpoint does not exist on the server.",
     [
         "Double-check the URL for typos or wrong port/path.",
         "Verify web server routing or reverse proxy configuration (Nginx/Apache)."
     ]),
    ("NET", "500", "Internal Server Error", "HTTP/Server",
     "Unhandled error on the backend server.",
     [
         "Inspect backend application logs and web server error logs.",
         "Verify database connectivity and recent config/code changes."
     ]),
    ("NET", "502", "Bad Gateway", "HTTP/Proxy",
     "Reverse proxy/gateway received an invalid response from the upstream server.",
     [
         "Confirm the upstream backend service is running and listening.",
         "Check proxy_pass host/port settings in Nginx/Apache.",
         "Restart the backend service and check its logs."
     ]),
    ("NET", "503", "Service Unavailable", "HTTP/Server",
     "Server is overloaded, down for maintenance, or a dependency is offline.",
     [
         "Check CPU/RAM/disk exhaustion on the server.",
         "Verify application services are started and not stuck in a crash loop."
     ]),
    ("NET", "504", "Gateway Timeout", "HTTP/Proxy",
     "Upstream server did not respond to the gateway in time.",
     [
         "Check if the backend query/task is hanging or overloaded.",
         "Inspect network latency between the proxy and backend server.",
         "Increase proxy timeout settings if long-running requests are expected."
     ]),
]


def run_seed() -> None:
    if not DB_PATH.exists():
        print("vyper_errors.db not found. Run 'python error_db_tool.py' once first.")
        return

    added = 0
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("PRAGMA foreign_keys = ON;")
        for os_name, code, name, category, summary, steps in BULK_ERRORS:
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

    print(f"Seed complete! Added {added} new error codes. Total in database: {total}")


if __name__ == "__main__":
    run_seed()