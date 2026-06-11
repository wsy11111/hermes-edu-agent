"""
学生画像持久化 — 每学生独立 JSON 文件，线程安全写入.
"""

import json
import logging
import threading
from datetime import datetime
from pathlib import Path

log = logging.getLogger(__name__)

def _default_store_dir() -> Path:
    try:
        from hermes_constants import get_hermes_home
        return get_hermes_home() / "edu" / "student-profiles"
    except ImportError:
        return Path.home() / ".hermes-edu" / "student-profiles"

DEFAULT_STORE_DIR = _default_store_dir()


class ProfileStore:
    """JSON 文件持久化，每学生一个文件."""

    def __init__(self, store_dir: str = None):
        self.dir = Path(store_dir or DEFAULT_STORE_DIR)
        self.dir.mkdir(parents=True, exist_ok=True)
        self._locks: dict[str, threading.Lock] = {}
        self._global_lock = threading.Lock()

    def _get_lock(self, student_id: str) -> threading.Lock:
        with self._global_lock:
            if student_id not in self._locks:
                self._locks[student_id] = threading.Lock()
            return self._locks[student_id]

    def _path(self, student_id: str) -> Path:
        return self.dir / f"{student_id}.json"

    def load(self, student_id: str) -> dict:
        """加载学生画像，不存在则返回空字典."""
        path = self._path(student_id)
        if not path.exists():
            return {"student_id": student_id, "tags": {}, "history": []}
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except (json.JSONDecodeError, OSError) as e:
            log.warning("Failed to load profile for %s: %s", student_id, e)
            return {"student_id": student_id, "tags": {}, "history": []}

    def save(self, student_id: str, profile: dict):
        """保存学生画像（原子写入）."""
        lock = self._get_lock(student_id)
        with lock:
            profile["updated_at"] = datetime.now().isoformat()
            path = self._path(student_id)
            tmp = path.with_suffix(".tmp")
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(profile, f, ensure_ascii=False, indent=2)
            tmp.replace(path)

    def list_students(self) -> list:
        """列出所有有画像的学生ID."""
        students = []
        for f in self.dir.glob("*.json"):
            students.append(f.stem)
        return sorted(students)
