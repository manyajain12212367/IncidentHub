# IncidentHub

A private, local-only incident and alert tracker with tickets, evidence (artifacts), Excel import/export and backups.
Runs on `127.0.0.1` only. No cloud, no telemetry, no outbound requests, no CDN assets (works fully offline).

## Install and start (Windows)
1. Install Python 3.10+ from python.org (tick **Add Python to PATH**).
2. Double-click **`start_incidenthub.bat`**. The first run creates a virtual environment and installs 4 packages (internet needed once). Later runs start instantly and open `http://127.0.0.1:8765` in your browser.
3. Close the black window to stop the app. Your data stays.

macOS/Linux: `./start_incidenthub.sh`. Options: `--no-browser`; env vars `INCIDENTHUB_PORT`, `INCIDENTHUB_DATA`.

## Where your data lives (outside the source folder)
`%USERPROFILE%\IncidentHub_Data\` (or `$INCIDENTHUB_DATA`)
```
database/incidents.db     all tickets, notes, activity log, settings (SQLite)
artifacts/<Incident ID>/  evidence files; deleted ones go to artifacts/_trash/
backups/                  IncidentHub_Backup_<date>_<reason>.zip
configuration/  tmp/
```
To share the tool, zip only this source folder. Your data is never inside it.

## Backups and restore
Automatic backups (default daily, keep 10, always at least 3) plus **Settings → Create backup now**. A backup contains a consistent database snapshot and all artifacts. Optionally mirror backups to a second folder or drive. **Restore** (Settings) always takes a safety backup of the current state first. A safety backup is also taken before every Excel import.

## Updating without losing data
Replace the application folder with the new version (keep `.venv` or let it be recreated). Data is in `IncidentHub_Data`, untouched. The schema is upgraded in place on start.

## Excel
- **Export** (Reports & Export): all tickets, formatted (frozen header, filters, wrapped text). Artifacts go in a separate ZIP organised by Incident ID. Options: Excel only, ZIP only, both, or one combined package.
- **Import**: `.xlsx` only. Headers are auto-matched (your original log layout works; a second "Description" column becomes *Investigation Notes*). Review the mapping and preview, choose Skip / Update / Cancel for duplicate Incident IDs. Dates such as `05/03/2026` are read day-first.

## Search
Case-insensitive substring search over every ticket field (IDs, IPs, hostnames, commands, hashes, notes, tags…). Several words must all match; use quotes for a phrase: `"powershell -enc"`. I used a substring index rather than FTS5 because FTS5 tokenises on punctuation and would not reliably find partial IPs, commands or hashes.

## Security notes and honest limits
- Bound to 127.0.0.1; requests with other Host/Origin headers are refused (blocks DNS-rebinding and cross-site requests); strict CSP; all output HTML-escaped; parameterised SQL; formulas in cells are neutralised on export.
- Uploads: extension allow-list (executables/scripts/HTML/SVG always blocked), content-signature check for images/PDF/ZIP, sanitised names, path-traversal guard, size limit, served only via the app and never executed.
- The activity log is append-only (database triggers reject edits/deletes).
- **The database is NOT encrypted at rest.** SQLCipher needs native components that make a simple local install fragile. Use BitLocker/FileVault for real at-rest protection. The optional PIN only locks the app UI (and auto-locks when idle).
- Forgot your PIN? Stop the app, then run: `sqlite3 incidents.db "DELETE FROM settings WHERE key='pin_hash'"` (or Python's sqlite3 module).

## Tests
`pip install -r requirements-dev.txt && python -m pytest tests`
