# Vyper Support (IT Support Toolkit)

A local SQLite-backed desktop and CLI toolkit for fast IT error-code lookup, field issue logging, and CSV knowledge-base imports.

## Features

- **Desktop GUI (`vyper_gui.py`)**: Search and browse Windows, Linux, and network error codes with instant troubleshooting steps.
- **CLI Lookup Tool (`error_db_tool.py`)**: Lightweight command-line interface for quick error lookups in the terminal.
- **CSV Bulk Import (`import_csv.py` / `import_all.bat`)**: One-click batch import of CSV packs from `data/` into `vyper_errors.db` and automatic sync to `dist/`.
- **Field Log Collection (`app/log_collector.py`)**: Tracks local diagnostic logs separately in `data/field_logs.db`.
- **Portable Windows Build (`VyperSupport.spec`)**: Package the GUI into a standalone `.exe` with PyInstaller and a custom icon (`app.ico`).

## Download & Setup

### Requirements
- **Python 3.12** (or 3.10+)
- **Git** (optional — you can also click **Code → Download ZIP** on GitHub)

### 1. Clone or Download the Repository
```powershell
git clone [https://github.com/3mglord/vyper_support.git](https://github.com/3mglord/vyper_support.git)
cd vyper_support

### 2. Initialize the Database (First Time Only)
Build vyper_errors.db locally by importing the CSV datasets in data/: .\import_all.bat


### How to Use
Desktop GUI (vyper_gui.py)
Run the app from PowerShell:

PowerShell
python vyper_gui.py
(Or double-click dist\VyperSupport.exe if you built the standalone executable—keep dist\vyper_errors.db in the same folder.)

Enter an error code, keyword, or event ID in the search bar.

Select a matching result to view its description and troubleshooting steps.

CLI Lookup Tool (error_db_tool.py)
Open PowerShell or Command Prompt inside vyper_support.

Run:

PowerShell
python error_db_tool.py
Follow the prompt to search by error code or keyword.

Adding or Updating Error Records
Add new CSV files to the data/ folder matching the existing format.

Run .\import_all.bat to import them into vyper_errors.db and sync to dist/.

Building the Standalone Executable (Optional)
Install PyInstaller and Pillow, then build:

PowerShell
python -m pip install pyinstaller pillow
python -m PyInstaller --clean --noconfirm VyperSupport.spec
Copy-Item "vyper_errors.db" "dist\vyper_errors.db" -Force

License
MIT License
