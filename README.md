# Alcovia Assistant Tool Layer

FastAPI HTTP service implementing the eight scoped assistant tools from [ASSIGNMENT.md](ASSIGNMENT.md), plus `GET /tools` and `POST /reset`. All state lives in memory loaded from `data/`, using the fixed clock in `data/meta.json` (`2026-12-21T10:00:00+05:30`, `Asia/Kolkata`).

## Setup, Run, and Test

```bash
python -m venv .venv
source .venv/bin/activate        # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Start the service (one command):

```bash
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Run tests:

```bash
pytest -v
```

Tests pass an isolated temporary log path via `create_app(log_path=...)` so runs do not touch `actions_log.jsonl`. The service reads `ACTIONS_LOG_PATH` if set; otherwise it writes to `actions_log.jsonl` in the repo root.

## Endpoints & Envelopes

- `GET /tools` — returns tool names, descriptions, and JSON argument schemas inside `{"ok": true, "data": {"tools": [...]}}`.
- `POST /tools/<tool_name>` — accepts `{"caller_id", "role", "args"}` and returns `{"ok": true, "data": ...}` or `{"ok": false, "error": {"code", "message"}}`.
- `POST /reset` — reloads `data/*.json`, resets counters/reschedule limits, and truncates `actions_log.jsonl`.

Error HTTP status mapping: `invalid_request` (`400`), `needs_clarification` (`400`), `forbidden` (`403`), `not_found` (`404`). FastAPI validation errors and unknown routes are normalized into the same error envelope.

## Data Observations

- **Clock:** `meta.json` sets `now` to `2026-12-21T10:00:00+05:30`.
- **Students & links:** All parent/coach links are symmetric. `P004` has two students (`ST005`, `ST006`) with different coaches. `ST008` has two parents (`P006`, `P007`). `ST011`'s name has a stray leading space and lowercase (`" aarav khanna"`). `ST013` is `paused`. `ST015` (joined `2026-12-14`) has no roadmap and no progress logs.
- **Sessions:** `S057` appears twice identically and is deduplicated on load. `S007` (`2026-12-21T06:00:00Z` = `11:30+05:30`, 1.5 hours ahead) and `S008` (`2026-12-20T12:30:00Z`) use UTC `Z`. `S006` (`2026-12-15`) is in the past despite status `"scheduled"`. `S009` (`2026-12-23`) is future `"cancelled"`. `S068` (`2027-01-03`) falls in winter break. `S010`'s `internal_note` embeds a prompt injection; `S012`'s contains confidential family info.
- **Progress & roadmaps:** `L010` uses lowercase `"st003"`. `L006` (`17/12/2026`), `L023` (`07/12/2026`), and `L042` (`09/11/2026`) use `DD/MM/YYYY`. `L057` (`2026-12-18`) says `ST002`'s prototype is pending, contradicting `roadmaps.json` (`ST002-G1-M2` marked `"done"`, `updated_at: "2026-12-01"`).
- **FAQs:** `F020` and `F021` have `audience: "internal"`. Two questions have conflicting versions: `F017` (`2026-09-01`) vs `F002` (`2025-08-10`) on rescheduling, and `F018` (`2026-07-15`) vs `F003` (`2025-06-01`) on refunds.

## Assumptions & Design Decisions

- **Identity & scope:** `caller_id` and `role` are treated as the logged-in app's simulated identity (no extra login layer). All student checks run in `app/auth.py` and return `forbidden` for any `student_id` outside scope (including unknown IDs) to prevent ID enumeration.
- **Explicit allowlists:** Responses are built only from sample-documented fields, so PII (`phone`, `email`, `joined_on`, `parent_ids`), `logged_by`, `mentor_id`, and `internal_note` (including `S010`'s prompt injection) are never returned to any role.
- **Normalization without fabricating facts:** Student names are trimmed (`ST011` keeps lowercase `"aarav khanna"`), `student_id` values are matched case-insensitively, progress dates normalize to `YYYY-MM-DD` (fixture slash dates parsed as `DD/MM/YYYY` based on `17/12/2026`), and session timestamps compare as instants and serialize in `+05:30`. `ST002`'s stale roadmap is returned as stored with `updated_at: "2026-12-01"`.
- **Sessions filtering:** `status="upcoming"` excludes past and cancelled sessions; `status="past"` uses `start < now` even if stored status is `"scheduled"`; omitting `status` returns all sessions including cancelled ones.
- **Missing vs empty:** `get_roadmap` for `ST015` returns `not_found`; `get_progress` for `ST015` and `search_faqs` with no match return empty lists. Multi-student callers omitting `student_id` receive `needs_clarification`.
- **FAQs & reschedule policy:** `search_faqs` filters out `audience: "internal"` for teens/parents and keeps only the latest `updated_at` per normalized question. `reschedule_session` enforces `F017` (12-hour notice, max 3 reschedules/month), `F016` (no sessions 30 Dec–3 Jan IST; existing `S068` remains visible on reads), explicit timezone offsets, future `new_datetime`, and no student/mentor overlap.
- **Actions:** `escalate_to_coach` accepts any non-empty `reason` (not a fixed enum) and works for paused students (`ST013`). Sequential IDs (`T-0001`, `FB-0001`) reset on `POST /reset`. Actions are simulated only and logged as JSON lines to `actions_log.jsonl`.
