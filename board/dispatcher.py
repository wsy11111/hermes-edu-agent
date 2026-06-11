"""
看板调度器 — 30s 轮询 + 自动分派 + 心跳监控 + 过期回收 + 封锁检测.

后台线程常驻运行，模拟原项目的 Dispatcher + Worker 模式。
"""

import logging
import threading
import time
from datetime import datetime

from .manager import BoardManager, HEARTBEAT_TIMEOUT, MAX_CONCURRENT

log = logging.getLogger(__name__)

POLL_INTERVAL = 30  # 秒


class Dispatcher:
    """看板调度器: 30s 轮询 backlog → 认领 → (模拟)AI Worker 执行 → review."""

    def __init__(self, board: BoardManager, agent=None,
                 poll_interval: int = POLL_INTERVAL):
        self.board = board
        self.agent = agent  # EduAgent 实例，用于执行任务
        self.poll_interval = poll_interval
        self._running = False
        self._thread: threading.Thread | None = None

    # ── 调度循环 ──

    def _tick(self):
        """单次轮询周期."""
        # 1. 回收超时任务
        reclaimed = self.board.reclaim_stale(HEARTBEAT_TIMEOUT)
        if reclaimed:
            log.info("Tick: reclaimed %d stale tasks", reclaimed)

        # 2. 检查并封锁连续失败任务
        blocked_tasks = self.board.get_blocked_tasks()
        if blocked_tasks:
            log.warning("Tick: %d blocked task(s) need manual intervention", len(blocked_tasks))

        # 3. 检查并发上限
        concurrent = self.board.get_concurrent_count()
        available = MAX_CONCURRENT - concurrent
        if available <= 0:
            log.debug("Tick: max concurrent (%d) reached, skip dispatch", MAX_CONCURRENT)
            return 0

        # 4. 认领并执行 backlog 任务
        backlog = self.board.list_tasks(status="backlog", limit=available)
        dispatched = 0
        for task in backlog:
            if not self.board.claim(task["id"]):
                continue

            dispatched += 1
            log.info("Tick: dispatched task %s [%s]", task["id"], task["title"])

            # 异步执行（在独立线程中，避免阻塞 tick）
            threading.Thread(
                target=self._execute_task, args=(task,),
                name=f"worker-{task['id']}", daemon=True
            ).start()

        return dispatched

    def _execute_task(self, task: dict):
        """执行单个看板任务（以 AI Worker 身份，注入学生画像）."""
        task_id = task["id"]
        log.info("Worker executing: %s [%s]", task_id, task["title"])

        try:
            # 心跳线程
            heartbeat_stop = threading.Event()

            def _heartbeat():
                while not heartbeat_stop.is_set():
                    self.board.update_heartbeat(task_id)
                    time.sleep(60)

            hb_thread = threading.Thread(target=_heartbeat, daemon=True)
            hb_thread.start()

            # 解析任务参数，提取学生名和角色
            params = task.get("params", {})
            if isinstance(params, str):
                try:
                    import json
                    params = json.loads(params)
                except Exception:
                    params = {}
            student_name = params.get("student_name", "")
            task_template = task.get("template", "")

            # 选择合适的角色执行
            # 家长报告 → parent 角色；其他 → teacher 角色
            role = "parent" if task_template == "parent_report" else "teacher"

            # 执行 — agent 带学生画像注入
            result_text = ""
            # 用描述作 prompt，空则用标题
            task_prompt = task.get("description", "").strip() or task.get("title", "")
            if self.agent and task_prompt:
                try:
                    result_text = self.agent.chat(
                        task_prompt,
                        role=role,
                        student_name=student_name,
                    )
                    # 双源融合更新学生画像
                    if student_name and student_name in self.agent.profiles:
                        try:
                            llm_analysis = self.agent.analyze_profile(
                                user_message=task["description"],
                                assistant_response=result_text,
                                student_name=student_name)
                            self.agent.profiles[student_name].sync_turn(
                                user_message=task["description"],
                                assistant_response=result_text,
                                llm_analysis=llm_analysis)
                        except Exception as e:
                            log.warning("Profile sync failed for %s: %s", student_name, e)
                except Exception as e:
                    log.error("Worker: agent execution failed for %s: %s", task_id, e)
                    result_text = f"执行失败: {e}"
            else:
                result_text = f"任务 [{task['title']}] 已处理（Agent 未初始化或 prompt 为空）"

            # 完成 → review
            heartbeat_stop.set()
            hb_thread.join(timeout=2)
            self.board.complete(task_id, result=result_text)

        except Exception as e:
            log.exception("Worker: task %s crashed: %s", task_id, e)
            blocked = self.board.increment_failure(task_id)
            if blocked:
                log.error("Worker: task %s BLOCKED after max failures", task_id)

    # ── 生命周期 ──

    def _loop(self):
        log.info("Dispatcher started (poll=%ds, max_concurrent=%d)", self.poll_interval, MAX_CONCURRENT)
        while self._running:
            try:
                self._tick()
            except Exception as e:
                log.exception("Tick error: %s", e)
            time.sleep(self.poll_interval)

    def start(self):
        if self._running:
            return
        self._running = True
        self._thread = threading.Thread(target=self._loop, daemon=True, name="dispatcher")
        self._thread.start()

    def stop(self):
        self._running = False
        if self._thread:
            self._thread.join(timeout=5)
