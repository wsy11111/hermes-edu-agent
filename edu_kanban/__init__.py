"""
Edu Kanban — 教学看板模板 + 辅助函数
=======================================
将原 edu-agent 的 5 种任务模板迁移到 Hermes 原生 kanban 系统。

对应原模块: archive/board/templates.py (TASK_TEMPLATES)

使用方式:
  通过 Hermes 原生 kanban_create 工具创建任务，
  prompt 从模板渲染而来。

模板:
  learning_analysis   — 学情分析
  exercise_generation — 个性化练习生成
  weekly_report       — 教学周报
  parent_report       — 家长报告
  student_alert       — 学生预警 (被 EduAlertEngine 使用)
"""

import logging

log = logging.getLogger(__name__)

# ── 5 种教学任务模板 ────────────────────────────────────────────

EDU_TASK_TEMPLATES = {
    "learning_analysis": {
        "name": "学情分析",
        "description": "分析指定学生/班级的知识点掌握情况，输出薄弱点诊断和改进建议",
        "priority": "high",
        "prompt": """请对以下学生进行学情分析：

学生: {student_name}
班级: {class_name}
分析维度: {dimensions}

要求：
1. 知识点掌握度评估（按 Scratch/Python 知识树）
2. 薄弱点识别（置信度 < 0.4 的知识点）
3. 改进建议（按优先级排序）
4. 对比上次分析的变化趋势

使用工具: student_profile_view
输出格式：结构化 Markdown 报告，含数据表格。""",
    },

    "exercise_generation": {
        "name": "个性化练习生成",
        "description": "为指定学生/班级生成分层编程练习题",
        "priority": "medium",
        "prompt": """请为以下学生生成个性化编程练习：

学生: {student_name}
知识点: {knowledge_point}
难度: {difficulty}
题目数量: {count}

要求：
1. 根据学生画像（学习风格、薄弱点）调整题型和描述方式
2. 包含示例输入输出
3. 给出评分标准
4. 附参考答案和易错点提示

使用工具: student_profile_view, edu_search""",
    },

    "weekly_report": {
        "name": "教学周报",
        "description": "生成指定班级的一周教学总结报告",
        "priority": "medium",
        "prompt": """请生成教学周报：

班级: {class_name}
周期: {week_range}

要求：
1. 本周教学内容回顾
2. 全班正确率统计（按知识点）
3. Top 3 进步最大学生
4. 需重点关注学生（连续 2 周正确率下降）
5. 下周教学建议

使用工具: student_list, student_profile_view""",
    },

    "parent_report": {
        "name": "家长报告",
        "description": "为家长生成学生月度成长报告（家长语言，300字内）",
        "priority": "medium",
        "prompt": """请为家长生成学生月度成长报告：

学生: {student_name}
月份: {month}

要求：
1. 用家长能懂的语言（避免编程术语，或用比喻解释）
2. 300 字以内
3. 包含：学到了什么、做得好的地方、需要鼓励的方向
4. 附 1-2 条亲子互动建议（不需要编程知识的家庭活动）
5. 不透露任何其他学生的信息

使用工具: student_profile_view""",
    },

    "student_alert": {
        "name": "学生预警",
        "description": "触发预警规则后自动创建的高优先级干预任务",
        "priority": "high",
        "prompt": """⚠ 学生预警 — 需要立即关注：

学生: {student_name}
预警类型: {alert_type}
预警详情: {alert_detail}
触发时间: {trigger_time}

请制定干预方案：
1. 问题诊断（根因分析）
2. 即时干预措施（接下来 24 小时）
3. 短期改进计划（1 周）
4. 是否需要通知家长（给出建议措辞）

使用工具: student_profile_view, edu_search
此任务优先级为最高，请立即处理。""",
    },
}


def render_edu_task(template_key: str, **kwargs) -> dict:
    """填充教学任务模板，返回 kanban_create 所需的参数字典。

    Args:
        template_key: 模板名 (learning_analysis / exercise_generation /
                     weekly_report / parent_report / student_alert)
        **kwargs: 模板变量 (student_name, class_name, ...)

    Returns:
        {"title": "...", "body": "...", "priority": "...", "assignee": "ai-worker"}
    """
    t = EDU_TASK_TEMPLATES.get(template_key)
    if not t:
        raise ValueError(
            f"Unknown template: {template_key}. "
            f"Available: {list(EDU_TASK_TEMPLATES)}"
        )

    prompt = t["prompt"]
    for k, v in kwargs.items():
        prompt = prompt.replace("{" + k + "}", str(v))

    title = f"[{t['name']}] {kwargs.get('student_name', '')} {kwargs.get('class_name', '')}".strip()

    return {
        "title": title,
        "body": prompt,
        "priority": t["priority"],
        "assignee": "ai-worker",
    }


def create_edu_task(ctx, template_key: str, **kwargs) -> str:
    """通过 Hermes 原生 kanban 创建教学任务。

    Args:
        ctx: PluginContext 实例
        template_key: 模板名
        **kwargs: 模板变量
    """
    import json

    task_params = render_edu_task(template_key, **kwargs)

    try:
        result = ctx.dispatch_tool("kanban_create", task_params)
        return result
    except Exception as e:
        return json.dumps({
            "ok": False,
            "error": str(e),
            "template": template_key,
        }, ensure_ascii=False)


def get_edu_templates() -> list:
    """返回所有教学任务模板的摘要列表。"""
    return [
        {
            "key": key,
            "name": t["name"],
            "description": t["description"],
            "priority": t["priority"],
        }
        for key, t in EDU_TASK_TEMPLATES.items()
    ]
