"""
教育查询触发词检测 + 查询分类.

38 个触发词覆盖 Scratch / Python / Debug / 项目帮助 / 练习请求.
"""

import re

# 教育查询触发词 — 检测到即触发 RAG 检索
EDU_TRIGGER_WORDS = [
    # Scratch
    "scratch", "积木", "角色", "舞台", "绿旗", "克隆", "广播",
    "造型", "背景", "运动", "侦测", "外观", "事件",
    # Python
    "python", "print", "range", "列表", "循环", "for", "while",
    "if", "else", "elif", "函数", "def", "变量", "字符串", "报错",
    "bug", "怎么", "如何", "怎么做", "教", "帮我", "不会", "不懂",
    "什么是", "什么意思", "看不懂", "出错了", "不对", "错了",
    # AI
    "AI", "人工智能", "机器学习",
]

# 复合触发 (需要至少 2 个关键词匹配才算)
COMPOUND_TRIGGERS = [
    (["做", "游戏"], "project_help"),
    (["写", "代码"], "project_help"),
    (["生成", "练习"], "exercise_request"),
    (["出", "题"], "exercise_request"),
    (["帮我", "看看"], "debugging"),
    (["为什么", "不行"], "debugging"),
]


def detect_edu_query(text: str) -> bool:
    """检测是否为教育相关查询."""
    text_lower = text.lower()
    hits = sum(1 for kw in EDU_TRIGGER_WORDS if kw in text_lower)
    return hits >= 1


def classify_query(text: str) -> str:
    """
    查询分类.

    Returns:
        concept_explanation: "什么是循环？"
        debugging:           "我的代码报错了"
        project_help:        "怎么做贪吃蛇？"
        exercise_request:    "给我几道练习题"
    """
    text_lower = text.lower()

    # 练习请求
    if any(kw in text_lower for kw in ["练习", "题目", "出题", "测验"]):
        return "exercise_request"

    # Debug
    if any(kw in text_lower for kw in ["报错", "出错", "不对", "不行", "错了", "bug"]):
        return "debugging"

    # 项目帮助
    for words, cat in COMPOUND_TRIGGERS:
        if all(w in text_lower for w in words):
            return cat

    # 概念解释
    if any(kw in text_lower for kw in ["什么是", "什么意思", "解释"]):
        return "concept_explanation"

    return "concept_explanation"


def extract_keywords(text: str) -> list[str]:
    """从查询文本中提取关键词."""
    text_lower = text.lower()
    found = []
    for kw in EDU_TRIGGER_WORDS:
        if len(kw) >= 2 and kw in text_lower:
            found.append(kw)
    return list(set(found))
