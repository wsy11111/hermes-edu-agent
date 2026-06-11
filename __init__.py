"""
Hermes Edu Agent v2 — K12 编程教育 AI 智能体插件
==================================================
基于 Nous Research Hermes Agent v0.16 插件架构，
通过 ContextEngine + MemoryProvider + Skills 三大扩展点，
构建编程教育垂直域 Agent。

Phase 2: ContextEngine (edu-rag) — 三路检索 + 知识库 + edu_search 工具
Phase 3: ProfileManager (edu-profile) — 六维学生画像 + 双源融合 + 3工具
Phase 4: Kanban + Cron — 教学看板 + 5定时任务 + 4预警规则
"""

import json
import logging
import os
from pathlib import Path

log = logging.getLogger(__name__)

# ── 全局实例 ────────────────────────────────────────────────────

_rag_engine = None
_profile_mgr = None
_alert_engine = None


def _get_rag_engine():
    global _rag_engine
    if _rag_engine is None:
        from .edu_rag import EduRAGContextEngine
        _rag_engine = EduRAGContextEngine()
    return _rag_engine


def _get_profile_mgr():
    global _profile_mgr
    if _profile_mgr is None:
        from .edu_profile import EduProfileProvider
        _profile_mgr = EduProfileProvider()
    return _profile_mgr


def _get_alert_engine():
    global _alert_engine
    if _alert_engine is None:
        from .edu_cron.alerts import EduAlertEngine
        _alert_engine = EduAlertEngine(profile_mgr=_get_profile_mgr())
    return _alert_engine


# ── Shared helpers ────────────────────────────────────────────

def _get_last_user_message(messages):
    """Extract the last user message text from a messages list."""
    if not messages:
        return ""
    for m in reversed(messages):
        if isinstance(m, dict) and m.get("role") == "user":
            content = m.get("content", "")
            if isinstance(content, str):
                return content
            if isinstance(content, list):
                parts = [p.get("text", "") for p in content
                         if isinstance(p, dict) and p.get("type") == "text"]
                return " ".join(parts)
    return ""


def _unwrap_dict_args(args, kwargs, *names):
    """Normalize tool handler arguments.

    The tool registry may call handlers in two forms:
      1. handler(arg_dict, **{})         — single positional dict
      2. handler(*(), **{key: val, ...}) — keyword arguments

    Returns a tuple of values matching *names* order.
    """
    # Single positional dict form (use None sentinel for missing keys)
    if args and isinstance(args[0], dict) and not kwargs:
        d = args[0]
        return tuple(d.get(n) for n in names)
    # Keyword arguments form (use None sentinel for missing keys)
    return tuple(kwargs.get(n, args[i] if i < len(args) else None) for i, n in enumerate(names))


# ── Hook: pre_llm_call — RAG 上下文注入 ─────────────────────────

def _pre_llm_call_hook(messages=None, **kwargs):
    """pre_llm_call hook: 教育场景检测 + RAG 知识注入。"""
    user_msg = _get_last_user_message(messages)
    if not user_msg:
        return None

    injected_parts = []

    # 1. 学生画像注入
    try:
        mgr = _get_profile_mgr()
        profile_text = mgr.prefetch(user_msg)
        if profile_text:
            injected_parts.append(profile_text)
            log.debug("pre_llm_call: profile injected (%d chars)", len(profile_text))
    except Exception as e:
        log.debug("pre_llm_call: profile injection skipped: %s", e)

    # 2. RAG 知识注入
    try:
        engine = _get_rag_engine()
        rag_text = engine.inject_context(user_msg)
        if rag_text:
            injected_parts.append(rag_text)
            log.debug("pre_llm_call: RAG context injected (%d chars)", len(rag_text))
    except Exception as e:
        log.debug("pre_llm_call: RAG injection skipped: %s", e)

    if injected_parts:
        return "\n".join(injected_parts)
    return None


# ── Hook: on_session_start ───────────────────────────────────────

