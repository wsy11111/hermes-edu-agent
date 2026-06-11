"""
EduProfile Memory Provider — 六维学生画像记忆引擎
==================================================
基于 Hermes Agent MemoryProvider ABC 实现，
将六维学生画像系统接入 Hermes 的跨会话记忆机制。

对应原 edu-agent 模块:
  archive/profile/student.py → StudentProfile (六维画像 + EMA + 双源融合)
  archive/profile/store.py    → ProfileStore (JSON 持久化)
  archive/agent/loop.py       → analyze_profile (LLM 画像分析)

Hermes 扩展点:
  MemoryProvider.prefetch()         → 学生画像注入 system prompt
  MemoryProvider.sync_turn()        → 对话驱动的双源融合更新
  MemoryProvider.get_tool_schemas() → student_profile_view / update 工具
  MemoryProvider.handle_tool_call() → 工具派发

维度:
  1. learning_style   — 学习风格 (visual/auditory/kinesthetic/reading)
  2. knowledge_mastery — 知识点掌握度 (0.0-1.0)
  3. interest          — 兴趣偏好 (game/animation/story/tool/math/art/music)
  4. emotional_state   — 情感状态 (positive/neutral/frustrated/disengaged)
  5. interaction       — 互动模式 (active/passive/curious/avoidant)
  6. progress_speed    — 进步速度 (fast/normal/slow/stuck)
"""

import json
import logging
from typing import Any, Dict, List, Optional

from agent.memory_provider import MemoryProvider

from .student import (
    StudentProfile, TAG_DEFINITIONS,
    STYLE_STRATEGIES, EMOTION_STRATEGIES, EMA_ALPHA,
)
from .store import ProfileStore

log = logging.getLogger(__name__)

# 演示学生数据
_DEMO_STUDENTS = {
    "张三": {
        "learning_style": ("visual", 0.85),
        "emotional_state": ("positive", 0.7),
        "interaction": ("active", 0.6),
        "interest": ("game", 0.8),
        "knowledge": {"循环": 0.65, "变量": 0.8, "条件": 0.45, "列表": 0.3},
    },
    "李四": {
        "learning_style": ("kinesthetic", 0.8),
        "emotional_state": ("frustrated", 0.55),
        "interaction": ("curious", 0.7),
        "interest": ("animation", 0.75),
        "knowledge": {"循环": 0.4, "变量": 0.5, "条件": 0.7, "函数": 0.2},
    },
    "王五": {
        "learning_style": ("reading", 0.75),
        "emotional_state": ("neutral", 0.6),
        "interaction": ("passive", 0.65),
        "interest": ("math", 0.7),
        "knowledge": {"循环": 0.85, "变量": 0.9, "条件": 0.8, "列表": 0.7, "函数": 0.6},
    },
}


