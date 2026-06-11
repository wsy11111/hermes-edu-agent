"""
FastAPI 路由 — B端看板 / 定时任务 / Agent 对话 / 学生画像.
"""

import logging
from typing import Optional

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel

log = logging.getLogger(__name__)

# ── Pydantic Models ──


class TaskCreate(BaseModel):
    title: str
    description: str = ""
    template: str = ""
    assignee: str = "ai-worker"  # 所有任务默认由 AI 执行
    priority: int = 5


class TaskComplete(BaseModel):
    result: str = ""
    feedback: str = ""


class TaskReject(BaseModel):
    feedback: str = ""


class ChatRequest(BaseModel):
    prompt: str
    role: str = "student"
    student_name: str = ""
    history: list = []


class ProfileUpdate(BaseModel):
    student_name: str
    dimension: str
    tag_value: str
    confidence: float = 0.6


def create_app(board=None, agent=None, scheduler=None,
               profiles: dict = None,
               kanban_html: str = "") -> FastAPI:
    """构建 FastAPI 应用，注入所有依赖."""

    app = FastAPI(title="Hermes Edu Agent", version="2.0.0",
                  docs_url=None, redoc_url=None)
    app.add_middleware(CORSMiddleware, allow_origins=["*"],
                       allow_methods=["*"], allow_headers=["*"])

    _profiles = profiles or {}

    # ── 看板 API ──

    @app.get("/api/board/tasks")
    async def board_list(status: str = None, assignee: str = None):
        if not board:
            raise HTTPException(500, "Board not initialized")
        tasks = board.list_tasks(status=status, assignee=assignee)
        stats = board.stats()
        blocked = board.get_blocked_tasks()
        return {"tasks": tasks, "stats": stats, "blocked": blocked}

    @app.post("/api/board/tasks")
    async def board_create(body: TaskCreate):
        if not board:
            raise HTTPException(500, "Board not initialized")
        tid = board.create(
            title=body.title, description=body.description,
            template=body.template, assignee=body.assignee,
            priority=body.priority)
        return {"task_id": tid, "status": "created"}

    @app.post("/api/board/tasks/{task_id}/claim")
    async def board_claim(task_id: str):
        if not board or not board.claim(task_id):
            raise HTTPException(400, "Task not available")
        return {"status": "claimed"}

    @app.post("/api/board/tasks/{task_id}/complete")
    async def board_complete(task_id: str, body: TaskComplete):
        if not board or not board.complete(task_id, body.result, body.feedback):
            raise HTTPException(400, "Task not in progress")
        return {"status": "completed", "moved_to": "review"}

    @app.post("/api/board/tasks/{task_id}/approve")
    async def board_approve(task_id: str):
        if not board or not board.approve(task_id):
            raise HTTPException(400, "Task not in review")
        return {"status": "approved", "moved_to": "done"}

    @app.post("/api/board/tasks/{task_id}/reject")
    async def board_reject(task_id: str, body: TaskReject):
        if not board or not board.reject(task_id, body.feedback):
            raise HTTPException(400, "Task not in review")
        return {"status": "rejected", "moved_to": "backlog"}

    # ── 定时任务 API ──

    @app.get("/api/cron/jobs")
    async def cron_list():
        if not scheduler:
            return {"jobs": []}
        return {"jobs": scheduler.get_jobs()}

    @app.post("/api/cron/trigger/{job_id}")
    async def cron_trigger(job_id: str):
        if not scheduler or not scheduler.trigger(job_id):
            raise HTTPException(404, f"Job not found: {job_id}")
        return {"status": "triggered"}

    # ── Agent API ──

    @app.post("/api/agent/chat")
    async def agent_chat(body: ChatRequest):
        if not agent:
            raise HTTPException(500, "Agent not initialized")
        result = agent.chat(
            prompt=body.prompt, role=body.role,
            student_name=body.student_name,
            history=body.history)
        # 对话结束后双源融合更新画像
        if body.student_name and body.student_name in _profiles:
            try:
                # LLM 语义分析
                llm_analysis = agent.analyze_profile(
                    user_message=body.prompt,
                    assistant_response=result,
                    student_name=body.student_name)
                # 双源融合
                _profiles[body.student_name].sync_turn(
                    user_message=body.prompt,
                    assistant_response=result,
                    llm_analysis=llm_analysis)
            except Exception as e:
                log.warning("Profile sync failed: %s", e)
        return {"response": result, "role": body.role}

    # ── 学生画像 API ──

    @app.get("/api/profile/{student_name}")
    async def profile_view(student_name: str):
        profile = _profiles.get(student_name)
        if not profile:
            raise HTTPException(404, f"Student not found: {student_name}")
        return {
            "student_name": student_name,
            "tags": {dim: dict(sorted(tags.items(), key=lambda x: -x[1]))
                     for dim, tags in profile.tags.items()},
            "knowledge": dict(sorted(profile.knowledge.items(),
                                     key=lambda x: -x[1])[:20]),
            "history_count": len(profile.history),
        }

    @app.get("/api/profiles")
    async def profile_list():
        return {"students": list(_profiles.keys())}

    @app.post("/api/profile/update")
    async def profile_update(body: ProfileUpdate):
        profile = _profiles.get(body.student_name)
        if not profile:
            raise HTTPException(404, f"Student not found: {body.student_name}")
        profile.update_tag(body.dimension, body.tag_value, body.confidence)
        profile.save()
        return {"status": "updated"}

    # ── 系统 API ──

    @app.get("/api/health")
    async def health():
        return {
            "status": "ok",
            "board": board is not None,
            "agent": agent is not None,
            "scheduler": scheduler is not None,
            "students": len(_profiles),
        }

    # ── 前端 ──

    @app.get("/", response_class=HTMLResponse)
    async def index():
        return kanban_html

    return app
