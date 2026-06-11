"""
SQLite Kanban 状态机 — 4列看板 + 原子CAS操作 + 心跳回收 + 失败封锁.

列: backlog → in_progress → review → done
"""

import json
import logging
import sqlite3
import threading
import uuid
from datetime import datetime, timedelta
from pathlib import Path

log = logging.getLogger(__name__)

EDU_TO_KANBAN = {
    "backlog": "ready",
    "in_progress": "running",
    "review": "blocked",
    "done": "done",
}
KANBAN_TO_EDU = {v: k for k, v in EDU_TO_KANBAN.items()}

HEARTBEAT_TIMEOUT = 600  # 10 分钟无心跳 → 回收
MAX_FAILURES = 5  # 连续失败 5 次 → 封锁
MAX_CONCURRENT = 3  # 最大并发 in_progress


class BoardManager:
    """SQLite 看板管理器，线程安全，WAL 模式."""

    COLUMNS = ["backlog", "in_progress", "review", "done"]

    def __init__(self, db_path: str = None):
        if db_path is None:
            db_path = str(Path.home() / ".hermes-edu" / "kanban.db")
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._init_db()

    def _conn(self):
        conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=5000")
        return conn

    def _init_db(self):
        with self._conn() as c:
            c.execute("""CREATE TABLE IF NOT EXISTS tasks (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                description TEXT DEFAULT '',
                template TEXT DEFAULT '',
                assignee TEXT DEFAULT 'ai-worker',
                status TEXT DEFAULT 'backlog',
                priority INTEGER DEFAULT 0,
                params TEXT DEFAULT '{}',
                result TEXT DEFAULT '',
                feedback TEXT DEFAULT '',
                failure_count INTEGER DEFAULT 0,
                blocked INTEGER DEFAULT 0,
                heartbeat_at TEXT,
                created_at TEXT,
                updated_at TEXT,
                completed_at TEXT
            )""")
            c.execute("CREATE INDEX IF NOT EXISTS idx_status ON tasks(status)")
            c.execute("CREATE INDEX IF NOT EXISTS idx_assignee ON tasks(assignee)")
            c.commit()

    # ── 原子状态转换 ───────────────────────────────

    def create(self, title: str, assignee: str = "ai-worker", description: str = "",
               template: str = "", priority: int = 0, params: dict = None) -> str:
        """创建任务 → backlog."""
        tid = uuid.uuid4().hex[:12]
        now = datetime.now().isoformat()
        with self._lock:
            with self._conn() as c:
                c.execute(
                    "INSERT INTO tasks (id,title,description,template,assignee,status,priority,params,created_at,updated_at) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (tid, title, description, template, assignee, "backlog", priority,
                     json.dumps(params or {}, ensure_ascii=False), now, now))
                c.commit()
        log.info("Task created: %s [%s]", tid, title)
        return tid

    def claim(self, task_id: str) -> bool:
        """原子认领: backlog → in_progress (CAS)."""
        with self._lock:
            with self._conn() as c:
                cur = c.execute(
                    "UPDATE tasks SET status='in_progress', updated_at=?, heartbeat_at=? "
                    "WHERE id=? AND status='backlog' AND blocked=0",
                    (datetime.now().isoformat(), datetime.now().isoformat(), task_id))
                if cur.rowcount == 0:
                    return False
                c.commit()
        log.info("Claimed: %s", task_id)
        return True

    def complete(self, task_id: str, result: str = "", feedback: str = "") -> bool:
        """完成: in_progress → review."""
        with self._lock:
            with self._conn() as c:
                now = datetime.now().isoformat()
                cur = c.execute(
                    "UPDATE tasks SET status='review', result=?, feedback=?, updated_at=? "
                    "WHERE id=? AND status='in_progress'",
                    (result, feedback, now, task_id))
                if cur.rowcount == 0:
                    return False
                c.commit()
        log.info("Completed → review: %s", task_id)
        return True

    def approve(self, task_id: str) -> bool:
        """审核通过: review → done."""
        with self._lock:
            with self._conn() as c:
                now = datetime.now().isoformat()
                cur = c.execute(
                    "UPDATE tasks SET status='done', completed_at=?, updated_at=? "
                    "WHERE id=? AND status='review'",
                    (now, now, task_id))
                if cur.rowcount == 0:
                    return False
                c.commit()
        log.info("Approved: %s", task_id)
        return True

    def reject(self, task_id: str, feedback: str = "") -> bool:
        """驳回: review → backlog（附修改意见）."""
        with self._lock:
            with self._conn() as c:
                now = datetime.now().isoformat()
                cur = c.execute(
                    "UPDATE tasks SET status='backlog', feedback=?, updated_at=? "
                    "WHERE id=? AND status='review'",
                    (feedback, now, task_id))
                if cur.rowcount == 0:
                    return False
                c.commit()
        log.info("Rejected → backlog: %s", task_id)
        return True

    # ── 心跳 + 回收 ─────────────────────────────────

    def update_heartbeat(self, task_id: str) -> bool:
        """更新任务心跳时间戳."""
        with self._conn() as c:
            cur = c.execute(
                "UPDATE tasks SET heartbeat_at=? WHERE id=? AND status='in_progress'",
                (datetime.now().isoformat(), task_id))
            c.commit()
            return cur.rowcount > 0

    def reclaim_stale(self, timeout: int = None) -> int:
        """回收超时任务: in_progress(无心跳) → backlog."""
        timeout = timeout or HEARTBEAT_TIMEOUT
        with self._lock:
            cutoff = (datetime.now() - timedelta(seconds=timeout)).isoformat()
            with self._conn() as c:
                cur = c.execute(
                    "UPDATE tasks SET status='backlog', updated_at=? "
                    "WHERE status='in_progress' AND (heartbeat_at IS NULL OR heartbeat_at < ?)",
                    (datetime.now().isoformat(), cutoff))
                n = cur.rowcount
                c.commit()
        if n:
            log.warning("Reclaimed %d stale task(s)", n)
        return n

    # ── 失败管理 ───────────────────────────────────

    def increment_failure(self, task_id: str) -> bool:
        """失败计数 +1；达到 MAX_FAILURES 则封锁。返回 True 表示已封锁."""
        with self._lock:
            with self._conn() as c:
                c.execute(
                    "UPDATE tasks SET failure_count=failure_count+1, updated_at=? WHERE id=?",
                    (datetime.now().isoformat(), task_id))
                row = c.execute(
                    "SELECT failure_count FROM tasks WHERE id=?", (task_id,)).fetchone()
                if row and row["failure_count"] >= MAX_FAILURES:
                    c.execute(
                        "UPDATE tasks SET blocked=1, updated_at=? WHERE id=?",
                        (datetime.now().isoformat(), task_id))
                    c.commit()
                    log.warning("Task BLOCKED after %d failures: %s", row["failure_count"], task_id)
                    return True
                c.commit()
        return False

    # ── 查询 ───────────────────────────────────────

    def list_tasks(self, status: str = None, assignee: str = None,
                   limit: int = 200) -> list:
        sql, params = "SELECT * FROM tasks WHERE 1=1", []
        if status:
            sql += " AND status=?"
            params.append(status)
        if assignee:
            sql += " AND assignee=?"
            params.append(assignee)
        sql += " ORDER BY priority DESC, created_at ASC LIMIT ?"
        params.append(limit)
        with self._conn() as c:
            return [dict(r) for r in c.execute(sql, tuple(params)).fetchall()]

    def get_task(self, task_id: str) -> dict | None:
        with self._conn() as c:
            row = c.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
            return dict(row) if row else None

    def stats(self) -> dict:
        with self._conn() as c:
            rows = c.execute(
                "SELECT status, COUNT(*) as n FROM tasks GROUP BY status").fetchall()
            counts = {r["status"]: r["n"] for r in rows}
            for col in self.COLUMNS:
                counts.setdefault(col, 0)
            total = sum(counts.values())
        return {"total": total, "by_status": counts}

    def get_concurrent_count(self) -> int:
        with self._conn() as c:
            row = c.execute(
                "SELECT COUNT(*) as n FROM tasks WHERE status=?", ("in_progress",)).fetchone()
            return row["n"]

    def get_blocked_tasks(self) -> list:
        with self._conn() as c:
            return [dict(r) for r in c.execute(
                "SELECT * FROM tasks WHERE blocked=1 ORDER BY updated_at DESC").fetchall()]
