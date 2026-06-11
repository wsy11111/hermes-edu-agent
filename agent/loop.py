"""
Agent 工具调用循环 — 自然语言输入 → LLM + 工具调用 → 最终回复.

4层触发:
  L1: LLM 自主判断（system prompt 含全部技能列表）
  L2: 关键词检测（RAG 38个触发词）
  L3: 斜杠命令（/skill-name）
  L4: 编排触发（Kanban + Cron）
"""

import json
import logging
import os
import time
from datetime import datetime

from .tools import TOOL_DEFINITIONS, ToolHandler
from .skills import SKILLS, detect_skill, get_skill_prompt, get_skill_for_role

log = logging.getLogger(__name__)

# 角色基础 system prompt（不含技能和画像）
BASE_SYSTEM_PROMPTS = {
    "student": """你是编程猫(CodeMao)的K12编程教育AI助手。

你的核心职责:
- 教学生 Scratch (图形化编程) 和 Python (代码编程)
- 解答编程问题，从简单到复杂逐步引导
- 用学生能理解的语言，小学生用比喻/故事，初中生用逻辑/对比
- 遵循脚手架式教学法: 先演示 → 共同做 → 独立做
- 永远鼓励学生的努力和创意，建立编程自信心""",

    "teacher": """你是编程猫(CodeMao)的教师管理助手。

你的核心职责:
- 学情分析: 分析学生知识点掌握情况，识别薄弱点
- 练习生成: 出题、出卷、分层练习
- 教学周报: 汇总教学数据，输出结构化报告
- 看板管理: 创建和追踪教学任务（学情分析/练习生成/周报/家长报告/学生预警）
- 预警解读: 将系统预警转化为可操作的干预建议
- 输出要求: 结构化（含表格）、可操作、有优先级排序""",

    "parent": """你是编程猫(CodeMao)的家长沟通顾问。

你的核心职责:
- 用家长能懂的语言解释孩子的编程学习情况（绝对不使用编程术语，必须用时用生活比喻）
- 生成月度学习报告（300字内）
- 提供不需要编程知识的亲子互动建议
- 强调成长和兴趣，不谈分数和排名
- 信息边界: 只谈该学生的信息，绝不透露其他学生""",
}