class EduProfileProvider(MemoryProvider):
    """六维学生画像记忆引擎 — MemoryProvider 实现。

    职责:
      - 管理所有学生画像的生命周期
      - 每次对话前 prefetch() 注入当前学生画像
      - 每次对话后 sync_turn() 执行双源融合更新
      - 通过工具暴露画像查询/更新能力
    """

    def __init__(self, store_dir: str = None):
        super().__init__()
        self._store = ProfileStore(store_dir)
        self._profiles: Dict[str, StudentProfile] = {}
        self._active_student: Optional[str] = None
        self._session_id: str = ""
        # LLM 分析器（由 initialize 注入，通过 ctx.llm 调用）
        self._llm = None

    # ── Identity ──────────────────────────────────────────────────

    @property
    def name(self) -> str:
        return "edu-profile"

    @property
    def active_student(self) -> Optional[str]:
        return self._active_student

    @property
    def student_count(self) -> int:
        return len(self._profiles)

    # ── Core Lifecycle ────────────────────────────────────────────

    def is_available(self) -> bool:
        """JSON 存储，无需外部依赖，始终可用。"""
        return True

    def initialize(self, session_id: str, **kwargs) -> None:
        """会话启动 — 加载所有学生画像，创建演示数据。"""
        self._session_id = session_id
        hermes_home = kwargs.get("hermes_home", "")
        log.info("edu-profile: initializing session=%s hermes_home=%s",
                 session_id, hermes_home)

        # 加载已有学生
        existing = self._store.list_students()
        for sid in existing:
            self._profiles[sid] = StudentProfile(sid, store=self._store)

        # 创建演示学生（如果不存在）
        for name, data in _DEMO_STUDENTS.items():
            if name not in self._profiles:
                p = StudentProfile(name, store=self._store)
                style, style_conf = data.get("learning_style", ("visual", 0.5))
                emotion, emo_conf = data.get("emotional_state", ("neutral", 0.5))
                inter, inter_conf = data.get("interaction", ("active", 0.5))
                interest, interest_conf = data.get("interest", ("game", 0.5))
                p.update_tag("learning_style", style, style_conf)
                p.update_tag("emotional_state", emotion, emo_conf)
                p.update_tag("interaction", inter, inter_conf)
                p.update_tag("interest", interest, interest_conf)
                for topic, mastery in data.get("knowledge", {}).items():
                    p.update_knowledge(topic, mastery)
                p.save()
                self._profiles[name] = p

        log.info("edu-profile: loaded %d student profiles (%d existing, %d demo)",
                 len(self._profiles), len(existing),
                 len(self._profiles) - len(existing))

    def shutdown(self) -> None:
        """保存所有画像并清理。"""
        for p in self._profiles.values():
            p.save()
        log.info("edu-profile: shutdown — %d profiles saved", len(self._profiles))

    # ── Turn Lifecycle ────────────────────────────────────────────

    def prefetch(self, query: str, *, session_id: str = "") -> str:
        """每轮对话前 — 检测查询中的学生名，注入画像到上下文。

        返回格式化的 Markdown 画像块，由 Hermes 框架注入到
        用户消息中（不修改 system prompt，保持 prompt cache 有效）。
        """
        student_name = self._detect_student(query)

        if student_name and student_name in self._profiles:
            self._active_student = student_name
            block = self._profiles[student_name].prefetch()
            log.debug("edu-profile: prefetch for '%s' (%d chars)",
                      student_name, len(block))
            return block

        self._active_student = None
        return ""
        return ""

    def sync_turn(
        self,
        user_content: str,
        assistant_content: str,
        *,
        session_id: str = "",
        messages: Optional[List[Dict[str, Any]]] = None,
    ) -> None:
        """每轮对话后 — 委托给 StudentProfile 执行双源融合更新。"""
        if not self._active_student or self._active_student not in self._profiles:
            return
        profile = self._profiles[self._active_student]
        profile.sync_turn(user_content, assistant_content, llm_analysis=None)

    def system_prompt_block(self) -> str:
        """返回静态 system prompt 块。

        如果当前有活跃学生，将其画像注入 system prompt。
        """
        if self._active_student and self._active_student in self._profiles:
            return (
                "\n## 当前学生\n"
                f"你正在与 **{self._active_student}** 互动。\n"
                "请根据该学生的画像信息调整教学方式。\n"
                "使用 student_profile_view 工具可查看完整画像。"
            )
        return (
            "\n## 可用学生\n"
            f"当前系统中有以下学生的画像: {', '.join(sorted(self._profiles.keys())) or '(无)'}。\n"
            "使用 student_profile_view 工具查看学生画像。\n"
            "当用户提到学生姓名时，该学生的画像会自动注入上下文。"
        )

    # ── Tool Schemas ──────────────────────────────────────────────

    def get_tool_schemas(self) -> List[Dict[str, Any]]:
        """提供画像相关工具的 OpenAI function calling schema。"""
        return [
            {
                "type": "function",
                "function": {
                    "name": "student_profile_view",
                    "description": (
                        "查看指定学生的六维画像：学习风格、知识点掌握度、"
                        "兴趣偏好、情感状态、互动模式、进步速度。"
                        "附带教学策略建议和应对方案。"
                    ),
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "student_name": {
                                "type": "string",
                                "description": "学生姓名，如'张三'",
                            },
                        },
                        "required": ["student_name"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "student_profile_update",
                    "description": (
                        "根据教学观察更新学生画像标签。"
                        "教师或 AI Worker 使用此工具记录对学生的观察。"
                    ),
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "student_name": {
                                "type": "string",
                                "description": "学生姓名",
                            },
                            "dimension": {
                                "type": "string",
                                "enum": [
                                    "learning_style", "knowledge_mastery",
                                    "interest", "emotional_state",
                                    "interaction", "progress_speed",
                                ],
                                "description": "画像维度",
                            },
                            "tag_value": {
                                "type": "string",
                                "description": "标签值，如'visual', 'positive', 'game'",
                            },
                            "confidence": {
                                "type": "number",
                                "minimum": 0.0,
                                "maximum": 1.0,
                                "description": "置信度，默认0.6",
                            },
                        },
                        "required": ["student_name", "dimension", "tag_value"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "student_list",
                    "description": "列出系统中所有有画像的学生姓名",
                    "parameters": {"type": "object", "properties": {}},
                },
            },
        ]

    def handle_tool_call(self, tool_name: str, args: Dict[str, Any], **kwargs) -> str:
        """处理画像工具调用。"""
        if tool_name == "student_profile_view":
            return self._handle_view(args)
        elif tool_name == "student_profile_update":
            return self._handle_update(args)
        elif tool_name == "student_list":
            return self._handle_list()
        return json.dumps({"error": f"Unknown profile tool: {tool_name}"})

    # ── Tool Handlers ─────────────────────────────────────────────

    def _handle_view(self, args: Dict[str, Any]) -> str:
        """查看学生画像。"""
        name = str(args.get("student_name", "")).strip()
        if not name:
            return json.dumps({"error": "student_name is required"}, ensure_ascii=False)

        profile = self._profiles.get(name)
        if not profile:
            return json.dumps({
                "error": f"未找到学生「{name}」",
                "available_students": sorted(self._profiles.keys()),
            }, ensure_ascii=False)

        self._active_student = name

        # 构建结构化画像
        result = {
            "student_name": name,
            "profile": {},
            "weak_points": [],
            "teaching_strategies": [],
        }

        for dim in TAG_DEFINITIONS:
            if dim == "interest":
                interests = sorted(
                    [(k, round(v, 2)) for k, v in profile.tags.get(dim, {}).items() if v > 0.1],
                    key=lambda x: -x[1]
                )
                if interests:
                    result["profile"][dim] = interests
            else:
                top, conf = profile.get_top_tag(dim)
                if conf > 0.1:
                    result["profile"][dim] = {"tag": top, "confidence": round(conf, 2)}

        # 知识点掌握度
        if profile.knowledge:
            result["knowledge"] = {
                k: round(v, 2) for k, v in sorted(
                    profile.knowledge.items(), key=lambda x: -x[1]
                )
            }
            result["weak_points"] = [
                {"topic": k, "mastery": round(v, 2)}
                for k, v in sorted(profile.knowledge.items(), key=lambda x: x[1])
                if v < 0.4
            ]

        # 教学策略
        style_tag = result["profile"].get("learning_style", {}).get("tag", "")
        if style_tag and style_tag in STYLE_STRATEGIES:
            result["teaching_strategies"].append({
                "type": "学习风格适配",
                "advice": STYLE_STRATEGIES[style_tag],
            })
        emotion_tag = result["profile"].get("emotional_state", {}).get("tag", "")
        if emotion_tag and emotion_tag in EMOTION_STRATEGIES:
            result["teaching_strategies"].append({
                "type": "情感应对",
                "advice": EMOTION_STRATEGIES[emotion_tag],
            })

        return json.dumps(result, ensure_ascii=False, indent=2)

    def _handle_update(self, args: Dict[str, Any]) -> str:
        """更新学生画像标签。"""
        name = str(args.get("student_name", "")).strip()
        dim = str(args.get("dimension", "")).strip()
        tag = str(args.get("tag_value", "")).strip()
        confidence = float(args.get("confidence", 0.6))

        if not name or not dim or not tag:
            return json.dumps({"error": "student_name, dimension, tag_value are required"},
                              ensure_ascii=False)

        if name not in self._profiles:
            # 自动创建新学生
            self._profiles[name] = StudentProfile(name, store=self._store)

        profile = self._profiles[name]
        old_conf = profile.get_confidence(dim, tag)
        profile.update_tag(dim, tag, confidence)
        profile.save()

        new_conf = profile.get_confidence(dim, tag)
        return json.dumps({
            "ok": True,
            "student_name": name,
            "dimension": dim,
            "tag_value": tag,
            "confidence": round(new_conf, 3),
            "previous": round(old_conf, 3),
        }, ensure_ascii=False)

    def _handle_list(self) -> str:
        """列出所有学生。"""
        students = sorted(self._profiles.keys())
        return json.dumps({
            "students": students,
            "count": len(students),
        }, ensure_ascii=False)

    # ── Student Name Detection ────────────────────────────────────

    def _detect_student(self, text: str) -> Optional[str]:
        """从用户输入中检测学生姓名。

        遍历已知学生名，匹配用户消息中出现的姓名。
        """
        if not text:
            return None
        for name in sorted(self._profiles.keys(), key=len, reverse=True):
            if name in text:
                return name
        return None

    # ── Admin / Status ────────────────────────────────────────────

    def stats(self) -> dict:
        """返回画像引擎统计信息。"""
        profiles = {}
        for name, p in self._profiles.items():
            info = {}
            for dim in TAG_DEFINITIONS:
                top, conf = p.get_top_tag(dim)
                if conf > 0.1:
                    info[dim] = f"{top}({conf:.0%})"
            if p.knowledge:
                info["knowledge_count"] = len(p.knowledge)
            profiles[name] = info

        return {
            "engine": self.name,
            "total_students": len(self._profiles),
            "active_student": self._active_student,
            "store_dir": str(self._store.dir),
            "profiles": profiles,
        }
