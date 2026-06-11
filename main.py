#!/usr/bin/env python3
"""
Hermes Edu Agent — K12 编程教育 AI 智能体系统
================================================
模块化架构，完整覆盖:
  1. B端教学看板 (board/)      — SQLite 4列 Kanban + 调度器 + 5种任务模板
  2. 定时任务调度 (cron/)       — croniter + 5个内置任务 + 4条预警规则
  3. Agent 循环 (agent/)        — OpenAI tool-calling + 6个工具 + 5个教学技能
  4. 学生画像 (profile/)        — 六维标签 + EMA 置信度 + JSON 持久化
  5. 知识库 RAG (rag/)          — 三路检索 + 14条预置数据 + 38个触发词
  6. Web 面板 (web/)            — FastAPI + 内嵌 HTML + 看板/对话/定时/画像

启动:  python main.py                # 默认 :8000
       python main.py --port 8080    # 指定端口
       python main.py --no-cron      # 关闭定时任务
       python main.py --no-dispatch  # 关闭看板调度器
"""

import argparse
import logging
import os
import sys
from contextlib import asynccontextmanager
from pathlib import Path

import yaml

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("main")

# ── 路径 ──
EDU_HOME = Path(os.environ.get("HERMES_EDU_HOME", Path.home() / ".hermes-edu"))
EDU_HOME.mkdir(parents=True, exist_ok=True)
PROJECT_DIR = Path(__file__).parent.resolve()


def load_config(path: str = None) -> dict:
    candidates = [Path(p) for p in [
        path, PROJECT_DIR / "config.yaml", EDU_HOME / "config.yaml"
    ] if p]
    for p in candidates:
        if p.exists():
            with open(p, encoding="utf-8") as f:
                return yaml.safe_load(f) or {}
    log.warning("No config.yaml found, using defaults")
    return {}


# ── 全局组件 ──
_board = None
_agent = None
_scheduler = None
_dispatcher = None
_profiles = {}
_rag = None
_store = None


def main():
    parser = argparse.ArgumentParser(description="Hermes Edu Agent v2")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--no-cron", action="store_true")
    parser.add_argument("--no-dispatch", action="store_true")
    parser.add_argument("--config", default=None)
    parser.add_argument("--demo-students", type=int, default=3,
                        help="Number of demo students to create (default: 3)")
    args = parser.parse_args()

    cfg = load_config(args.config)

    # ── 初始化模块 ──
    global _board, _agent, _scheduler, _dispatcher, _profiles, _rag, _store

    # 1. 数据层
    from profile.store import ProfileStore
    _store = ProfileStore()

    # 2. 看板
    from board import BoardManager
    board_cfg = cfg.get("board", {})
    db_path = str(Path(board_cfg.get("db_path",
                    str(EDU_HOME / "kanban.db"))).expanduser())
    _board = BoardManager(db_path)

    # 3. RAG
    from rag import EduRAG
    _rag = EduRAG()

    # 4. 学生画像 — 创建演示学生
    from profile import StudentProfile
    demo_names = [f"学生{i}" for i in range(1, args.demo_students + 1)]
    for name in demo_names:
        p = StudentProfile(name, store=_store)
        # 预设一些演示数据
        p.update_tag("learning_style", "visual", 0.7)
        p.update_tag("emotional_state", "positive", 0.6)
        p.update_tag("interest", "game", 0.8)
        p.update_tag("interaction", "active", 0.5)
        p.update_knowledge("循环", 0.65)
        p.update_knowledge("变量", 0.8)
        p.update_knowledge("条件", 0.45)
        p.update_knowledge("列表", 0.3)
        p.save()
        _profiles[name] = p
    log.info("Loaded %d student profile(s): %s", len(_profiles), demo_names)

    # 5. Agent
    from agent import EduAgent
    _agent = EduAgent(cfg)
    _agent.board = _board
    _agent.rag = _rag
    _agent.profiles = _profiles

    # 6. 看板调度器
    from board import Dispatcher
    _dispatcher = Dispatcher(_board, agent=_agent,
                             poll_interval=board_cfg.get("poll_interval", 30))

    # 7. 定时任务
    from cron import CronScheduler
    _scheduler = CronScheduler(cfg, agent=_agent, board=_board,
                               config_path=args.config)
    # 注册企微推送钩子（如果有）
    wecom_hook = os.environ.get("WECOM_WEBHOOK_URL")
    if wecom_hook:
        def _wecom_deliver(job_name: str, result: str):
            import requests
            try:
                requests.post(wecom_hook, json={
                    "msgtype": "markdown",
                    "markdown": {"content": f"## {job_name}\n{result[:2000]}"}
                }, timeout=10)
            except Exception as e:
                log.warning("WeCom delivery failed: %s", e)
        _scheduler.add_delivery_hook(_wecom_deliver)
        log.info("WeCom delivery hook registered")

    # 8. Web API
    from web import create_app, KANBAN_HTML
    app = create_app(board=_board, agent=_agent, scheduler=_scheduler,
                     profiles=_profiles, kanban_html=KANBAN_HTML)

    # ── 生命周期 ──
    @asynccontextmanager
    async def lifespan(_app):
        # Startup
        if not args.no_dispatch:
            _dispatcher.start()
        if not args.no_cron:
            _scheduler.start()
        log.info("=" * 56)
        log.info("Hermes Edu Agent v2 启动完成")
        log.info("  面板:    http://localhost:%d", args.port)
        log.info("  对话API: POST /api/agent/chat")
        log.info("  看板:    %d 个演示任务", sum(_board.stats()["by_status"].values()))
        log.info("  学生:    %d 个画像", len(_profiles))
        log.info("  定时:    %d 个任务 (dispatch=%s, cron=%s)",
                 len(_scheduler.get_jobs()),
                 not args.no_dispatch, not args.no_cron)
        log.info("=" * 56)
        yield
        # Shutdown
        _dispatcher.stop()
        _scheduler.stop()

    app.router.lifespan_context = lifespan

    import uvicorn
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
