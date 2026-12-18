"""HTTP tests for the scaffolded service endpoints and error envelope."""

from pathlib import Path

from fastapi.testclient import TestClient

from app.main import create_app


def make_client(tmp_path: Path) -> TestClient:
    return TestClient(create_app(log_path=tmp_path / "actions_log.jsonl"))


def test_get_tools_returns_envelope(tmp_path: Path) -> None:
    client = make_client(tmp_path)
    resp = client.get("/tools")
    assert resp.status_code == 200
    body = resp.json()
    assert body["ok"] is True
    assert isinstance(body["data"]["tools"], list)


def test_unknown_tool_returns_not_found_envelope(tmp_path: Path) -> None:
    client = make_client(tmp_path)
    resp = client.post(
        "/tools/does_not_exist",
        json={"caller_id": "P001", "role": "parent", "args": {}},
    )
    assert resp.status_code == 404
    body = resp.json()
    assert body["ok"] is False
    assert body["error"]["code"] == "not_found"


def test_invalid_json_and_envelope_errors(tmp_path: Path) -> None:
    client = make_client(tmp_path)

    bad_json = client.post(
        "/tools/list_students",
        content="{not json",
        headers={"content-type": "application/json"},
    )
    assert bad_json.status_code == 400
    assert bad_json.json()["ok"] is False
    assert bad_json.json()["error"]["code"] == "invalid_request"

    missing_caller = client.post(
        "/tools/list_students",
        json={"role": "parent", "args": {}},
    )
    assert missing_caller.status_code == 400
    assert missing_caller.json()["error"]["code"] == "invalid_request"

    bad_args = client.post(
        "/tools/list_students",
        json={"caller_id": "P001", "role": "parent", "args": ["not", "a", "dict"]},
    )
    assert bad_args.status_code == 400
    assert bad_args.json()["error"]["code"] == "invalid_request"


def test_reset_creates_empty_action_log(tmp_path: Path) -> None:
    log_path = tmp_path / "actions_log.jsonl"
    log_path.write_text('{"tool":"dummy"}\n', encoding="utf-8")
    client = TestClient(create_app(log_path=log_path))

    resp = client.post("/reset")
    assert resp.status_code == 200
    assert resp.json() == {"ok": True, "data": {"reset": True}}
    assert log_path.read_text(encoding="utf-8") == ""
