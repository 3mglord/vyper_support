@echo off
setlocal
cd /d "%~dp0"

echo === Importing CSVs from data\ into vyper_errors.db ===
python -c "from pathlib import Path; from import_csv import import_errors_from_csv; files = sorted(Path('data').glob('*.csv')); [print(f'\n--- {f.name} ---') or import_errors_from_csv(f) for f in files if f.name != 'updated_detailed_events.csv']"

echo.
echo === Syncing vyper_errors.db to dist\ ===
copy /Y "vyper_errors.db" "dist\vyper_errors.db" >nul
echo Done! dist\vyper_errors.db is up to date.
pause