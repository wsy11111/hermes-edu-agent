"""
5 个预定义定时任务 + 4 条预警规则.

任务节奏:
  每日学习异常巡检  — 每天 8:30
  每周学情周报      — 周一 17:00
  每月家长报告      — 每月 1 号 10:00
  竞品周报          — 周一 9:00
  论文追踪          — 周三 14:00

预警规则:
  1. 连续正确率下降   (高) — 连续3周正确率trend向下
  2. 超过3天未登录    (中) — 流失风险
  3. 高频负面情绪     (中) — negative_signal_ratio > 0.4 且对话 > 10轮
  4. 单一知识点停留过久 (低) — time_on_topic > expected_time × 2
"""

import logging
from datetime import datetime, timedelta
from typing import Callable

log = logging.getLogger(__name__)

# ── 5 个定时任务定义 ──

BUILTIN_JOBS = [
    {
        "id": "daily-inspection",
        "name": "每日学习异常巡检",
        "schedule": "30 8 * * *",
        "description": "每天早晨课前检查所有学生的学习状态，识别异常并生成汇总表",
        "prompt": """执行每日学习异常巡检:

1. 检查每个学生的最近活跃时间（超过3天未登录标记为"失联风险"）
2. 检查本周对话中的负面情绪比例
3. 检查是否有连续2周正确率下降的学生
4. 按紧急度排序输出异常学生汇总表
5. 对高紧急度学生自动在看板创建预警任务

注意: 如果一切正常，回复 "[SILENT]" 以避免打扰。""",
        "enabled": True,
    },
    {
        "id": "weekly-report",
        "name": "每周学情周报",
        "schedule": "0 17 * * 1",
        "description": "周一傍晚生成各班级一周教学总结",
        "prompt": """生成每周学情周报:

1. 本周教学内容回顾（按班级汇总）
2. 各知识点正确率统计
3. Top 3 进步最大学生（给出具体数据）
4. 需重点关注学生（连续2周正确率下降或情绪异常）
5. 下周教学建议（基于数据趋势）

输出格式: 结构化 Markdown 报告，含数据表格。""",
        "enabled": True,
    },
    {
        "id": "monthly-parent-report",
        "name": "每月家长报告",
        "schedule": "0 10 1 * *",
        "description": "每月1号为每位学生生成家长版月度成长报告",
        "prompt": """为每位活跃学生生成家长版月度成长报告。

要求:
1. 使用 parent-insight 技能风格——零术语、多用比喻
2. 每份报告 300 字以内
3. 包含: 学了什么(比喻版)、闪光点、亲子活动建议、需要鼓励的方向
4. 只谈该学生的信息，绝不与其他学生对比

输出: 按学生分组的报告列表。""",
        "enabled": True,
    },
    {
        "id": "competitive-analysis",
        "name": "竞品周报",
        "schedule": "0 9 * * 1",
        "description": "周一早晨扫描编程教育赛道动态",
        "prompt": """生成竞品分析周报:

扫描范围:
- 直接竞品: 核桃编程、小码王、傲梦编程、VIPCODE
- 平台竞品: 学而思编程、猿编程、有道小图灵
- 国际参考: Scratch Foundation、Code.org、Tynker

分析维度:
1. 产品功能更新（本周新功能）
2. 用户反馈/评分变化（App Store/应用商店评分趋势）
3. AI 功能亮点（竞品如何使用 AI）
4. 机会点识别（竞品未覆盖的需求）
5. 风险预警（政策/技术/市场）

输出: 本周关键动态摘要(3-5条) → 对比分析 → 机会点 → 风险预警""",
        "enabled": True,
    },
    {
        "id": "paper-tracking",
        "name": "论文追踪",
        "schedule": "0 14 * * 3",
        "description": "周三下午追踪 arXiv 教育 AI 最新论文",
        "prompt": """检索并分析最新的教育 AI / CS Education 论文:

搜索关键词: K-12 programming education, CS education AI tutoring, adaptive learning programming, computational thinking education

输出格式 (每篇论文):
- 标题 + arXiv ID
- 一句话摘要
- 与编程猫教学场景的相关性评级 (A/B/C)
- 可借鉴的技术/方法点
- 是否需要深入阅读的建议""",
        "enabled": True,
    },
]

# ── 4 条预警规则 ──


class AlertRules:
    """预警规则引擎 — 检测学生异常状态，触发时在看板自动创建预警任务."""

    def __init__(self, board=None):
        self.board = board  # BoardManager，用于自动创建预警任务

    # 规则1: 连续正确率下降 (高紧急度)
    def check_accuracy_decline(self, student_name: str,
                               weekly_accuracy: list[float]) -> bool:
        """
        Args:
            weekly_accuracy: 最近N周的正确率列表 [0.85, 0.78, 0.72, ...]
        Returns:
            True 如果连续3周下降
        """
        if len(weekly_accuracy) < 3:
            return False
        recent = weekly_accuracy[-3:]
        is_declining = all(recent[i] > recent[i + 1] for i in range(len(recent) - 1))
        if is_declining:
            log.warning("ALERT: %s accuracy declining: %s", student_name, recent)
            self._create_alert(student_name, "连续正确率下降",
                               f"最近3周正确率持续下降: {recent}")
        return is_declining

    # 规则2: 超过3天未登录 (中紧急度)
    def check_inactive(self, student_name: str, last_active: datetime) -> bool:
        days_inactive = (datetime.now() - last_active).days
        if days_inactive > 3:
            log.warning("ALERT: %s inactive for %d days", student_name, days_inactive)
            self._create_alert(student_name, "超过3天未登录",
                               f"最后一次活跃: {last_active.strftime('%Y-%m-%d')}, 已{days_inactive}天未登录")
            return True
        return False

    # 规则3: 高频负面情绪 (中紧急度)
    def check_negative_emotion(self, student_name: str, total_turns: int,
                               negative_signals: int) -> bool:
        if total_turns < 10:
            return False
        ratio = negative_signals / total_turns
        if ratio > 0.4:
            log.warning("ALERT: %s high negative emotion: %.0f%% (%d/%d turns)",
                        student_name, ratio * 100, negative_signals, total_turns)
            self._create_alert(student_name, "高频负面情绪",
                               f"最近{total_turns}轮对话中负面信号占比{ratio:.0%}，挫败感积累风险")
            return True
        return False

    # 规则4: 单一知识点停留过久 (低紧急度)
    def check_topic_stuck(self, student_name: str, topic: str,
                          time_spent_hours: float, expected_hours: float) -> bool:
        if time_spent_hours > expected_hours * 2:
            log.warning("ALERT: %s stuck on '%s': %.1fh vs expected %.1fh",
                        student_name, topic, time_spent_hours, expected_hours)
            self._create_alert(student_name, "单一知识点停留过久",
                               f"在「{topic}」上已花费{time_spent_hours:.1f}小时(预期{expected_hours:.1f}小时)，学习节奏问题")
            return True
        return False

    def _create_alert(self, student_name: str, alert_type: str, detail: str):
        """在 Kanban 看板上自动创建高优先级预警任务."""
        if not self.board:
            return
        from board.templates import render_template
        task_params = render_template(
            "student_alert",
            student_name=student_name,
            alert_type=alert_type,
            alert_detail=detail,
            trigger_time=datetime.now().strftime("%Y-%m-%d %H:%M"),
        )
        tid = self.board.create(
            title=task_params["title"],
            description=task_params["description"],
            template="student_alert",
            assignee="ai-worker",
            priority=10,
            params={"student_name": student_name, "alert_type": alert_type, "detail": detail},
        )
        log.info("Alert task created: %s for %s", tid, student_name)