class EduAgent:
    """OpenAI 驱动的教学 Agent — 工具调用循环."""

    def __init__(self, config: dict = None):
        cfg = config or {}
        agent_cfg = cfg.get("agent", {})
        self.model = agent_cfg.get("model", "gpt-4o")
        self.max_iter = agent_cfg.get("max_iterations", 30)
        self.temperature = agent_cfg.get("temperature", 0.7)
        # API 配置优先从 config → 环境变量
        self.api_key = agent_cfg.get("api_key") or os.environ.get("OPENAI_API_KEY")
        self.base_url = agent_cfg.get("base_url") or os.environ.get("OPENAI_BASE_URL") or None
        self._client = None

        # 依赖注入
        self.board = None
        self.rag = None
        self.profiles: dict = {}  # student_id → StudentProfile
        self._tool_handler: ToolHandler | None = None
        self._activity_at = time.time()

    @property
    def client(self):
        if self._client is None:
            from openai import OpenAI
            self._client = OpenAI(
                api_key=self.api_key,
                base_url=self.base_url,
                timeout=60,
            )
        return self._client

    @property
    def tool_handler(self):
        if self._tool_handler is None:
            self._tool_handler = ToolHandler(
                board=self.board, rag=self.rag, profiles=self.profiles)
        return self._tool_handler

    def _touch_activity(self):
        self._activity_at = time.time()

    def get_activity_summary(self) -> dict:
        return {
            "seconds_since_activity": time.time() - self._activity_at,
            "max_iterations": self.max_iter,
        }

    # ── System Prompt 构建 (多层叠加) ──

    def build_system_prompt(self, role: str = "student",
                            student_name: str = "",
                            forced_skill: str = "") -> str:
        """
        构建多层 system prompt:
          基础角色 prompt + 技能 prompt + RAG 提示 + 画像摘要
        """
        parts = [BASE_SYSTEM_PROMPTS.get(role, BASE_SYSTEM_PROMPTS["student"])]

        # 技能层 — 根据角色或强制指定
        skill_name = forced_skill or get_skill_for_role(role)
        if skill_name:
            skill_prompt = get_skill_prompt(skill_name)
            if skill_prompt:
                parts.append(f"\n## 当前激活技能: {SKILLS[skill_name]['name']}")
                parts.append(skill_prompt)

        # RAG 提示
        if self.rag:
            parts.append("\n" + self.rag.system_prompt_enhancement())

        # 可用工具
        parts.append(f"\n你可以使用以下工具来完成任务: "
                     f"search_knowledge, create_board_task, query_board, "
                     f"view_student_profile, update_student_profile, run_python")

        # 学生画像
        if student_name and student_name in self.profiles:
            profile_block = self.profiles[student_name].system_prompt_block()
            parts.append("\n" + profile_block)

        return "\n\n".join(parts)

    # ── Agent 循环 ──

    def _dispatch_tools(self, msg, messages: list):
        """执行工具调用并将结果追加到 messages (从 chat 循环中提取)."""
        messages.append({
            "role": "assistant",
            "content": msg.content,
            "tool_calls": [
                {"id": tc.id, "type": "function",
                 "function": {"name": tc.function.name, "arguments": tc.function.arguments}}
                for tc in msg.tool_calls
            ],
        })
        for tc in msg.tool_calls:
            fn_name = tc.function.name
            fn_args = json.loads(tc.function.arguments)
            log.info("  Tool: %s(%s)", fn_name, json.dumps(fn_args, ensure_ascii=False)[:100])
            result = self.tool_handler.handle(fn_name, fn_args)
            messages.append({"role": "tool", "tool_call_id": tc.id, "content": result})

    def chat(self, prompt: str, role: str = "student",
             student_name: str = "", history: list = None,
             forced_skill: str = "") -> str:
        """
        主入口: 自然语言触发 Agent 工具调用循环.

        Args:
            prompt: 用户输入
            role: student / teacher / parent
            student_name: 当前学生名（用于加载画像）
            history: 可选的历史消息列表
            forced_skill: 强制指定技能名（斜杠命令触发）
        """
        self._touch_activity()

        # L2: 关键词技能检测
        if not forced_skill:
            detected = detect_skill(prompt)
            if detected:
                forced_skill = detected
                log.info("Skill auto-detected: %s", detected)

        # L3: 斜杠命令解析
        if prompt.startswith("/"):
            cmd = prompt[1:].split()[0]
            if cmd in SKILLS:
                forced_skill = cmd
                prompt = prompt[len(cmd) + 2:].strip() or prompt
                log.info("Slash command: /%s", cmd)

        # System prompt
        system_content = self.build_system_prompt(
            role=role, student_name=student_name, forced_skill=forced_skill)

        # RAG 上下文注入
        if self.rag:
            rag_context = self.rag.inject_context(prompt)
            if rag_context:
                prompt = rag_context + "\n\n---\n用户问题:\n" + prompt

        # 消息构建
        messages = [{"role": "system", "content": system_content}]
        if history:
            messages.extend(history)
        messages.append({"role": "user", "content": prompt})

        # 工具调用循环
        for i in range(self.max_iter):
            self._touch_activity()
            log.info("Agent iter %d/%d (role=%s, skill=%s)",
                     i + 1, self.max_iter, role, forced_skill or "auto")

            try:
                resp = self.client.chat.completions.create(
                    model=self.model,
                    messages=messages,
                    tools=TOOL_DEFINITIONS,
                    temperature=self.temperature,
                )
            except Exception as e:
                log.error("API call failed: %s", e)
                return f"抱歉，AI 服务暂时不可用: {e}"

            choice = resp.choices[0]
            msg = choice.message

            # 工具调用
            if msg.tool_calls:
                self._dispatch_tools(msg, messages)
                continue

            # 最终回复
            if msg.content:
                return msg.content
            return "(Agent 完成，无输出)"

        return f"已达到最大迭代次数 ({self.max_iter})，Agent 停止。"

    # ── 便捷方法 ──

    def chat_as_student(self, prompt: str, student_name: str = "",
                        history: list = None) -> str:
        """学生视角对话."""
        return self.chat(prompt, role="student", student_name=student_name,
                         history=history)

    def chat_as_teacher(self, prompt: str, history: list = None) -> str:
        """教师视角对话."""
        return self.chat(prompt, role="teacher", history=history)

    def chat_as_parent(self, prompt: str, student_name: str = "",
                       history: list = None) -> str:
        """家长视角对话."""
        return self.chat(prompt, role="parent", student_name=student_name,
                         history=history)

    # ── LLM 画像分析 ──

    def analyze_profile(self, user_message: str, assistant_response: str,
                        student_name: str = "") -> dict | None:
        """
        轻量 LLM 调用 — 分析对话中透露的学生特征，返回 {维度: {标签: 置信度}}.

        仅从 LLM 视角做语义理解，忽略关键词重叠。
        """
        if not user_message or not assistant_response:
            return None

        prompt = f"""分析以下师生对话，识别学生的六维画像特征。只输出JSON。

学生消息: {user_message[:500]}
AI回复: {assistant_response[:500]}

六维度定义:
- learning_style: visual/auditory/kinesthetic/reading (视觉/听觉/动手/阅读型)
- emotional_state: positive/neutral/frustrated/disengaged (积极/中性/挫败/走神)
- interaction: active/passive/curious/avoidant (主动/被动/好奇/回避)
- progress_speed: fast/normal/slow/stuck (快/正常/慢/卡住)
- interest: game/animation/story/tool/math/art/music
- knowledge_mastery: {{"循环": 0.8, "变量": 0.5}} — 知识点→掌握度[0-1]

规则:
- 仅当你从对话中能明确推断时才输出该标签
- 置信度范围 0.3-0.9，不要过于肯定
- 不确定的维度不要输出

严格输出JSON (不要markdown代码块):"""

        try:
            resp = self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": "你是一个学生画像分析专家。只输出JSON，不输出其他内容。"},
                    {"role": "user", "content": prompt},
                ],
                temperature=0.1,  # 低温度保证稳定性
                max_tokens=500,
            )
            raw = resp.choices[0].message.content.strip()
            # 清理可能的 markdown 代码块
            if raw.startswith("```"):
                raw = raw.split("```")[1]
                if raw.startswith("json"):
                    raw = raw[4:]
            result = json.loads(raw)
            log.info("LLM profile analysis for %s: %s", student_name or "unknown",
                     {d: list(t.keys()) for d, t in result.items() if isinstance(t, dict)})
            return result
        except json.JSONDecodeError:
            log.warning("LLM profile analysis returned invalid JSON: %s", raw[:200] if 'raw' in dir() else 'N/A')
            return None
        except Exception as e:
            log.warning("LLM profile analysis failed: %s", e)
            return None
