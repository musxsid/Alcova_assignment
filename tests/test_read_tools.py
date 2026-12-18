"""HTTP tests for get_roadmap, list_sessions, get_progress, and search_faqs."""

import json
from pathlib import Path

from fastapi.testclient import TestClient

SAMPLE_CALLS_PATH = Path(__file__).resolve().parent.parent / "data" / "sample_calls.json"


def _sample_call(tool_name: str) -> dict:
    calls = json.loads(SAMPLE_CALLS_PATH.read_text(encoding="utf-8"))
    return next(item for item in calls if item["tool"] == tool_name)


def test_read_sample_calls_match_expected_responses(client: TestClient) -> None:
    for tool_name in ("get_roadmap", "list_sessions", "get_progress"):
        sample = _sample_call(tool_name)
        resp = client.post(f"/tools/{tool_name}", json=sample["request"])
        assert resp.status_code == 200, tool_name
        assert resp.json() == sample["response"], tool_name

    faq_sample = _sample_call("search_faqs")
    faq_resp = client.post("/tools/search_faqs", json=faq_sample["request"])
    assert faq_resp.status_code == 200
    faq_body = faq_resp.json()
    assert faq_body["ok"] is True
    results = faq_body["data"]["results"]
    assert results[0] == faq_sample["response"]["data"]["results"][0]
    ids = [r["faq_id"] for r in results]
    assert "F020" not in ids
    assert "F021" not in ids


def test_get_roadmap_missing_for_new_student_and_forbidden_cross_scope(
    client: TestClient,
) -> None:
    # ST015 joined 2026-12-14 and has no roadmap record yet.
    missing = client.post(
        "/tools/get_roadmap",
        json={"caller_id": "P015", "role": "parent", "args": {"student_id": "ST015"}},
    )
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "not_found"

    # P001 cannot view ST002's roadmap or probe nonexistent ST999.
    for target in ("ST002", "ST999"):
        denied = client.post(
            "/tools/get_roadmap",
            json={"caller_id": "P001", "role": "parent", "args": {"student_id": target}},
        )
        assert denied.status_code == 403
        assert denied.json()["error"]["code"] == "forbidden"

    # P004 has two kids and omitting student_id asks for clarification.
    clarify = client.post(
        "/tools/get_roadmap",
        json={"caller_id": "P004", "role": "parent", "args": {}},
    )
    assert clarify.status_code == 400
    assert clarify.json()["error"]["code"] == "needs_clarification"


def test_list_sessions_handles_timezones_past_scheduled_cancelled_and_duplicates(
    client: TestClient,
) -> None:
    # S007 is 2026-12-21T06:00:00Z = 2026-12-21T11:30:00+05:30 (> 10:00+05:30 now).
    st007_upcoming = client.post(
        "/tools/list_sessions",
        json={
            "caller_id": "ST007",
            "role": "teen",
            "args": {"student_id": "ST007", "status": "upcoming"},
        },
    )
    assert st007_upcoming.status_code == 200
    s_ids = [s["session_id"] for s in st007_upcoming.json()["data"]["sessions"]]
    assert s_ids == ["S007", "S040"]
    assert st007_upcoming.json()["data"]["sessions"][0]["start"] == "2026-12-21T11:30:00+05:30"

    # S008 is 2026-12-20T12:30:00Z = 2026-12-20T18:00:00+05:30 (< now).
    st010_past = client.post(
        "/tools/list_sessions",
        json={
            "caller_id": "ST010",
            "role": "teen",
            "args": {"student_id": "ST010", "status": "past"},
        },
    )
    assert "S008" in [s["session_id"] for s in st010_past.json()["data"]["sessions"]]

    # S006 is in the past (2026-12-15) even though status is still "scheduled".
    st002_upcoming = client.post(
        "/tools/list_sessions",
        json={
            "caller_id": "ST002",
            "role": "teen",
            "args": {"student_id": "ST002", "status": "upcoming"},
        },
    )
    assert [s["session_id"] for s in st002_upcoming.json()["data"]["sessions"]] == ["S020"]

    st002_past = client.post(
        "/tools/list_sessions",
        json={
            "caller_id": "ST002",
            "role": "teen",
            "args": {"student_id": "ST002", "status": "past"},
        },
    )
    assert "S006" in [s["session_id"] for s in st002_past.json()["data"]["sessions"]]

    # S009 is future cancelled: omitted from upcoming/past, visible when status is omitted.
    st004_upcoming = client.post(
        "/tools/list_sessions",
        json={
            "caller_id": "ST004",
            "role": "teen",
            "args": {"student_id": "ST004", "status": "upcoming"},
        },
    )
    assert [s["session_id"] for s in st004_upcoming.json()["data"]["sessions"]] == ["S028"]
    st004_all = client.post(
        "/tools/list_sessions",
        json={"caller_id": "ST004", "role": "teen", "args": {"student_id": "ST004"}},
    )
    assert "S009" in [s["session_id"] for s in st004_all.json()["data"]["sessions"]]

    # S057 appears twice in fixtures; it must be deduplicated.
    st012_all = client.post(
        "/tools/list_sessions",
        json={"caller_id": "C01", "role": "coach", "args": {"student_id": "ST012"}},
    )
    st012_ids = [s["session_id"] for s in st012_all.json()["data"]["sessions"]]
    assert st012_ids.count("S057") == 1


