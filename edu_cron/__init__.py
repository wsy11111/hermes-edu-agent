"""
Edu Cron — 5 个教学定时任务 + Hermes cron 注册
================================================
将原 edu-agent 的 5 个 cron 任务迁移为 Hermes 原生 cron 格式。

对应原模块: archive/cron/jobs.py (BUILTIN_JOBS)

注册方式:
  from cron.jobs import create_job
  create_job(prompt=..., schedule=..., name=..., skills=[...])
"""

import logging

log = logging.getLogger(__name__)

# ── 5 个教学定时任务定义 ────────────────────────────────────────

EDU_CRON_JOBS = [
    {
        "id": "edu-daily-inspection",
        "name": "每日学习异常巡检",
        "schedule": "7 8 * * *",
        "description": "每天早晨课前检查所有学生的学习状态，识别异常并生成汇总表",
        "skills": ["hermes-edu:teacher-assistant"],
        "prompt": """执行每日学习异常巡检:

1. 检查每个学生的最近活跃时间（超过3天未登录标记为"失联风险"）
2. 检查本周对话中的负面情绪比例
3. 检查是否有连续2周正确率下降的学生
4. 按紧急度排序输出异常学生汇总表
5. 对高紧急度学生自动在看板创建预警任务

使用工具: student_list, student_profile_view, kanban_create

注意: 如果一切正常，回复 "[SILENT]" 以避免打扰。""",
    },
    {
        "id": "edu-weekly-report",
        "name": "每周学情周报",
        "schedule": "3 17 * * 1",
        "description": "周一傍晚生成各班级一周教学总结",
        "skills": ["hermes-edu:teacher-assistant"],
        "prompt": """生成每周学情周报:

1. 本周教学内容回顾（按班级汇总）
2. 各知识点正确率统计
3. Top 3 进步最大学生（给出具体数据）
4. 需重点关注学生（连续2周正确率下降或情绪异常）
5. 下周教学建议（基于数据趋势）

使用工具: student_list, student_profile_view
输出格式: 结构化 Markdown 报告，含数据表格。""",
    },
    {
        "id": "edu-monthly-parent-report",
        "name": "每月家长报告",
        "schedule": "3 10 1 * *",
        "description": "每月1号为每位学生生成家长版月度成长报告",
        "skills": ["hermes-edu:parent-insight"],
        "prompt": """为每位活跃学生生成家长版月度成长报告。

使用工具: student_list, student_profile_view

要求:
1. 使用 parent-insight 技能风格——零术语、多用比喻
2. 每份报告 300 字以内
3. 包含: 学了什么(比喻版)、闪光点、亲子活动建议、需要鼓励的方向
4. 只谈该学生的信息，绝不与其他学生对比

输出: 按学生分组的报告列表。""",
    },
    {
        "id": "edu-competitive-analysis",
        "name": "竞品周报",
        "schedule": "7 9 * * 1",
        "description": "周一早晨扫描编程教育赛道动态",
        "skills": ["hermes-edu:teacher-assistant"],
        "prompt": """生成竞品分析周报:

扫描范围:
- 直接竞品: 核桃编程、小码王、傲梦编程、VIPCODE
- 平台竞品: 学而思编程、猿编程、有道小图灵
- 国际参考: Scratch Foundation、Code.org、Tynker

分析维度:
1. 产品功能更新（本周新功能）
2. 用户反馈/评分变化
3. AI 功能亮点（竞品如何使用 AI）
4. 机会点识别（竞品未覆盖的需求）
5. 风险预警（政策/技术/市场）

输出: 本周关键动态摘要(3-5条) → 对比分析 → 机会点 → 风险预警""",
    },
    {
        "id": "edu-paper-tracking",
        "name": "论文追踪",
        "schedule": "13 14 * * 3",
        "description": "周三下午追踪 arXiv 教育 AI 最新论文",
        "skills": ["hermes-edu:teacher-assistant"],
        "prompt": """检索并分析最新的教育 AI / CS Education 论文:

搜索关键词: K-12 programming education, CS education AI tutoring, adaptive learning programming, computational thinking education

输出格式 (每篇论文):
- 标题 + arXiv ID
- 一句话摘要
- 与编程猫教学场景的相关性评级 (A/B/C)
- 可借鉴的技术/方法点
- 是否需要深入阅读的建议""",
    },
]


def register_edu_cron_jobs(ctx=None) -> list:
    """向 Hermes cron 系统注册教学定时任务。

    使用 Hermes 原生 cron.jobs.create_job() API。
    返回注册成功的任务 ID 列表。
    """
    from cron.jobs import create_job, get_job

    registered = []
    for job_def in EDU_CRON_JOBS:
        jid = job_def["id"]

        # 检查是否已注册（幂等）
        existing = get_job(jid)
        if existing:
            log.info("Cron job already exists: %s (%s)", jid, job_def["schedule"])
            registered.append(jid)
            continue

        try:
            create_job(
                prompt=job_def["prompt"],
                schedule=job_def["schedule"],
                name=job_def["name"],
                skills=job_def.get("skills"),
            )
            registered.append(jid)
            log.info("Cron job registered: %s (%s)", jid, job_def["schedule"])
        except Exception as e:
            log.warning("Failed to register cron job '%s': %s", jid, e)

    return registered


def get_edu_cron_jobs() -> list:
    """返回教学定时任务的定义列表（用于 /edu-status 展示）。"""
    return [
        {"id": j["id"], "name": j["name"], "schedule": j["schedule"],
         "description": j.get("description", "")}
        for j in EDU_CRON_JOBS
    ]
