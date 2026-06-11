"""
Edu Alert Rules — 4 条教学预警规则
===================================
从原 archive/cron/jobs.py 迁移而来。

预警规则:
  1. 连续正确率下降   (高) — 连续3周正确率trend向下
  2. 超过3天未登录    (中) — 流失风险
  3. 高频负面情绪     (中) — negative_signal_ratio > 0.4 且对话 > 10轮
  4. 单一知识点停留过久 (低) — time_on_topic > expected_time × 2

当规则触发时，通过 Hermes 原生 kanban 系统自动创建预警任务。
"""

import json
import logging
from datetime import datetime, timedelta

log = logging.getLogger(__name__)


class EduAlertEngine:
    """教学预警规则引擎 — 检测学生异常状态，自动创建看板预警任务。"""

    def __init__(self, profile_mgr=None):
        self._profile_mgr = profile_mgr  # EduProfileProvider 实例

    # ── 规则1: 连续正确率下降 ─────────────────────────────────

    def check_accuracy_decline(self, student_name: str,
                               weekly_accuracy: list) -> bool:
        """连续3周正确率下降 → 创建预警。

        Args:
            weekly_accuracy: [0.85, 0.78, 0.72, ...]
        """
        if len(weekly_accuracy) < 3:
            return False
        recent = weekly_accuracy[-3:]
        is_declining = all(
            recent[i] > recent[i + 1] for i in range(len(recent) - 1)
        )
        if is_declining:
            log.warning("ALERT: %s accuracy declining: %s", student_name, recent)
            self._create_alert_task(
                student_name, "连续正确率下降",
                f"最近3周正确率持续下降: {recent}"
            )
        return is_declining

    # ── 规则2: 超过3天未登录 ─────────────────────────────────

    def check_inactive(self, student_name: str, last_active: datetime) -> bool:
        """超过3天未登录 → 创建预警。"""
        days_inactive = (datetime.now() - last_active).days
        if days_inactive > 3:
            log.warning("ALERT: %s inactive for %d days",
                        student_name, days_inactive)
            self._create_alert_task(
                student_name, "超过3天未登录",
                f"最后一次活跃: {last_active.strftime('%Y-%m-%d')}, "
                f"已{days_inactive}天未登录"
            )
            return True
        return False

    # ── 规则3: 高频负面情绪 ───────────────────────────────────

    def check_negative_emotion(self, student_name: str,
                               total_turns: int,
                               negative_signals: int) -> bool:
        """负面情绪信号占比 > 40% → 创建预警。"""
        if total_turns < 10:
            return False
        ratio = negative_signals / total_turns
        if ratio > 0.4:
            log.warning("ALERT: %s high negative emotion: %.0f%% (%d/%d)",
                        student_name, ratio * 100,
                        negative_signals, total_turns)
            self._create_alert_task(
                student_name, "高频负面情绪",
                f"最近{total_turns}轮对话中负面信号占比{ratio:.0%}，挫败感积累风险"
            )
            return True
        return False

    # ── 规则4: 单一知识点停留过久 ─────────────────────────────

    def check_topic_stuck(self, student_name: str, topic: str,
                          time_spent_hours: float,
                          expected_hours: float) -> bool:
        """在单个知识点花费超过预期2倍 → 创建预警。"""
        if time_spent_hours > expected_hours * 2:
            log.warning("ALERT: %s stuck on '%s': %.1fh vs %.1fh",
                        student_name, topic,
                        time_spent_hours, expected_hours)
            self._create_alert_task(
                student_name, "单一知识点停留过久",
                f"在「{topic}」上已花费{time_spent_hours:.1f}小时"
                f"(预期{expected_hours:.1f}小时)，学习节奏问题"
            )
            return True
        return False

    # ── 预警任务创建 ──────────────────────────────────────────

    def _create_alert_task(self, student_name: str,
                           alert_type: str, detail: str):
        """通过 Hermes 原生 kanban 系统创建高优先级预警任务。

        使用 tools.registry 调用 kanban_create 工具，
        而非直接操作 SQLite — 确保走 Hermes 标准的 CAS/workspace 流程。
        """
        from tools.registry import registry

        title = f"[学生预警] {student_name} — {alert_type}"
        body = (
            f"## ⚠ 学生预警 — 需要立即关注\n\n"
            f"- **学生**: {student_name}\n"
            f"- **预警类型**: {alert_type}\n"
            f"- **预警详情**: {detail}\n"
            f"- **触发时间**: {datetime.now().strftime('%Y-%m-%d %H:%M')}\n\n"
            f"### 请制定干预方案\n"
            f"1. 问题诊断（根因分析）\n"
            f"2. 即时干预措施（接下来 24 小时）\n"
            f"3. 短期改进计划（1 周）\n"
            f"4. 是否需要通知家长（给出建议措辞）\n\n"
            f"此任务优先级为最高，请立即处理。"
        )

        try:
            result = registry.dispatch("kanban_create", {
                "title": title,
                "body": body,
                "priority": "high",
                "assignee": "ai-worker",
            })
            data = json.loads(result) if isinstance(result, str) else result
            if data.get("ok"):
                log.info("Alert task created: %s → %s",
                         alert_type, data.get("task_id", "?"))
            else:
                log.warning("Alert task creation failed: %s", data)
        except Exception as e:
            # kanban_create 可能不可用（例如 gateway 模式），降级为纯日志
            log.warning(
                "Cannot create alert kanban task for %s (%s): %s — "
                "alert logged only (kanban_create not available in this context)",
                student_name, alert_type, e,
            )
            log.info(
                "ALERT LOGGED — student=%s type=%s detail=%s time=%s",
                student_name, alert_type, detail,
                datetime.now().isoformat(),
            )