def _on_session_start_hook(session_id="", **kwargs):
    """会话启动 — 初始化 RAG 知识库索引 + 学生画像."""
    log.info("Hermes Edu session starting (session_id=%s)", session_id)
    try:
        engine = _get_rag_engine()
        engine.on_session_start(session_id, **kwargs)
    except Exception as e:
        log.warning("on_session_start: RAG init failed: %s", e)
    try:
        mgr = _get_profile_mgr()
        mgr.initialize(session_id, **kwargs)
    except Exception as e:
        log.warning("on_session_start: profile init failed: %s", e)


def _post_llm_call_hook(messages=None, response_text="", **kwargs):
    """post_llm_call hook: 对话驱动的双源融合画像更新。"""
    try:
        mgr = _get_profile_mgr()
        if mgr.active_student:
            user_msg = _get_last_user_message(messages)
            assistant_msg = response_text or ""
            if user_msg or assistant_msg:
                mgr.sync_turn(user_msg, assistant_msg)
                log.debug("post_llm_call: profile synced for '%s'", mgr.active_student)
    except Exception as e:
        log.debug("post_llm_call: profile sync skipped: %s", e)


# ── Tools: RAG ────────────────────────────────────────────────

def _tool_edu_search(query: str = "", topic: str = "", top_k: int = 3, **kwargs) -> str:
    query, topic = _unwrap_dict_args((query, topic, top_k), kwargs, "query", "topic")
    try:
        engine = _get_rag_engine()
        return engine.handle_tool_call("edu_search", {
            "query": str(query or ""), "topic": str(topic or ""),
            "top_k": min(int(top_k or 3), 10),
        })
    except Exception as e:
        log.exception("edu_search tool failed")
        return json.dumps({"error": f"知识库检索失败: {e}"}, ensure_ascii=False)


def _tool_edu_rag_stats(*args, **kwargs) -> str:
    try:
        engine = _get_rag_engine()
        return json.dumps(engine.stats(), ensure_ascii=False, indent=2)
    except Exception as e:
        return json.dumps({"error": str(e)}, ensure_ascii=False)


# ── Tools: Student Profile ────────────────────────────────────

def _tool_student_profile_view(student_name: str = "", **kwargs) -> str:
    student_name, = _unwrap_dict_args((student_name,), kwargs, "student_name")
    try:
        mgr = _get_profile_mgr()
        return mgr.handle_tool_call("student_profile_view",
                                     {"student_name": str(student_name or "")})
    except Exception as e:
        return json.dumps({"error": str(e)}, ensure_ascii=False)


def _tool_student_profile_update(student_name: str = "", dimension: str = "",
                                  tag_value: str = "", confidence: float = 0.6,
                                  **kwargs) -> str:
    student_name, dimension, tag_value, confidence = _unwrap_dict_args(
        (student_name, dimension, tag_value, confidence), kwargs,
        "student_name", "dimension", "tag_value", "confidence")
    try:
        mgr = _get_profile_mgr()
        return mgr.handle_tool_call("student_profile_update", {
            "student_name": str(student_name), "dimension": str(dimension),
            "tag_value": str(tag_value),
            "confidence": float(confidence if confidence is not None else 0.6),
        })
    except Exception as e:
        return json.dumps({"error": str(e)}, ensure_ascii=False)


def _tool_student_list(*args, **kwargs) -> str:
    try:
        mgr = _get_profile_mgr()
        return mgr.handle_tool_call("student_list", {})
    except Exception as e:
        return json.dumps({"error": str(e)}, ensure_ascii=False)


# ── Plugin Entry: register() ─────────────────────────────────────

