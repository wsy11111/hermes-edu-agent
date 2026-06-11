"""
Cron 调度器 — croniter + grace_window + catchup_window + 后台线程.

关键机制:
  - grace_window 5min: 任务到了预定时间，但调度器可能晚几分钟才轮到它。没超过5分钟照常执行。
  - catchup_window 2h: 错过时间在2小时内，恢复后补跑一次。超过2小时跳到下一次预定时间不补。
  - max_runtime 3min: 单个任务执行超过3分钟视为异常，记录并跳过。
"""

import logging
import os
import threading
import time
from datetime import datetime, timedelta
from typing import List

import yaml

from .jobs import BUILTIN_JOBS, AlertRules

log = logging.getLogger(__name__)

GRACE_WINDOW = 300  # 5 分钟
CATCHUP_WINDOW = 7200  # 2 小时
MAX_RUNTIME = 180  # 3 分钟


class CronScheduler:
    """定时任务调度器."""

    def __init__(self, config: dict = None, agent=None, board=None,
                 config_path: str = None):
        self.cfg = (config or {}).get("cron", {})
        self.agent = agent
        self.board = board
        self.alert_rules = AlertRules(board=board)
        self.poll_interval = self.cfg.get("poll_interval", 30)
        self._jobs: list = []
        self._running = False
        self._thread: threading.Thread | None = None
        self._job_lock = threading.Lock()  # 保护 _jobs 的并发访问

        # 平台钩子
        self._delivery_hooks: list = []

        self._load(config_path)

    def _load(self, config_path: str = None):
        """从 config 和内置定义加载任务."""
        self._jobs = []

        # 1. 内置任务
        for j in BUILTIN_JOBS:
            self._jobs.append({
                **j,
                "source": "builtin",
                "last_run_at": None,
                "last_status": None,
                "last_result": None,
                "run_count": 0,
                "_next_run": None,
            })

        # 2. YAML 配置中的额外任务
        if config_path and os.path.exists(config_path):
            with open(config_path, encoding="utf-8") as f:
                ext_cfg = yaml.safe_load(f) or {}
            for j in ext_cfg.get("cron", {}).get("jobs", []) or []:
                self._jobs.append({
                    "id": j.get("id", f"ext-{len(self._jobs)}"),
                    "name": j.get("name", "unnamed"),
                    "schedule": j.get("schedule", ""),
                    "prompt": j.get("prompt", ""),
                    "description": j.get("description", ""),
                    "enabled": j.get("enabled", True),
                    "source": "config",
                    "last_run_at": None,
                    "last_status": None,
                    "last_result": None,
                    "run_count": 0,
                    "_next_run": None,
                })

        log.info("Loaded %d cron jobs (%d builtin + %d config)",
                 len(self._jobs),
                 sum(1 for j in self._jobs if j["source"] == "builtin"),
                 sum(1 for j in self._jobs if j["source"] == "config"))

    def add_delivery_hook(self, hook):
        """注册推送钩子: hook(job_name, result_text)."""
        self._delivery_hooks.append(hook)

    def get_jobs(self) -> list:
        with self._job_lock:
            return [{k: v for k, v in j.items() if not k.startswith("_")}
                    for j in self._jobs]

    def trigger(self, job_id: str) -> bool:
        for j in self._jobs:
            if j["id"] == job_id:
                threading.Thread(target=self._execute, args=(j,), daemon=True).start()
                return True
        return False

    def _execute(self, job: dict):
        log.info("Cron executing: %s [%s]", job["name"], job["id"])
        start = time.time()
        try:
            if self.agent:
                result = self.agent.chat(job["prompt"], role="teacher")
                job["last_status"] = "ok"
                job["last_result"] = result
                # 推送
                if result and "[SILENT]" not in result.upper():
                    for hook in self._delivery_hooks:
                        try:
                            hook(job["name"], result)
                        except Exception as e:
                            log.error("Delivery hook failed: %s", e)
            else:
                job["last_status"] = "error"
                job["last_result"] = "Agent not initialized"
        except Exception as e:
            log.error("Cron job '%s' failed: %s", job["name"], e)
            job["last_status"] = "error"
            job["last_result"] = str(e)
        finally:
            with self._job_lock:
                job["last_run_at"] = datetime.now().isoformat()
                job["run_count"] += 1
            elapsed = time.time() - start
            if elapsed > MAX_RUNTIME:
                log.warning("Cron job '%s' exceeded max runtime: %.1fs", job["name"], elapsed)

    def _next_run(self, expr: str) -> datetime | None:
        if not expr:
            return None
        try:
            from croniter import croniter
            return croniter(expr, datetime.now()).get_next(datetime)
        except Exception as e:
            log.warning("Bad cron expr '%s': %s", expr, e)
            return None

    def _should_run(self, job: dict, now: datetime) -> bool:
        """判断是否该执行 — 处理 grace_window 和 catchup_window."""
        if job["_next_run"] is None:
            return False

        diff = (now - job["_next_run"]).total_seconds()

        # 在预定时间 ± grace_window 内 → 执行
        if abs(diff) <= GRACE_WINDOW:
            return True

        # 错过了但还在 catchup_window 内 → 补跑一次
        if 0 < diff <= CATCHUP_WINDOW:
            log.info("Catchup run for '%s' (missed by %.0fs)", job["name"], diff)
            return True

        # 超过 catchup_window → 跳过，直接计算下次
        if diff > CATCHUP_WINDOW:
            log.warning("Skipping '%s': missed by %.0fs > catchup %ds",
                        job["name"], diff, CATCHUP_WINDOW)
            job["_next_run"] = self._next_run(job["schedule"])
            return False

        return False

    def _loop(self):
        log.info("Cron scheduler started (poll=%ds, grace=%ds, catchup=%ds)",
                 self.poll_interval, GRACE_WINDOW, CATCHUP_WINDOW)

        # 初始化下次运行时间
        for j in self._jobs:
            if j["enabled"] and j["schedule"]:
                j["_next_run"] = self._next_run(j["schedule"])

        while self._running:
            now = datetime.now()
            for j in self._jobs:
                if not j["enabled"] or not j["schedule"]:
                    continue
                if j["_next_run"] is None:
                    j["_next_run"] = self._next_run(j["schedule"])
                    continue
                if j["_next_run"] <= now + timedelta(seconds=GRACE_WINDOW):
                    if self._should_run(j, now):
                        self._execute(j)
                        j["_next_run"] = self._next_run(j["schedule"])
                    elif j["_next_run"] < now - timedelta(seconds=CATCHUP_WINDOW):
                        j["_next_run"] = self._next_run(j["schedule"])
            time.sleep(self.poll_interval)

    def start(self):
        if self._running:
            return
        self._running = True
        self._thread = threading.Thread(target=self._loop, daemon=True, name="cron-scheduler")
        self._thread.start()

    def stop(self):
        self._running = False
        if self._thread:
            self._thread.join(timeout=5)
