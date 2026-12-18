"""Shared pytest fixtures for isolated HTTP tests."""

from pathlib import Path
import sys

import pytest
from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.main import create_app


@pytest.fixture
def log_path(tmp_path: Path) -> Path:
    return tmp_path / "actions_log.jsonl"


@pytest.fixture
def client(log_path: Path) -> TestClient:
    return TestClient(create_app(log_path=log_path))