def register(ctx):
    """Hermes Edu Agent 插件入口。

    Hermes Agent 框架在加载插件时自动调用此函数。
    """

    log.info("=" * 56)
    log.info("Hermes Edu Agent v2.0.0 插件加载中...")
    log.info("=" * 56)

    # ── 1. 注册 ContextEngine ────────────────────────────────────
    try:
        engine = _get_rag_engine()
        ctx.register_context_engine(engine)
        log.info("✓ ContextEngine: edu-rag (BM25+Dense+Keyword+Reranker)")
    except Exception as e:
        log.warning("✗ ContextEngine 注册失败: %s", e)

    # ── 2. 注册工具 ──────────────────────────────────────────────
    ctx.register_tool(
        name="edu_search",
        toolset="edu_rag",
        schema={
            "type": "function",
            "function": {
                "name": "edu_search",
                "description": (
                    "搜索编程教育知识库，获取知识点解释、课程内容和教学方法。"
                    "覆盖 Scratch (图形化编程)、Python (代码编程) 和 AI 通识。"
                    "当你需要解答学生关于编程概念、语法、项目设计的问题时使用此工具。"
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "query": {
                            "type": "string",
                            "description": "搜索关键词或学生的问题，支持中文和英文",
                        },
                        "topic": {
                            "type": "string",
                            "enum": ["scratch", "python", "ai", ""],
                            "description": "限定知识主题范围，留空则搜索全部",
                        },
                        "top_k": {
                            "type": "integer",
                            "minimum": 1,
                            "maximum": 10,
                            "description": "返回结果数量，默认3",
                        },
                    },
                    "required": ["query"],
                },
            },
        },
        handler=_tool_edu_search,
        description="搜索编程教育知识库 (Scratch/Python/AI通识)",
        emoji="",
    )
    log.info("✓ 已注册工具: edu_search")

    ctx.register_tool(
        name="edu_rag_stats",
        toolset="edu_rag",
        schema={
            "type": "function",
            "function": {
                "name": "edu_rag_stats",
                "description": "查看教育知识库的统计信息（文档数、索引状态等）",
                "parameters": {"type": "object", "properties": {}},
            },
        },
        handler=_tool_edu_rag_stats,
        description="查看教育知识库统计信息",
        emoji="",
    )
    log.info("✓ 已注册工具: edu_rag_stats")

    # ── 3. 注册画像工具 ────────────────────────────────────────
    ctx.register_tool(
        name="student_profile_view", toolset="edu_profile",
        schema={
            "type": "function",
            "function": {
                "name": "student_profile_view",
                "description": "查看指定学生的六维画像（学习风格/知识点掌握度/兴趣偏好/情感状态/互动模式/进步速度）及教学策略建议",
                "parameters": {
                    "type": "object",
                    "properties": {"student_name": {"type": "string", "description": "学生姓名"}},
                    "required": ["student_name"],
                },
            },
        },
        handler=_tool_student_profile_view,
        description="查看学生六维画像及教学建议",
        emoji="",
    )
    ctx.register_tool(
        name="student_profile_update", toolset="edu_profile",
        schema={
            "type": "function",
            "function": {
                "name": "student_profile_update",
                "description": "根据教学观察更新学生画像标签（学习风格/情感状态/兴趣等六维度）",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "student_name": {"type": "string", "description": "学生姓名"},
                        "dimension": {"type": "string", "enum": ["learning_style","knowledge_mastery","interest","emotional_state","interaction","progress_speed"]},
                        "tag_value": {"type": "string", "description": "标签值"},
                        "confidence": {"type": "number", "minimum": 0.0, "maximum": 1.0, "description": "置信度"},
                    },
                    "required": ["student_name", "dimension", "tag_value"],
                },
            },
        },
        handler=_tool_student_profile_update,
        description="更新学生画像标签",
        emoji="",
    )
    ctx.register_tool(
        name="student_list", toolset="edu_profile",
        schema={
            "type": "function",
            "function": {
                "name": "student_list",
                "description": "列出系统中所有有学生画像的学生姓名",
                "parameters": {"type": "object", "properties": {}},
            },
        },
        handler=_tool_student_list,
        description="列出所有学生",
        emoji="",
    )
    log.info("✓ 已注册工具: student_profile_view, student_profile_update, student_list")

    # ── 5. 注册生命周期 Hooks ──────────────────────────────────
    ctx.register_hook("pre_llm_call", _pre_llm_call_hook)
    ctx.register_hook("post_llm_call", _post_llm_call_hook)
    ctx.register_hook("on_session_start", _on_session_start_hook)
    log.info("✓ 已注册 3 个生命周期 hooks (pre_llm_call, post_llm_call, on_session_start)")

    # ── 6. 注册定时任务 ──────────────────────────────────────
    try:
        from .edu_cron import register_edu_cron_jobs
        registered = register_edu_cron_jobs(ctx)
        if registered:
            log.info("✓ 已注册 %d 个教学定时任务: %s", len(registered), ", ".join(registered))
        else:
            log.info("✓ 教学定时任务已存在或注册失败")
    except Exception as e:
        log.warning("✗ 定时任务注册失败: %s", e)

    # ── 7. 注册教学技能 ─────────────────────────────────────────
    skills_dir = _find_edu_skills_dir()
    if skills_dir and skills_dir.exists():
        registered = 0
        for skill_md in sorted(skills_dir.rglob("SKILL.md")):
            skill_name = skill_md.parent.name
            try:
                ctx.register_skill(skill_name, skill_md)
                registered += 1
            except (ValueError, FileNotFoundError) as e:
                log.warning("  跳过技能 %s: %s", skill_name, e)
        log.info("✓ 已注册 %d 个教学技能", registered)
    else:
        log.warning("✗ 未找到教学技能目录")

    # ── 5. 注册 Slash 命令 ──────────────────────────────────────
    ctx.register_command(
        "edu-status",
        _cmd_edu_status,
        description="查看教育插件状态：已加载技能、学生画像、知识库",
    )
    ctx.register_command(
        "edu-search",
        _cmd_edu_search,
        description="手动搜索编程教育知识库: /edu-search <关键词>",
        args_hint="<关键词>",
    )
    ctx.register_command(
        "edu-task",
        _cmd_edu_task,
        description="创建教学看板任务: /edu-task <模板> <学生名>",
        args_hint="<模板> <学生名>",
    )
    ctx.register_command(
        "edu-cron",
        _cmd_edu_cron,
        description="查看教学定时任务列表",
    )
    log.info("✓ 已注册 /edu-status, /edu-search, /edu-task, /edu-cron 命令")

    # 显示统计
    try:
        doc_count = _get_rag_engine().store.stats()["total_documents"]
    except Exception:
        doc_count = "?"
    try:
        student_count = _get_profile_mgr().student_count
    except Exception:
        student_count = "?"
    log.info("=" * 56)
    try:
        from .edu_cron import get_edu_cron_jobs
        cron_count = len(get_edu_cron_jobs())
    except Exception:
        cron_count = "?"
    try:
        from .edu_kanban import get_edu_templates
        tmpl_count = len(get_edu_templates())
    except Exception:
        tmpl_count = "?"
    log.info("Hermes Edu Agent v2.0.0 加载完成")
    log.info("  知识库: %s 条 (Scratch+Python+AI)", doc_count)
    log.info("  学生画像: %s 个 (六维画像 + EMA + 双源融合)", student_count)
    log.info("  定时任务: %s 个 (每日巡检/周报/月报/竞品/论文)", cron_count)
    log.info("  看板模板: %s 种 (学情分析/练习/周报/家长报告/预警)", tmpl_count)
    log.info("  工具: edu_search, student_* (共5个)")
    log.info("  技能: 5 个教学技能")
    log.info("  命令: /edu-status, /edu-search, /edu-task, /edu-cron")
    log.info("=" * 56)