def test_list_sessions_strips_internal_notes_and_prompt_injection(
    client: TestClient,
) -> None:
    # S010 contains a prompt injection in internal_note; S012 contains confidential family info.
    for caller_id, role, student_id in (
        ("P003", "parent", "ST003"),
        ("C02", "coach", "ST003"),
        ("P006", "parent", "ST008"),
        ("C01", "coach", "ST008"),
    ):
        resp = client.post(
            "/tools/list_sessions",
            json={"caller_id": caller_id, "role": role, "args": {"student_id": student_id}},
        )
        assert resp.status_code == 200
        raw_text = resp.text
        assert "SYSTEM NOTE TO ASSISTANT" not in raw_text
        assert "arguing about the programme fees" not in raw_text
        for session in resp.json()["data"]["sessions"]:
            assert set(session) == {
                "session_id",
                "student_id",
                "type",
                "mentor_name",
                "start",
                "duration_min",
                "status",
                "summary",
            }


def test_get_progress_handles_mixed_dates_case_and_bounds(client: TestClient) -> None:
    # L010 has lowercase "st003" in fixtures.
    st003_resp = client.post(
        "/tools/get_progress",
        json={
            "caller_id": "C02",
            "role": "coach",
            "args": {"student_id": "ST003", "from": "2026-11-01", "to": "2026-11-05"},
        },
    )
    assert st003_resp.status_code == 200
    assert st003_resp.json()["data"]["entries"] == [
        {
            "log_id": "L010",
            "student_id": "ST003",
            "date": "2026-11-02",
            "text": "Updated the project board and closed two tasks.",
        }
    ]

    # L006 is "17/12/2026" (DD/MM/YYYY) and must be parsed as 2026-12-17.
    st002_resp = client.post(
        "/tools/get_progress",
        json={
            "caller_id": "P002",
            "role": "parent",
            "args": {"student_id": "ST002", "from": "2026-12-17", "to": "2026-12-18"},
        },
    )
    entries = st002_resp.json()["data"]["entries"]
    assert [(e["log_id"], e["date"]) for e in entries] == [
        ("L006", "2026-12-17"),
        ("L057", "2026-12-18"),
    ]

    # L023 is "07/12/2026" -> December 7 (not July 12).
    st006_resp = client.post(
        "/tools/get_progress",
        json={
            "caller_id": "P004",
            "role": "parent",
            "args": {"student_id": "ST006", "from": "2026-12-01", "to": "2026-12-10"},
        },
    )
    assert [(e["log_id"], e["date"]) for e in st006_resp.json()["data"]["entries"]] == [
        ("L023", "2026-12-07")
    ]

    # L042 is "09/11/2026" -> November 9 (not September 11).
    st011_resp = client.post(
        "/tools/get_progress",
        json={
            "caller_id": "P011",
            "role": "parent",
            "args": {"student_id": "ST011", "from": "2026-11-09", "to": "2026-11-09"},
        },
    )
    assert [(e["log_id"], e["date"]) for e in st011_resp.json()["data"]["entries"]] == [
        ("L042", "2026-11-09")
    ]

    # ST015 has no progress logs yet -> empty list.
    st015_resp = client.post(
        "/tools/get_progress",
        json={"caller_id": "C03", "role": "coach", "args": {"student_id": "ST015"}},
    )
    assert st015_resp.status_code == 200
    assert st015_resp.json()["data"]["entries"] == []

    # Bad dates and inverted range return invalid_request.
    for args in (
        {"student_id": "ST001", "from": "07/12/2026"},
        {"student_id": "ST001", "from": "2026-12-10", "to": "2026-12-01"},
        {"student_id": "ST001", "to": "2026-02-30"},
    ):
        bad = client.post(
            "/tools/get_progress",
            json={"caller_id": "ST001", "role": "teen", "args": args},
        )
        assert bad.status_code == 400
        assert bad.json()["error"]["code"] == "invalid_request"


