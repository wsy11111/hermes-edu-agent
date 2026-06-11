"""
Agent 内置工具 — 6 个工具的定义 + 执行处理.
"""

import json
import logging
import sys
import io

log = logging.getLogger(__name__)

# ── OpenAI Tool Definitions ──

TOOL_DEFINITIONS = [
    {
        "type": "function",
        "function": {
            "name": "search_knowledge",
            "description": "搜索编程教学知识库，获取知识点解释、例题和教学方法（覆盖Scratch/Python/编码/AI通识）",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "搜索关键词或问题"},
                    "topic": {"type": "string", "enum": ["scratch", "python", "ai", ""], "description": "知识点分类"},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "create_board_task",
            "description": "在教学看板上创建新的教学任务（学情分析/练习生成/周报/家长报告/学生预警）",
            "parameters": {
                "type": "object",
                "properties": {
                    "title": {"type": "string", "description": "任务标题"},
                    "description": {"type": "string", "description": "任务详细描述，包含执行指令"},
                    "template": {"type": "string", "enum": ["learning_analysis", "exercise_generation", "weekly_report", "parent_report", "student_alert", ""], "description": "任务模板类型"},
                    "assignee": {"type": "string", "enum": ["ai-worker", "teacher"], "description": "执行者"},
                    "priority": {"type": "integer", "minimum": 0, "maximum": 10, "description": "优先级, 10=最高"},
                },
                "required": ["title"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "query_board",
            "description": "查询教学看板任务列表、统计和状态分布",
            "parameters": {
                "type": "object",
                "properties": {
                    "status": {"type": "string", "enum": ["backlog", "in_progress", "review", "done", ""], "description": "按状态过滤"},
                    "assignee": {"type": "string", "description": "按执行者过滤"},
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "view_student_profile",
            "description": "查看指定学生的六维画像（学习风格/知识掌握/兴趣偏好/情感状态/互动模式/进步速度）",
            "parameters": {
                "type": "object",
                "properties": {
                    "student_name": {"type": "string", "description": "学生姓名或ID"},
                },
                "required": ["student_name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "run_python",
            "description": "执行Python代码示例并返回输出，用于教学演示和代码验证",
            "parameters": {
                "type": "object",
                "properties": {
                    "code": {"type": "string", "description": "要执行的Python代码"},
                },
                "required": ["code"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "update_student_profile",
            "description": "根据教学反馈更新学生画像标签（供教师或AI Worker使用）",
            "parameters": {
                "type": "object",
                "properties": {
                    "student_name": {"type": "string", "description": "学生姓名或ID"},
                    "dimension": {"type": "string", "enum": ["learning_style", "knowledge_mastery", "interest", "emotional_state", "interaction", "progress_speed"], "description": "画像维度"},
                    "tag_value": {"type": "string", "description": "标签值"},
                    "confidence": {"type": "number", "minimum": 0.0, "maximum": 1.0, "description": "置信度"},
                },
                "required": ["student_name", "dimension", "tag_value"],
            },
        },
    },
]


# ── Tool Handler ──

class ToolHandler:
    """工具执行路由 — 连接 Agent 工具调用到底层模块."""

    def __init__(self, board=None, rag=None, profiles=None):
        self.board = board
        self.rag = rag
        self.profiles = profiles or {}  # student_id → StudentProfile

    def handle(self, name: str, args: dict) -> str:
        fn = getattr(self, f"_tool_{name}", None)
        if fn is None:
            return f"未知工具: {name}"
        try:
            return fn(**args)
        except Exception as e:
            log.exception("Tool %s failed: %s", name, e)
            return f"工具执行失败 [{name}]: {e}"

    def _tool_search_knowledge(self, query: str, topic: str = "") -> str:
        if self.rag:
            results = self.rag.search(query, topic=topic or "", top_k=3)
            if not results:
                return f"知识库中未找到「{query}」的精确匹配。建议尝试 for循环、变量、列表(python) 或 循环、克隆(scratch)。"
            lines = [f"## 知识库检索: {query}"]
            for i, r in enumerate(results, 1):
                lines.append(f"\n[{i}] **{r['concept']}** ({r['topic']}, 难度 {'★'*r['difficulty']})")
                lines.append(r["content"])
            return "\n".join(lines)
        return "知识库未初始化"

    def _tool_create_board_task(self, title: str, description: str = "",
                                template: str = "", assignee: str = "ai-worker",
                                priority: int = 5) -> str:
        if not self.board:
            return json.dumps({"ok": False, "msg": "看板未初始化"})
        tid = self.board.create(
            title=title, description=description, template=template or "generic",
            assignee=assignee, priority=priority)
        return json.dumps({"ok": True, "task_id": tid, "msg": f"看板任务已创建: {tid}"}, ensure_ascii=False)

    def _tool_query_board(self, status: str = "", assignee: str = "") -> str:
        if not self.board:
            return json.dumps({"ok": False, "msg": "看板未初始化"})
        tasks = self.board.list_tasks(status=status or None, assignee=assignee or None)
        stats = self.board.stats()
        return json.dumps({"stats": stats, "tasks": tasks}, ensure_ascii=False, indent=2)

    def _tool_view_student_profile(self, student_name: str) -> str:
        profile = self.profiles.get(student_name)
        if not profile:
            return f"未找到学生「{student_name}」的画像。可用的学生: {list(self.profiles.keys()) or '(空)'}"
        return profile.prefetch()

    def _tool_update_student_profile(self, student_name: str, dimension: str,
                                     tag_value: str, confidence: float = 0.6) -> str:
        profile = self.profiles.get(student_name)
        if not profile:
            return f"未找到学生「{student_name}」"
        profile.update_tag(dimension, tag_value, confidence)
        profile.save()
        return f"已更新 {student_name} 的 {dimension} → {tag_value} (置信度: {confidence:.0%})"

    def _tool_run_python(self, code: str) -> str:
        buf = io.StringIO()
        # 安全沙箱: 移除 os/subprocess/system 等危险模块
        safe_builtins = {
            "print": print, "len": len, "range": range, "int": int,
            "float": float, "str": str, "list": list, "dict": dict,
            "tuple": tuple, "set": set, "bool": bool, "type": type,
            "enumerate": enumerate, "zip": zip, "map": map, "filter": filter,
            "sorted": sorted, "reversed": reversed, "min": min, "max": max,
            "sum": sum, "abs": abs, "round": round, "input": input,
            "True": True, "False": False, "None": None,
            "Exception": Exception, "ValueError": ValueError,
            "TypeError": TypeError, "KeyError": KeyError,
        }
        old_stdout = sys.stdout
        sys.stdout = buf
        try:
            exec(code, {"__builtins__": safe_builtins})
        except Exception as e:
            return f"代码执行错误: {type(e).__name__}: {e}"
        finally:
            sys.stdout = old_stdout
        return buf.getvalue() or "(无输出)"
