# Client Management & Invoicing System

Created by Devin B. Royal

Copyright © 2026 Devin B. Royal. All Rights Reserved.

## Proprietary source snapshot

This repository contains proprietary JAVA1KIND™ source code created by Devin B. Royal. Publication of this source does not grant a licence to use, copy, modify, distribute, or create derivative works, except where a separate licence file in this repository expressly grants those rights.

Repository visibility at publication: **public**.

### Included source components

- `.` — source component `portfolio-completion-20261211/06-CLIENT-MANAGEMENT-INVOICING` (43 files)

Runtime state, credentials, private keys, environment files, dependency directories, databases, logs, backups, and generated build caches were excluded from this snapshot.

---

## Project README

# Copyright © 2026 Devin B. Royal. All Rights Reserved.
# Client Management & Invoicing System (J1K-CMI-006)

Local-first Flask app for clients, services, projects, estimates (convertible
to invoices), invoices with Decimal totals/tax, payments with balance-due and
overdue tracking, expenses, and summary reports. Invoice PDF download uses
reportlab (installed from requirements.txt) with an HTML print-view fallback.
All state-changing forms are CSRF-protected (Flask-WTF). Overpayments and
non-positive payments are rejected; an unpaid invoice past its due date is
shown as overdue.

## Run (no Docker required)
```bash
./install.sh   # venv under ~/.java1kind/cmi (DATA_DIR overridable)
./start.sh     # http://127.0.0.1:5006 (PORT overridable)
```
Create the administrator account at `/setup` on first run.

## Tests
```bash
python -m pytest tests/ -q
```

# Copyright © 2026 Devin B. Royal. All Rights Reserved.

---

Created by Devin B. Royal

Copyright © 2026 Devin B. Royal. All Rights Reserved.