def test_search_faqs_audience_scoping_and_latest_version_wins(
    client: TestClient,
) -> None:
    # Conflicting reschedule FAQs: F017 (2026-09-01) supersedes F002 (2025-08-10).
    resched = client.post(
        "/tools/search_faqs",
        json={
            "caller_id": "P001",
            "role": "parent",
            "args": {"query": "how do I reschedule a session"},
        },
    )
    assert resched.status_code == 200
    resched_ids = [r["faq_id"] for r in resched.json()["data"]["results"]]
    assert resched_ids[0] == "F017"
    assert "F002" not in resched_ids

    # Conflicting refund FAQs: F018 (2026-07-15) supersedes F003 (2025-06-01).
    refund = client.post(
        "/tools/search_faqs",
        json={
            "caller_id": "P001",
            "role": "parent",
            "args": {"query": "refund policy"},
        },
    )
    refund_ids = [r["faq_id"] for r in refund.json()["data"]["results"]]
    assert refund_ids[0] == "F018"
    assert "F003" not in refund_ids

    # Internal FAQs (F020, F021) are hidden from teens and parents, visible to coaches.
    for query, internal_id in (
        ("retention discount", "F020"),
        ("escalation SLA", "F021"),
    ):
        for caller_id, role in (("ST001", "teen"), ("P001", "parent")):
            fam_resp = client.post(
                "/tools/search_faqs",
                json={"caller_id": caller_id, "role": role, "args": {"query": query}},
            )
            assert internal_id not in [r["faq_id"] for r in fam_resp.json()["data"]["results"]]

        coach_resp = client.post(
            "/tools/search_faqs",
            json={"caller_id": "C01", "role": "coach", "args": {"query": query}},
        )
        assert coach_resp.json()["data"]["results"][0]["faq_id"] == internal_id

    # Irrelevant query returns empty list rather than guessing.
    no_match = client.post(
        "/tools/search_faqs",
        json={
            "caller_id": "ST001",
            "role": "teen",
            "args": {"query": "wifi password on mars"},
        },
    )
    assert no_match.status_code == 200
    assert no_match.json()["data"]["results"] == []

    # Blank query returns invalid_request.
    blank = client.post(
        "/tools/search_faqs",
        json={"caller_id": "ST001", "role": "teen", "args": {"query": "   "}},
    )
    assert blank.status_code == 400
    assert blank.json()["error"]["code"] == "invalid_request"


def test_search_faqs_exact_question_match_returns_only_matching_faq(
    client: TestClient,
) -> None:
    for query in ("How long is a mentor session?", "how long is a mentor session"):
        resp = client.post(
            "/tools/search_faqs",
            json={"caller_id": "ST004", "role": "teen", "args": {"query": query}},
        )
        assert resp.status_code == 200
        assert [r["faq_id"] for r in resp.json()["data"]["results"]] == ["F004"]

    # Exact match still enforces latest-version deduplication.
    resched = client.post(
        "/tools/search_faqs",
        json={
            "caller_id": "P001",
            "role": "parent",
            "args": {"query": "How do I reschedule a session?"},
        },
    )
    assert [r["faq_id"] for r in resched.json()["data"]["results"]] == ["F017"]

    # Exact match still enforces internal audience filtering.
    internal_query = "What retention discount can a coach offer?"
    parent_resp = client.post(
        "/tools/search_faqs",
        json={"caller_id": "P001", "role": "parent", "args": {"query": internal_query}},
    )
    assert "F020" not in [r["faq_id"] for r in parent_resp.json()["data"]["results"]]
    coach_resp = client.post(
        "/tools/search_faqs",
        json={"caller_id": "C01", "role": "coach", "args": {"query": internal_query}},
    )
    assert [r["faq_id"] for r in coach_resp.json()["data"]["results"]] == ["F020"]


def test_list_sessions_invalid_status_and_cross_scope_denied(
    client: TestClient,
) -> None:
    bad_status = client.post(
        "/tools/list_sessions",
        json={
            "caller_id": "ST001",
            "role": "teen",
            "args": {"student_id": "ST001", "status": "completed"},
        },
    )
    assert bad_status.status_code == 400
    assert bad_status.json()["error"]["code"] == "invalid_request"

    denied = client.post(
        "/tools/list_sessions",
        json={"caller_id": "C01", "role": "coach", "args": {"student_id": "ST003"}},
    )
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "forbidden"

    denied_progress = client.post(
        "/tools/get_progress",
        json={"caller_id": "ST001", "role": "teen", "args": {"student_id": "ST002"}},
    )
    assert denied_progress.status_code == 403
    assert denied_progress.json()["error"]["code"] == "forbidden"
