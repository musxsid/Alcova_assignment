"""In-memory data store loaded from the supplied JSON fixtures."""

from __future__ import annotations

import json
import os
import threading
from datetime import date, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DATA_DIR = REPO_ROOT / "data"
DEFAULT_LOG_PATH = REPO_ROOT / "actions_log.jsonl"


def normalize_id(raw_id: str) -> str:
    return raw_id.strip().upper()


def parse_progress_date(raw_date: str) -> date:
    """Parse observed fixture date formats (YYYY-MM-DD and DD/MM/YYYY)."""
    text = raw_date.strip()
    if "-" in text:
        return date.fromisoformat(text)
    if "/" in text:
        return datetime.strptime(text, "%d/%m/%Y").date()
    raise ValueError(f"Unsupported progress date format: {raw_date!r}")


def parse_session_datetime(raw_dt: str) -> datetime:
    """Parse an ISO 8601 timestamp with an explicit timezone offset."""
    dt = datetime.fromisoformat(raw_dt.strip())
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise ValueError(f"Timestamp is missing timezone offset: {raw_dt!r}")
    return dt


class AppStore:
    """Holds normalized fixture data, simulated state, and the action log path."""

    def __init__(
        self,
        data_dir: Path | None = None,
        log_path: Path | None = None,
    ) -> None:
        self.data_dir = Path(data_dir) if data_dir is not None else DEFAULT_DATA_DIR
        env_log = os.getenv("ACTIONS_LOG_PATH")
        self.log_path = (
            Path(log_path)
            if log_path is not None
            else Path(env_log) if env_log else DEFAULT_LOG_PATH
        )
        self.lock = threading.Lock()
        self._load_fixtures()

    def _read_json(self, filename: str) -> Any:
        return json.loads((self.data_dir / filename).read_text(encoding="utf-8"))

    def _load_fixtures(self) -> None:
        meta = self._read_json("meta.json")
        self.tz = ZoneInfo(meta["timezone"])
        self.now = parse_session_datetime(meta["now"]).astimezone(self.tz)
        self.today = self.now.date()

        self.students: dict[str, dict[str, Any]] = {}
        for row in self._read_json("students.json"):
            student = dict(row)
            sid = normalize_id(student["student_id"])
            student["student_id"] = sid
            student["name"] = student["name"].strip()
            student["coach_id"] = normalize_id(student["coach_id"])
            student["parent_ids"] = [normalize_id(pid) for pid in student["parent_ids"]]
            self.students[sid] = student

        self.parents: dict[str, dict[str, Any]] = {}
        for row in self._read_json("parents.json"):
            parent = dict(row)
            pid = normalize_id(parent["parent_id"])
            parent["parent_id"] = pid
            parent["student_ids"] = [normalize_id(sid) for sid in parent["student_ids"]]
            self.parents[pid] = parent

        self.coaches: dict[str, dict[str, Any]] = {}
        for row in self._read_json("coaches.json"):
            coach = dict(row)
            cid = normalize_id(coach["coach_id"])
            coach["coach_id"] = cid
            coach["student_ids"] = [normalize_id(sid) for sid in coach["student_ids"]]
            self.coaches[cid] = coach

        self.roadmaps: dict[str, dict[str, Any]] = {}
        for row in self._read_json("roadmaps.json"):
            sid = normalize_id(row["student_id"])
            self.roadmaps[sid] = row

        # Deduplicate repeated session records (S057 appears twice identically in fixtures).
        self.sessions: dict[str, dict[str, Any]] = {}
        for row in self._read_json("sessions.json"):
            sid = normalize_id(row["session_id"])
            if sid in self.sessions:
                continue
            session = dict(row)
            session["session_id"] = sid
            session["student_id"] = normalize_id(session["student_id"])
            session["start_dt"] = parse_session_datetime(session["start"]).astimezone(self.tz)
            session["start"] = session["start_dt"].isoformat()
            self.sessions[sid] = session

        self.progress_logs: list[dict[str, Any]] = []
        for row in self._read_json("progress_logs.json"):
            entry = dict(row)
            entry["student_id"] = normalize_id(entry["student_id"])
            entry["parsed_date"] = parse_progress_date(entry["date"])
            entry["date"] = entry["parsed_date"].isoformat()
            self.progress_logs.append(entry)

        self.faqs: list[dict[str, Any]] = []
        for row in self._read_json("faqs.json"):
            faq = dict(row)
            faq["parsed_updated_at"] = date.fromisoformat(faq["updated_at"])
            self.faqs.append(faq)

        self.tasks: list[dict[str, Any]] = []
        self.feedback_entries: list[dict[str, Any]] = []
        self.reschedule_counts: dict[tuple[str, str], int] = {}
        self._task_seq = 0
        self._feedback_seq = 0

    def next_task_id(self) -> str:
        self._task_seq += 1
        return f"T-{self._task_seq:04d}"

    def next_feedback_id(self) -> str:
        self._feedback_seq += 1
        return f"FB-{self._feedback_seq:04d}"

    def append_action(self, record: dict[str, Any]) -> None:
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        with self.log_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")

    def reset(self) -> None:
        with self.lock:
            self._load_fixtures()
            self.log_path.parent.mkdir(parents=True, exist_ok=True)
            self.log_path.write_text("", encoding="utf-8")
