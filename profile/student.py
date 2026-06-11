"""
六维学生画像系统 — EMA 置信度 + 标签引擎 + 策略推荐.

维度:
  1. learning_style   — 学习风格 (visual/auditory/kinesthetic/reading)
  2. knowledge_mastery — 知识点掌握度 (按知识点名: 0.0-1.0)
  3. interest          — 兴趣偏好 (game/animation/story/tool/math)
  4. emotional_state   — 情感状态 (positive/neutral/frustrated/disengaged)
  5. interaction       — 互动模式 (active/passive/curious/avoidant)
  6. progress_speed    — 进步速度 (fast/normal/slow/stuck)
"""

import logging
from datetime import datetime, timedelta

log = logging.getLogger(__name__)

# 标签定义: 维度 → 可选值列表
TAG_DEFINITIONS = {
    "learning_style": ["visual", "auditory", "kinesthetic", "reading"],
    "emotional_state": ["positive", "neutral", "frustrated", "disengaged"],
    "interaction": ["active", "passive", "curious", "avoidant"],
    "progress_speed": ["fast", "normal", "slow", "stuck"],
    "interest": ["game", "animation", "story", "tool", "math", "art", "music"],
}

# 教学策略映射
STYLE_STRATEGIES = {
    "visual": "多用图形化描述和流程图，用颜色标注重点",
    "auditory": "多用口语化解释和比喻，建议朗读代码逻辑",
    "kinesthetic": "引导先动手试，再总结规律，多用互动练习",
    "reading": "提供文字版步骤和文档链接，鼓励先阅读再操作",
}

EMOTION_STRATEGIES = {
    "positive": "保持鼓励节奏，适当增加挑战",
    "neutral": "用有趣的问题激发好奇心",
    "frustrated": "降低难度，先给一个简单成功体验，再逐步提升",
    "disengaged": "切换到学生感兴趣的主题，重新建立连接",
}

# EMA 衰减因子 (值越大，新证据权重越高)
EMA_ALPHA = 0.3