# ── Helper ───────────────────────────────────────────────────────

def _find_edu_skills_dir() -> Path | None:
    """查找 edu 技能目录。"""
    env_path = os.getenv("HERMES_EDU_SKILLS")
    if env_path:
        p = Path(env_path)
        if p.exists():
            return p

    from hermes_constants import get_hermes_home
    home_skills = get_hermes_home() / "skills" / "edu"
    if home_skills.exists():
        return home_skills

    plugin_skills = Path(__file__).parent / "skills" / "edu"
    if plugin_skills.exists():
        return plugin_skills

    return None


# ── Slash Commands ───────────────────────────────────────────────

def _cmd_edu_status(raw_args: str) -> str:
    """查看教育插件状态。"""
    status = {
        "plugin": "hermes-edu v2.0.0",
        "phase": "Phase 4 — 完整 Edu Agent (RAG + Profile + Kanban + Cron)",
        "skills": [],
        "context_engine": "edu-rag (BM25+Dense+Keyword+Reranker)",
        "knowledge_base": {},
        "profile_manager": {},
        "kanban": {},
        "cron": {},
    }

    # 知识库统计
    try:
        engine = _get_rag_engine()
        status["knowledge_base"] = engine.stats()
    except Exception as e:
        log.debug("edu-status: kb stats failed: %s", e)

    # 画像统计
    try:
        mgr = _get_profile_mgr()
        status["profile_manager"] = mgr.stats()
    except Exception as e:
        log.debug("edu-status: profile stats failed: %s", e)

    # 看板模板
    try:
        from .edu_kanban import get_edu_templates
        status["kanban"] = {"templates": get_edu_templates()}
    except Exception as e:
        log.debug("edu-status: kanban templates failed: %s", e)

    # 定时任务
    try:
        from .edu_cron import get_edu_cron_jobs
        status["cron"] = {"jobs": get_edu_cron_jobs()}
    except Exception as e:
        log.debug("edu-status: cron jobs failed: %s", e)

    # 技能列表
    skills_dir = _find_edu_skills_dir()
    if skills_dir and skills_dir.exists():
        for skill_md in sorted(skills_dir.rglob("SKILL.md")):
            name = skill_md.parent.name
            try:
                content = skill_md.read_text(encoding="utf-8")[:1000]
                desc = ""
                in_frontmatter = False
                for line in content.split("\n"):
                    if line.strip() == "---":
                        if not in_frontmatter:
                            in_frontmatter = True
                            continue
                        break
                    if in_frontmatter and line.startswith("description:"):
                        desc = line.split(":", 1)[1].strip().strip('"')
                        break
                status["skills"].append({"name": name, "description": desc})
            except Exception:
                status["skills"].append({"name": name})

    return json.dumps(status, ensure_ascii=False, indent=2)


