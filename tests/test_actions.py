"""HTTP tests for action tools, policy guardrails, logging, and reset."""

import json
from pathlib import Path

from fastapi.testclient import TestClient

SAMPLE_CALLS_PATH = Path(__file__).resolve().parent.parent / "data" / "sample_calls.json"


def _sample_call(tool_name: str) -> dict:
    calls = json.loads(SAMPLE_CALLS_PATH.read_text(encoding="utf-8"))
    return next(item for item in calls if item["tool"] == tool_name)


def _read_log_lines(log_path: Path) -> list[dict]:
    if not log_path.exists():
        return []
    text = log_path.read_text(encoding="utf-8").strip()
    if not text:
        return []
    return [json.loads(line) for line in text.splitlines()]


def test_action_sample_calls_and_id_shapes(
    client: TestClient, log_path: Path
) -> None:
    resched_sample = _sample_call("reschedule_session")
    resched_resp = client.post("/tools/reschedule_session", json=resched_sample["request"])
    assert resched_resp.status_code == 200
    assert resched_resp.json() == resched_sample["response"]

    esc_sample = _sample_call("escalate_to_coach")
    esc_resp = client.post("/tools/escalate_to_coach", json=esc_sample["request"])
    assert esc_resp.status_code == 200
    esc_task = esc_resp.json()["data"]["task"]
    assert isinstance(esc_task["task_id"], str) and esc_task["task_id"]
    assert esc_task["student_id"] == "ST009"
    assert esc_task["coach_id"] == "C02"
    assert esc_task["reason"] == "mentor_change"

    fb_sample = _sample_call("log_feedback")
    fb_resp = client.post("/tools/log_feedback", json=fb_sample["request"])
    assert fb_resp.status_code == 200
    fb_item = fb_resp.json()["data"]["feedback"]
    assert isinstance(fb_item["feedback_id"], str) and fb_item["feedback_id"]
    assert fb_item["student_id"] == "ST010"

    entries = _read_log_lines(log_path)
    assert [e["tool"] for e in entries] == [
        "reschedule_session",
        "escalate_to_coach",
        "log_feedback",
    ]


def test_reschedule_read_reset_read_round_trip(
    client: TestClient, log_path: Path
) -> None:
    def get_s005_start() -> str:
        resp = client.post(
            "/tools/list_sessions",
            json={
                "caller_id": "P014",
                "role": "parent",
                "args": {"student_id": "ST014", "status": "upcoming"},
            },
        )
        sessions = {s["session_id"]: s for s in resp.json()["data"]["sessions"]}
        return sessions["S005"]["start"]

    assert get_s005_start() == "2026-12-29T16:30:00+05:30"

    move_resp = client.post(
        "/tools/reschedule_session",
        json={
            "caller_id": "P014",
            "role": "parent",
            "args": {
                "session_id": "S005",
                "new_datetime": "2026-12-28T12:00:00Z",  # 17:30+05:30 IST
            },
        },
    )
    assert move_resp.status_code == 200
    assert get_s005_start() == "2026-12-28T17:30:00+05:30"
    assert len(_read_log_lines(log_path)) == 1

    reset_resp = client.post("/reset")
    assert reset_resp.status_code == 200
    assert reset_resp.json() == {"ok": True, "data": {"reset": True}}
    assert get_s005_start() == "2026-12-29T16:30:00+05:30"
    assert _read_log_lines(log_path) == []


def test_reschedule_rejects_unauthorized_and_missing_sessions(
    client: TestClient, log_path: Path
) -> None:
    denied = client.post(
        "/tools/reschedule_session",
        json={
            "caller_id": "P001",
            "role": "parent",
            "args": {
                "session_id": "S005",
                "new_datetime": "2026-12-28T17:30:00+05:30",
            },
        },
    )
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "forbidden"
    assert "ST014" not in denied.text
    assert "Nikhil" not in denied.text

    missing = client.post(
        "/tools/reschedule_session",
        json={
            "caller_id": "P001",
            "role": "parent",
            "args": {
                "session_id": "S999",
                "new_datetime": "2026-12-28T17:30:00+05:30",
            },
        },
    )
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "not_found"
    assert _read_log_lines(log_path) == []


def test_reschedule_policy_and_validation_guardrails(
    client: TestClient, log_path: Path
) -> None:
    invalid_cases = [
        # Past session still marked "scheduled" (S006 on 2026-12-15).
        ("P002", "parent", "S006", "2026-12-28T17:00:00+05:30"),
        # Future cancelled session (S009).
        ("P005", "parent", "S009", "2026-12-28T17:00:00+05:30"),
        # Already completed session (S010).
        ("P003", "parent", "S010", "2026-12-28T17:00:00+05:30"),
        # Less than 12 hours' notice from meta.json now (S007 is 1.5h away).
        ("P008", "parent", "S007", "2026-12-28T17:00:00+05:30"),
        # Naive timestamp without timezone offset.
        ("P014", "parent", "S005", "2026-12-28T17:30:00"),
        # Date-only string.
        ("P014", "parent", "S005", "2026-12-28"),
        # New time in the past relative to meta.json now.
        ("P014", "parent", "S005", "2026-12-20T17:30:00+05:30"),
        # Inside winter break (30 Dec to 3 Jan, FAQ F016).
        ("P014", "parent", "S005", "2026-12-31T17:00:00+05:30"),
        ("P014", "parent", "S005", "2027-01-03T17:00:00+05:30"),
        # Conflicts with same student's existing session S067 (2026-12-26T18:00+05:30).
        ("P014", "parent", "S005", "2026-12-26T18:15:00+05:30"),
        # Conflicts with same mentor M01's session S002 (2026-12-26T16:00+05:30).
        ("ST001", "teen", "S001", "2026-12-26T16:00:00+05:30"),
    ]
    for caller_id, role, session_id, new_dt in invalid_cases:
        resp = client.post(
            "/tools/reschedule_session",
            json={
                "caller_id": caller_id,
                "role": role,
                "args": {"session_id": session_id, "new_datetime": new_dt},
            },
        )
        assert resp.status_code == 400, (session_id, new_dt)
        assert resp.json()["error"]["code"] == "invalid_request", (session_id, new_dt)

    assert _read_log_lines(log_path) == []


