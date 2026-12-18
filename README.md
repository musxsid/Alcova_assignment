# Alcovia Assistant Tool Layer

FastAPI service implementing the eight tools from [ASSIGNMENT.md](ASSIGNMENT.md), plus `GET /tools` and `POST /reset`. Data loads into memory from `data/` using the fixed clock in `data/meta.json` (`2026-12-21T10:00:00+05:30`, `Asia/Kolkata`).

## Setup, Run, and Test

```bash
python -m venv .venv
source .venv/bin/activate        # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Run tests with `python -m pytest -q`. Tests use an isolated `tmp_path` action log via `create_app(log_path=...)`. The service logs simulated actions to `ACTIONS_LOG_PATH` or `actions_log.jsonl`.

## API & Error Envelopes

- `GET /tools`: tool names, descriptions, and JSON schemas inside `{"ok": true, "data": {"tools": [...]}}`.
- `POST /tools/<tool_name>`: accepts `{"caller_id", "role", "args"}`; returns `{"ok": true, "data": ...}` or `{"ok": false, "error": {"code", "message"}}`.
- `POST /reset`: reloads `data/*.json`, resets counters/reschedule counts, and clears `actions_log.jsonl`.
- Status codes: `invalid_request`/`needs_clarification` (`400`), `forbidden` (`403`), `not_found` (`404`). Validation and routing errors use the same envelope.

## Key Data Findings & Assumptions

- **Identity & privacy:** `caller_id`/`role` represent the logged-in app's simulated identity (no extra login). `app/auth.py` checks scope before reads/writes and returns `forbidden` for out-of-scope or unknown `student_id`s to prevent enumeration. Explicit allowlists strip PII (`phone`, `email`, `joined_on`, `parent_ids`), `logged_by`, `mentor_id`, and `internal_note` (blocking `S010`'s prompt injection and `S012`'s private note).
- **Students & roadmaps:** `P004` links to `ST005`/`ST006` (different coaches); `ST008` has parents `P006`/`P007`; `ST011` (`" aarav khanna"`) is trimmed while keeping casing; `ST013` is `paused` (still allowed to escalate/log feedback). `ST015` has no roadmap (`not_found`) or progress logs (`[]`). `ST002`'s stale roadmap (`2026-12-01`) contradicts `L057` (`2026-12-18`) and is returned as stored.
- **Sessions & progress:** `S057` is duplicated verbatim and deduplicated on load. `S007`/`S008` use UTC `Z` and are compared as instants (serialized in `+05:30`). `S006` (past, still `"scheduled"`) counts as `past` and cannot be rescheduled. `S009` (future `"cancelled"`) appears only when `status` is omitted. `L010` (`"st003"`) matches case-insensitively; `L006`/`L023`/`L042` parse as `DD/MM/YYYY` and output `YYYY-MM-DD`.
- **FAQs & actions:** `F020`/`F021` (`audience: "internal"`) are visible only to coaches. Duplicate questions keep only the latest `updated_at` (`F017` over `F002`, `F018` over `F003`). An exact normalized question match returns only that FAQ. `reschedule_session` enforces `F017` (12h notice, 3/month), `F016` (no sessions 30 Dec–3 Jan IST; existing `S068` stays readable), explicit timezone offsets, future time, and no student/mentor overlap. `escalate_to_coach` accepts any non-empty `reason`; IDs (`T-0001`, `FB-0001`) reset on `POST /reset`.
- **Clarification:** Multi-student callers omitting `student_id` receive `needs_clarification`.
