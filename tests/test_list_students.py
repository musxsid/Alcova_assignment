"""HTTP tests for list_students and shared caller access control."""

import json
from pathlib import Path

from fastapi.testclient import TestClient

SAMPLE_CALLS_PATH = Path(__file__).resolve().parent.parent / "data" / "sample_calls.json"


def _sample_call(tool_name: str) -> dict:
    calls = json.loads(SAMPLE_CALLS_PATH.read_text(encoding="utf-8"))
    return next(item for item in calls if item["tool"] == tool_name)


def test_list_students_matches_sample_call(client: TestClient) -> None:
    sample = _sample_call("list_students")
    resp = client.post("/tools/list_students", json=sample["request"])
    assert resp.status_code == 200
    assert resp.json() == sample["response"]


def test_list_students_parent_with_two_linked_students_p004(client: TestClient) -> None:
    resp = client.post(
        "/tools/list_students",
        json={"caller_id": "P004", "role": "parent", "args": {}},
    )
    assert resp.status_code == 200
    students = resp.json()["data"]["students"]
    assert [s["student_id"] for s in students] == ["ST005", "ST006"]
    assert [s["coach_id"] for s in students] == ["C01", "C02"]
    for student in students:
        assert set(student) == {"student_id", "name", "grade", "coach_id", "status"}


def test_list_students_shared_parents_and_teen_self(client: TestClient) -> None:
    for parent_id in ("P006", "P007"):
        resp = client.post(
            "/tools/list_students",
            json={"caller_id": parent_id, "role": "parent", "args": {}},
        )
        assert resp.status_code == 200
        assert [s["student_id"] for s in resp.json()["data"]["students"]] == ["ST008"]

    teen_resp = client.post(
        "/tools/list_students",
        json={"caller_id": "ST001", "role": "teen", "args": {}},
    )
    assert teen_resp.status_code == 200
    assert [s["student_id"] for s in teen_resp.json()["data"]["students"]] == ["ST001"]


def test_list_students_name_filter_handles_whitespace_and_scope(
    client: TestClient,
) -> None:
    # ST011 is stored as " aarav khanna" and ST003 is "Aarav Mehta"; both belong to C02.
    coach_resp = client.post(
        "/tools/list_students",
        json={"caller_id": "C02", "role": "coach", "args": {"name": "  Aarav  "}},
    )
    assert coach_resp.status_code == 200
    students = coach_resp.json()["data"]["students"]
    assert [s["student_id"] for s in students] == ["ST003", "ST011"]
    assert students[1]["name"] == "aarav khanna"

    # C01 does not coach either Aarav and must not learn they exist.
    other_coach_resp = client.post(
        "/tools/list_students",
        json={"caller_id": "C01", "role": "coach", "args": {"name": "aarav"}},
    )
    assert other_coach_resp.status_code == 200
    assert other_coach_resp.json()["data"]["students"] == []

    # P001 cannot discover ST002 by name filter.
    parent_resp = client.post(
        "/tools/list_students",
        json={"caller_id": "P001", "role": "parent", "args": {"name": "Diya"}},
    )
    assert parent_resp.status_code == 200
    assert parent_resp.json()["data"]["students"] == []


def test_list_students_rejects_unknown_mismatched_and_invalid_inputs(
    client: TestClient,
) -> None:
    for body in (
        {"caller_id": "P999", "role": "parent", "args": {}},
        {"caller_id": "ST001", "role": "parent", "args": {}},
        {"caller_id": "P001", "role": "coach", "args": {}},
    ):
        resp = client.post("/tools/list_students", json=body)
        assert resp.status_code == 403
        assert resp.json()["ok"] is False
        assert resp.json()["error"]["code"] == "forbidden"

    for body in (
        {"caller_id": "P001", "role": "admin", "args": {}},
        {"caller_id": "P001", "role": "parent", "args": {"name": 42}},
        {"caller_id": "P001", "role": "parent", "args": {"unknown": "x"}},
    ):
        resp = client.post("/tools/list_students", json=body)
        assert resp.status_code == 400
        assert resp.json()["ok"] is False
        assert resp.json()["error"]["code"] == "invalid_request"


def test_get_tools_lists_list_students_schema(client: TestClient) -> None:
    resp = client.get("/tools")
    tools = {tool["name"]: tool for tool in resp.json()["data"]["tools"]}
    assert "list_students" in tools
    assert tools["list_students"]["input_schema"]["type"] == "object"
    assert "name" in tools["list_students"]["input_schema"]["properties"]