def test_reschedule_enforces_three_per_month_limit_from_latest_faq(
    client: TestClient, log_path: Path
) -> None:
    # FAQ F017 (newer) allows 3 reschedules/month, superseding F002 (2/month).
    for new_dt in (
        "2026-12-22T15:00:00+05:30",
        "2026-12-23T15:00:00+05:30",
        "2026-12-24T15:00:00+05:30",
    ):
        ok = client.post(
            "/tools/reschedule_session",
            json={
                "caller_id": "P004",
                "role": "parent",
                "args": {"session_id": "S003", "new_datetime": new_dt},
            },
        )
        assert ok.status_code == 200, new_dt

    fourth = client.post(
        "/tools/reschedule_session",
        json={
            "caller_id": "P004",
            "role": "parent",
            "args": {"session_id": "S003", "new_datetime": "2026-12-25T15:00:00+05:30"},
        },
    )
    assert fourth.status_code == 400
    assert fourth.json()["error"]["code"] == "invalid_request"
    assert len(_read_log_lines(log_path)) == 3


def test_escalate_and_feedback_auth_validation_and_unique_ids(
    client: TestClient, log_path: Path
) -> None:
    # Multi-student caller omitting student_id gets needs_clarification.
    clarify = client.post(
        "/tools/escalate_to_coach",
        json={
            "caller_id": "P004",
            "role": "parent",
            "args": {"reason": "schedule_clash", "summary": "Needs new slot"},
        },
    )
    assert clarify.status_code == 400
    assert clarify.json()["error"]["code"] == "needs_clarification"

    # Cross-scope denied for both actions.
    for tool_name, args in (
        ("escalate_to_coach", {"student_id": "ST002", "reason": "billing", "summary": "Question"}),
        ("log_feedback", {"student_id": "ST002", "text": "Great mentor"}),
    ):
        denied = client.post(
            f"/tools/{tool_name}",
            json={"caller_id": "P001", "role": "parent", "args": args},
        )
        assert denied.status_code == 403
        assert denied.json()["error"]["code"] == "forbidden"

    # Blank strings rejected.
    blank_fb = client.post(
        "/tools/log_feedback",
        json={"caller_id": "ST010", "role": "teen", "args": {"student_id": "ST010", "text": "  "}},
    )
    assert blank_fb.status_code == 400
    assert blank_fb.json()["error"]["code"] == "invalid_request"
    assert _read_log_lines(log_path) == []

    # Paused student ST013 can still escalate and leave feedback; IDs are unique.
    t1 = client.post(
        "/tools/escalate_to_coach",
        json={
            "caller_id": "P013",
            "role": "parent",
            "args": {"student_id": "ST013", "reason": "unpause", "summary": "Ready to resume."},
        },
    ).json()["data"]["task"]["task_id"]
    t2 = client.post(
        "/tools/escalate_to_coach",
        json={
            "caller_id": "C03",
            "role": "coach",
            "args": {"student_id": "ST013", "reason": "follow_up", "summary": "Check-in scheduled."},
        },
    ).json()["data"]["task"]["task_id"]
    assert t1 != t2

    f1 = client.post(
        "/tools/log_feedback",
        json={"caller_id": "ST013", "role": "teen", "args": {"student_id": "ST013", "text": "One"}},
    ).json()["data"]["feedback"]["feedback_id"]
    f2 = client.post(
        "/tools/log_feedback",
        json={"caller_id": "ST013", "role": "teen", "args": {"student_id": "ST013", "text": "Two"}},
    ).json()["data"]["feedback"]["feedback_id"]
    assert f1 != f2
    assert len(_read_log_lines(log_path)) == 4


def test_get_tools_returns_all_eight_tool_schemas(client: TestClient) -> None:
    resp = client.get("/tools")
    assert resp.status_code == 200
    tools = resp.json()["data"]["tools"]
    names = [t["name"] for t in tools]
    assert names == [
        "list_students",
        "get_roadmap",
        "list_sessions",
        "get_progress",
        "search_faqs",
        "reschedule_session",
        "escalate_to_coach",
        "log_feedback",
    ]
    for tool in tools:
        assert isinstance(tool["description"], str) and len(tool["description"]) > 20
        assert tool["input_schema"]["type"] == "object"
        assert tool["input_schema"]["additionalProperties"] is False
