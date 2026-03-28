# Investment Committee Agenda Monitor

A local monitor for U.S. public pension investment committee agenda pages.

## What it does
- Discovers agenda links from configured source pages.
- Stores agendas, summaries, tracked sources, and polling history in SQLite.
- Imports the validated top-100 agenda URL list into a tracked-source database.
- Starts from each tracked board page, finds the current agenda document, and checks it for changes.
- Runs as a long-lived polling agent with a configurable interval.

## Quick start
1. Create a virtual environment and install dependencies:
   ```powershell
   py -3 -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -e ".[dev]"
   ```
2. Seed the agenda database from the validated top-100 list:
   ```powershell
   ic-monitor seed-tracked --csv data/top100_pension_agenda_urls.csv --db data/agenda_monitor.db
   ```
3. Run a one-shot check for updates:
   ```powershell
   ic-monitor check-tracked --db data/agenda_monitor.db --output data/agent_updates.json
   ```
4. Run the monitoring agent continuously:
   ```powershell
   ic-monitor watch --db data/agenda_monitor.db --output data/agent_updates.json --interval-minutes 360
   ```

## How the agent works
- Each tracked source has a starting URL, usually a board or committee materials page.
- On every check, the agent crawls that page and scores links for likely agenda documents.
- It prefers recent agenda PDFs and meeting-material links over minutes, videos, and member-benefit pages.
- It fetches the best current agenda candidate, extracts text, hashes the text, and compares it to the last known version.
- When the content hash changes, it stores a new summary and records the change in `tracked_checks`.

## Database contents
`data/agenda_monitor.db` stores:
- `agendas`: unique agenda URLs discovered or tracked.
- `summaries`: generated bullet summaries.
- `tracked_sources`: the starting pages the agent polls.
- `tracked_checks`: each polling run, resolved agenda URL, status, content hash, and change detection result.
