# data-analyst-agent

A text-to-SQL analyst agent: ask a business question in plain language, get the SQL, rows, and a trace.

Status: bootstrap. Phase 0/1 walking skeleton only — the LangGraph agent is not built yet.

Public repository for portfolio evaluation.

## Run locally

PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Create `.env` (ignored by git) with:

```env
ENV=local
API_KEYS=***
```

Then run:

```powershell
uvicorn app.main:app --reload
```

Open `http://127.0.0.1:8000/health`.

## Run tests

```powershell
python -m pytest -q
```

CI runs on `pull_request` and `push` to main with `ENV=test` and a dummy `API_KEYS`.

## License

Proprietary — "All rights reserved". Copyright (c) 2026 Nader Walid. This source code is publicly visible for portfolio evaluation only. No permission is granted to copy, modify, distribute, sublicense or use this software, in whole or in part, without prior written permission from the copyright holder.

Third-party data (World Bank WDI, CC BY 4.0) and third-party dependencies remain under their own licenses.

World Bank World Development Indicators (WDI) are used under CC BY 4.0. Attribution: "Source: World Bank, World Development Indicators (https://datatopics.worldbank.org/world-development-indicators/), July 2026 Quarterly Update. Licensed under CC BY 4.0. Modifications: curated subset, schema, and processing by data-analyst-agent." See docs/adr/0002-dataset-world-bank-wdi.md and docs/adr/0003-source-license.md. Attribution wording is proposed and subject to legal review.
