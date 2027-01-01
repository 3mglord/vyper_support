# Vyper Support (IT Support Toolkit)

A local SQLite-backed desktop and CLI toolkit for fast IT error-code lookup, field issue logging, and CSV knowledge-base imports.

## Features

- **Desktop GUI (`vyper_gui.py`)**: Search and browse Windows, Linux, and network error codes with instant troubleshooting steps.
- **CLI Lookup Tool (`error_db_tool.py`)**: Lightweight command-line interface for quick error lookups in the terminal.
- **CSV Bulk Import (`import_csv.py` / `import_all.bat`)**: One-click batch import of CSV packs from `data/` into `vyper_errors.db` and automatic sync to `dist/`.
- **Field Log Collection (`app/log_collector.py`)**: Tracks local diagnostic logs separately in `data/field_logs.db`.
- **Portable Windows Build (`VyperSupport.spec`)**: Package the GUI into a standalone `.exe` with PyInstaller.

## Project Structure

```text
vyper_support/
├── app/
│   ├── log_collector.py       # Local field log collector
│   └── ui_app.py              # UI components
├── data/
│   ├── all_field_errors.csv   # Combined field error dataset
│   ├── linux_net_errors.csv   # Linux & networking error dataset
│   └── updated_detailed_*.csv # Extended troubleshooting records
├── error_db_tool.py           # CLI error lookup tool
├── vyper_gui.py               # Main GUI application
├── import_all.bat             # Imports CSVs into DB & syncs to dist/
├── import_csv.py              # CSV-to-SQLite importer
├── seed_bulk.py               # Bulk database seeding script
├── seed_events.py             # Event log seeding script
├── seed_field.py              # Field error seeding script
└── VyperSupport.spec          # PyInstaller build specification