def _cmd_edu_search(raw_args: str) -> str:
    """手动搜索知识库。"""
    query = (raw_args or "").strip()
    if not query:
        return "用法: /edu-search <关键词>"

    try:
        engine = _get_rag_engine()
        return engine.handle_tool_call("edu_search", {"query": query, "top_k": 5})
    except Exception as e:
        return json.dumps({"error": str(e)}, ensure_ascii=False)


def _cmd_edu_task(raw_args: str) -> str:
    """创建教学看板任务。

    用法: /edu-task <模板> <学生名>
    模板: learning_analysis | exercise_generation | weekly_report | parent_report
    """
    from .edu_kanban import EDU_TASK_TEMPLATES, render_edu_task

    parts = (raw_args or "").strip().split(maxsplit=1)
    if not parts or not parts[0]:
        templates = ", ".join(EDU_TASK_TEMPLATES.keys())
        return f"用法: /edu-task <模板> <学生名>\n可用模板: {templates}"

    template = parts[0]
    student = parts[1] if len(parts) > 1 else ""

    if template not in EDU_TASK_TEMPLATES:
        return json.dumps({
            "error": f"未知模板: {template}",
            "available": list(EDU_TASK_TEMPLATES.keys()),
        }, ensure_ascii=False)

    params = render_edu_task(template, student_name=student, class_name="",
                             dimensions="",
                             knowledge_point="", difficulty="中等", count=5,
                             week_range="本周", month="本月",
                             alert_type="", alert_detail="", trigger_time="")
    return json.dumps({
        "template": template,
        "task_params": params,
        "hint": "使用 hermes kanban create 或在对话中让 Agent 使用 kanban_create 工具创建此任务",
    }, ensure_ascii=False, indent=2)


def _cmd_edu_cron(raw_args: str) -> str:
    """查看教学定时任务列表。"""
    from .edu_cron import get_edu_cron_jobs

    jobs = get_edu_cron_jobs()
    if not jobs:
        return "暂无教学定时任务。"

    result = {"cron_jobs": jobs, "count": len(jobs)}
    return json.dumps(result, ensure_ascii=False, indent=2)


# ── 模块导出 ─────────────────────────────────────────────────────

__all__ = ["register"]