class StudentProfile:
    """单个学生的六维画像."""

    def __init__(self, student_id: str, store=None):
        self.student_id = student_id
        self._store = store  # ProfileStore 实例
        self.tags: dict[str, dict] = {}  # 维度 → {tag_value: confidence}
        self.history: list = []  # 对话历史摘要
        self.knowledge: dict[str, float] = {}  # 知识点 → 掌握度
        self._meta: dict = {}
        self._dirty = False
        self._load()

    def _load(self):
        if self._store:
            data = self._store.load(self.student_id)
            self.tags = data.get("tags", {})
            self.history = data.get("history", [])
            self.knowledge = data.get("knowledge", {})
            self._meta = data.get("meta", {})
            # 兼容旧格式
            if not self.tags:
                for dim in TAG_DEFINITIONS:
                    self.tags[dim] = {}

    def save(self):
        if self._store:
            self._store.save(self.student_id, {
                "student_id": self.student_id,
                "tags": self.tags,
                "history": self.history[-50:],  # 只保留最近 50 条
                "knowledge": self.knowledge,
                "meta": self._meta,
            })
            self._dirty = False

    # ── 标签操作 ──

    def get_confidence(self, dimension: str, value: str) -> float:
        """获取某维度某标签的置信度 [0, 1]."""
        return self.tags.get(dimension, {}).get(value, 0.0)

    def get_top_tag(self, dimension: str) -> tuple[str, float]:
        """获取某维度置信度最高的标签."""
        dim_tags = self.tags.get(dimension, {})
        if not dim_tags:
            return ("unknown", 0.0)
        top = max(dim_tags.items(), key=lambda x: x[1])
        return top

    def update_tag(self, dimension: str, value: str, evidence_strength: float = 1.0):
        """更新标签置信度（指数移动平均 EMA）.

        Args:
            dimension: 维度名
            value: 标签值
            evidence_strength: 证据强度 [0, 1]，1.0 = 强证据
        """
        if dimension not in self.tags:
            self.tags[dimension] = {}

        old = self.tags[dimension].get(value, 0.0)
        # EMA: new = old * (1 - alpha*strength) + alpha*strength
        alpha = EMA_ALPHA * evidence_strength
        new_conf = old * (1 - alpha) + alpha

        self.tags[dimension][value] = min(1.0, new_conf)

        # 衰减同维度其他标签
        total = sum(self.tags[dimension].values())
        if total > 1.0:
            for k in self.tags[dimension]:
                if k != value:
                    self.tags[dimension][k] *= 0.95

        self._dirty = True
        log.debug("[Profile:%s] %s.%s: %.2f → %.2f",
                  self.student_id, dimension, value, old, new_conf)

    def update_knowledge(self, topic: str, mastery: float):
        """更新知识点掌握度."""
        old = self.knowledge.get(topic, 0.0)
        self.knowledge[topic] = old * (1 - EMA_ALPHA) + mastery * EMA_ALPHA
        self._dirty = True

    # ── 画像摘要（注入 system prompt） ──

    def prefetch(self) -> str:
        """返回画像摘要 — 注入到 system prompt."""
        parts = [f"## 学生画像: {self.student_id}"]

        # 学习风格
        style, style_conf = self.get_top_tag("learning_style")
        if style_conf > 0.3:
            parts.append(f"- 学习风格: {style} (置信度 {style_conf:.0%})")
            strategy = STYLE_STRATEGIES.get(style, "")
            if strategy:
                parts.append(f"  教学策略: {strategy}")

        # 情感状态
        emotion, emo_conf = self.get_top_tag("emotional_state")
        if emo_conf > 0.3:
            parts.append(f"- 当前状态: {emotion} (置信度 {emo_conf:.0%})")
            strategy = EMOTION_STRATEGIES.get(emotion, "")
            if strategy:
                parts.append(f"  应对策略: {strategy}")

        # 兴趣
        interests = sorted(
            [(k, v) for k, v in self.tags.get("interest", {}).items() if v > 0.3],
            key=lambda x: -x[1]
        )[:3]
        if interests:
            parts.append(f"- 兴趣偏好: {', '.join(f'{k}({v:.0%})' for k, v in interests)}")

        # 薄弱知识点
        weak_points = sorted(
            [(k, v) for k, v in self.knowledge.items() if v < 0.4],
            key=lambda x: x[1]
        )[:5]
        if weak_points:
            parts.append(f"- 薄弱知识点: {', '.join(f'{k}({v:.0%})' for k, v in weak_points)}")

        # 互动模式
        inter, inter_conf = self.get_top_tag("interaction")
        if inter_conf > 0.3:
            parts.append(f"- 互动模式: {inter}")

        return "\n".join(parts)

    def system_prompt_block(self) -> str:
        """返回用于 system prompt 注入的画像块."""
        return self.prefetch()

    # ── 对话同步 (sync_turn) — 双源融合策略 ──

    # 正则规则库 (命中信号 → 建议置信度)
    _REGEX_RULES = {
        "emotional_state": {
            "frustrated": (["不会", "太难", "不懂", "放弃", "算了吧", "不行", "错了", "又错了", "好难"], 2, 0.8),
            "positive": (["会了", "懂了", "谢谢", "好玩", "有趣", "明白了", "成功了", "完成了"], 2, 0.8),
            "disengaged": (["嗯", "哦", "知道了", "随便", "..."], 2, 0.5),
        },
        "interaction": {
            "active": (["我想", "帮我", "怎么", "为什么", "能不能"], 1, 0.5),
            "passive": (["嗯", "哦", "好", "知道了"], 1, 0.4),
            "curious": (["为什么", "是什么", "怎么实现", "还有其他"], 1, 0.6),
        },
        "interest": {
            "game": (["游戏", "贪吃蛇", "打砖块", "迷宫", "闯关", "角色"], 1, 0.6),
            "animation": (["动画", "动起来", "移动", "效果", "画面"], 1, 0.6),
            "story": (["故事", "剧情", "对话", "情节", "角色对话"], 1, 0.6),
            "tool": (["工具", "计算器", "笔记", "管理系统", "实用"], 1, 0.6),
            "math": (["数学", "计算", "数字", "加减", "乘除", "公式"], 1, 0.6),
        },
    }

    def _regex_analyze(self, text: str) -> dict:
        """正则规则引擎: 输入文本 → 输出 {维度: {标签: 置信度}}."""
        text_lower = text.lower()
        detections: dict[str, dict[str, float]] = {}

        for dim, rules in self._REGEX_RULES.items():
            for tag, (keywords, min_hits, confidence) in rules.items():
                hits = sum(1 for kw in keywords if kw in text_lower)
                if hits >= min_hits:
                    detections.setdefault(dim, {})[tag] = confidence

        # 额外: 互动模式 — 长消息无问号 → active
        if len(text) > 50 and "?" not in text and "？" not in text:
            detections.setdefault("interaction", {})["active"] = 0.5

        return detections

    def _fuse(self, regex_hits: dict, llm_hits: dict = None) -> dict:
        """
        双源融合，返回 {维度: {标签: 新置信度}}。

        规则:
          - 正则命中 + LLM 未命中 → 置信度 × 0.85 打折
          - LLM 命中 + 正则未命中 → 置信度不变（原分）
          - 双源都命中 → regex × 0.4 + LLM × 0.6
          - 都没命中 → 旧标签置信度 × 0.9 衰减
        """
        llm_hits = llm_hits or {}
        fused: dict[str, dict[str, float]] = {}

        all_dims = set(list(regex_hits.keys()) + list(llm_hits.keys()))

        for dim in all_dims:
            regex_tags = regex_hits.get(dim, {})
            llm_tags = llm_hits.get(dim, {})
            all_tags = set(list(regex_tags.keys()) + list(llm_tags.keys()))

            fused[dim] = {}

            for tag in all_tags:
                r_conf = regex_tags.get(tag)
                l_conf = llm_tags.get(tag)

                if r_conf is not None and l_conf is not None:
                    # 双源命中 → 加权融合
                    fused[dim][tag] = round(r_conf * 0.4 + l_conf * 0.6, 3)
                elif l_conf is not None:
                    # 仅 LLM → 原分
                    fused[dim][tag] = round(l_conf, 3)
                elif r_conf is not None:
                    # 仅正则 → 打折
                    fused[dim][tag] = round(r_conf * 0.85, 3)

            # 该维度下没被命中的旧标签 → 衰减
            for old_tag, old_conf in self.tags.get(dim, {}).items():
                if old_tag not in fused[dim] and old_conf > 0.01:
                    fused[dim][old_tag] = round(old_conf * 0.9, 3)

        return fused

    def sync_turn(self, user_message: str, assistant_response: str,
                  llm_analysis: dict = None):
        """
        双源融合画像更新。

        Args:
            user_message: 用户消息
            assistant_response: AI 回复
            llm_analysis: LLM 语义分析结果 {维度: {标签: 置信度}}，可选
        """
        self.history.append({
            "time": datetime.now().isoformat(),
            "user": user_message[:200],
            "assistant": assistant_response[:200],
        })
        if len(self.history) > 60:
            self.history = self.history[-50:]  # 常驻截断，配合 save() 的 50 条上限

        # 合并用户+AI消息做正则分析
        combined_text = user_message + " " + assistant_response

        # 1. 正则引擎
        regex_hits = self._regex_analyze(combined_text)
        log.debug("[Profile:%s] regex hits: %s", self.student_id,
                  {d: list(t.keys()) for d, t in regex_hits.items()})

        # 2. 双源融合
        fused = self._fuse(regex_hits, llm_analysis)

        # 3. 应用融合结果
        for dim, tags in fused.items():
            for tag, new_conf in tags.items():
                old_conf = self.tags.get(dim, {}).get(tag, 0.0)
                if abs(new_conf - old_conf) > 0.01:
                    self.tags.setdefault(dim, {})[tag] = new_conf
                    log.info("[Profile:%s] %s.%s: %.2f → %.2f (regex=%s, llm=%s)",
                             self.student_id, dim, tag, old_conf, new_conf,
                             regex_hits.get(dim, {}).get(tag),
                             (llm_analysis or {}).get(dim, {}).get(tag))

        self.save()
