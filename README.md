# data-analyst-agent

A text-to-SQL analyst agent: ask a business question in plain language, get the SQL, rows, and a trace.

Status: Phase 2 WDI data pipeline is in PR #6; the LangGraph agent is not built yet.

Public repository for portfolio evaluation.

## Run locally

PowerShell:

```powershell
uv venv --python 3.11 .venv311
.\.venv311\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Python 3.11.15 venv (`.venv311`); `pip check` reports `No broken requirements found.`

Create `.env` (ignored by git) with:

```env
ENV=local
API_KEYS=***
```

Then run:

```powershell
python scripts/run_with_env.py uvicorn app.main:app --reload
```

Open `http://127.0.0.1:8000/health`.

The `.env` file is ignored by git. `scripts/run_with_env.py` loads `.env` into
the process without printing values, so you do not have to paste passwords in
PowerShell. Only `DATABASE_URL_READONLY` goes to the app/Render;
`DATABASE_URL_ADMIN` stays local. URL-encode special characters in passwords.

For database features and the read-only role, see `db/README.md`.

## Run tests

```powershell
.\.venv311\Scripts\python.exe -m pytest -q
```

CI runs on `pull_request` and `push` to main with `ENV=test` and a dummy `API_KEYS`.

## Database access

- `agent_readonly` is SELECT-only, with `statement_timeout` 5s and a
  connection limit of 20.
- `countries` has 265 rows: 48 aggregates, 22 Arab League members, 6 GCC
  members, and 23 MENA economies; sources are in `curation/flag_sources.csv`.
- `v_country_year` is a wide view with 30 indicator columns plus
  `country_iso3`/`country_name`/`year`; use filtered lookups for it.
- Future tables/views inherit read access through default privileges; the
  read-only test proves a new table/view is SELECT-able by
  `agent_readonly` and not by `anon`/`authenticated`.
- See `docs/adr/0004-database-access-model.md` and `db/README.md`.

## License

Proprietary — "All rights reserved". Copyright (c) 2026 Nader Walid. This source code is publicly visible for portfolio evaluation only. No permission is granted to copy, modify, distribute, sublicense or use this software, in whole or in part, without prior written permission from the copyright holder.

Third-party data (World Bank WDI, CC BY 4.0) and third-party dependencies remain under their own licenses.

World Bank World Development Indicators (WDI) are used under CC BY 4.0. Attribution: "Source: World Bank, World Development Indicators (https://datatopics.worldbank.org/world-development-indicators/), July 2026 Quarterly Update. Licensed under CC BY 4.0. Modifications: curated subset, schema, and processing by data-analyst-agent." See docs/adr/0002-dataset-world-bank-wdi.md and docs/adr/0003-source-license.md. Attribution wording is proposed and subject to legal review.
