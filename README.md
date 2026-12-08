# IncidentHub

**A private, offline incident and alert tracker for SOC analysts.** One ticket per incident, evidence stored by Incident ID, Excel import/export, and automatic backups. Runs only on your own machine.

> Built to replace a hand-maintained Excel log that was error-prone, hard to search, and impossible to keep in sync with a folder of screenshots.

---

## Why I built it

Tracking incidents in a spreadsheet kept breaking down:

- **Cell mix-ups** made data inaccurate.
- **Screenshots lived separately** from the log, so evidence was slow to find and easy to mismatch.
- **Searching** for an old alert meant scrolling and guessing.
- A single row could not hold the **detail** an investigation needs.

IncidentHub gives every incident its own ticket. Open the ticket and you see what happened, the notes, the evidence and the history in one place.

## Features

| Area | What you get |
|---|---|
| **Tickets** | One ticket per incident with asset, technical details (including detection rule), investigation notes, tags and status |
| **Evidence** | Upload screenshots and files; they are stored under `artifacts/<Incident ID>/`, so nothing gets mixed up |
| **Search** | Case-insensitive substring search across every field: IDs, IPs, hostnames, commands, hashes, notes, tags. Use quotes for phrases: `"powershell -enc"` |
| **Excel** | Import your old `.xlsx` log (headers auto-matched, duplicates handled) and export all tickets as a formatted workbook, with evidence in a separate ZIP |
| **Backups** | Automatic daily backups (keeps 10, never fewer than 3), manual backup, optional mirror to a second drive, and restore with a safety backup first |
| **Activity log** | Append-only history of changes, enforced by database triggers |
| **PIN lock** | Optional PIN to lock the app UI, with auto-lock when idle |
| **Offline** | No cloud, no telemetry, no outbound requests, no CDN assets |

<!-- Add screenshots here (use dummy data only):
![Dashboard](docs/dashboard.png)
![Ticket view](docs/ticket.png)
-->

## Quick start

### Windows
1. Install **Python 3.10+** from [python.org](https://www.python.org/downloads/) and tick **Add Python to PATH**.
2. Open Command Prompt in the project folder and run:
   ```
   start_incidenthub.bat
   ```
   The first run creates a virtual environment and installs four packages (internet needed once). Later runs start instantly.
3. Your browser opens at `http://127.0.0.1:8765`. Close the terminal window to stop the app.

### macOS / Linux
```bash
chmod +x start_incidenthub.sh
./start_incidenthub.sh
```

### Options
- `--no-browser`: start without opening a browser tab
- `INCIDENTHUB_PORT`: change the port (default `8765`)
- `INCIDENTHUB_DATA`: change where data is stored

### Manual start (if the launcher fails)
```
py -3 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe run.py
```

## Where your data lives

Your data is stored **outside** the source folder, so sharing or updating the app never touches it.

`%USERPROFILE%\IncidentHub_Data\` (or `$INCIDENTHUB_DATA`)

```
database/incidents.db     tickets, notes, activity log, settings (SQLite)
artifacts/<Incident ID>/  evidence files (deleted ones go to artifacts/_trash/)
backups/                  IncidentHub_Backup_<date>_<reason>.zip
configuration/  tmp/
```

To share the tool, zip only the source folder. Each person who runs it gets a completely separate database on their own computer.

## Backups and restore

- Automatic backups run daily by default. Use **Settings → Create backup now** for a manual one.
- A backup holds a consistent database snapshot plus all artifacts.
- **Restore** always takes a safety backup of the current state first.
- A safety backup is also taken before every Excel import.

## Excel import and export

**Export** (Reports & Export): all tickets with a frozen header, filters and wrapped text. Artifacts go in a separate ZIP organised by Incident ID. Choose Excel only, ZIP only, both, or one combined package.

**Import**: `.xlsx` only.
- Headers are auto-matched, so your original log layout works. A second "Description" column becomes *Investigation Notes*.
- Review the column mapping and a preview before importing.
- For duplicate Incident IDs, choose Skip, Update or Cancel.
- Dates such as `05/03/2026` are read day-first.

## Updating

Replace the application folder with the new version. Your data in `IncidentHub_Data` is untouched, and the schema upgrades in place on start.

## Security

**What is in place**
- Bound to `127.0.0.1` only. Requests with other Host or Origin headers are refused, which blocks DNS rebinding and cross-site requests.
- Strict Content Security Policy, HTML-escaped output, parameterised SQL.
- Formulas in cells are neutralised on Excel export.
- Uploads use an extension allow-list (executables, scripts, HTML and SVG are always blocked), content-signature checks for images, PDF and ZIP, sanitised file names, a path-traversal guard and a size limit. Files are served only through the app and never executed.
- The activity log is append-only.

**Honest limits**
- **The database is not encrypted at rest.** Use BitLocker (Windows) or FileVault (macOS) for real disk-level protection. The PIN only locks the app interface.
- Being local-only reduces exposure to online threats, but it does not protect against someone with access to your computer or your files.

**Forgot your PIN?** Stop the app, then run:
```
sqlite3 incidents.db "DELETE FROM settings WHERE key='pin_hash'"
```
(or use Python's `sqlite3` module).

## Design notes

**Substring search instead of FTS5.** FTS5 tokenises on punctuation, so it would not reliably find partial IPs, commands or hashes. A substring index handles those cases, which matter most in incident work.

## Troubleshooting

| Problem | Fix |
|---|---|
| `... was unexpected at this time.` when running the `.bat` file | Make sure the echo line in `start_incidenthub.bat` contains no parentheses |
| "Python was not found" | Install Python from python.org with **Add to PATH** ticked |
| `pip install` fails | Check your internet or proxy, delete the `.venv` folder, and retry |
| "IncidentHub is already running" | Open `http://127.0.0.1:8765` |
| Port already in use | Set `INCIDENTHUB_PORT` to another number |
| Blank page or error in the browser | Use `http://127.0.0.1:8765`, not `localhost` |

## Tests

```
pip install -r requirements-dev.txt
python -m pytest tests
```

## Disclaimer

Do not commit or share real incident data. Use dummy data for demos and screenshots.
