# Hermes Edu Agent — K12 编程教育 AI 智能体

基于 Python + FastAPI + DeepSeek 的教学管理平台，覆盖教师、学生、家长三类用户场景。

## 快速启动

```bash
# 1. 安装依赖
pip install fastapi uvicorn openai pyyaml croniter pdfplumber rank-bm25 scikit-learn

# 2. 设置 API Key
set OPENAI_API_KEY=sk-xxx          # Windows
export OPENAI_API_KEY=sk-xxx       # Mac/Linux

# 3. 启动
cd D:\hermes-edu-agent
python main.py
```

浏览器打开 **http://localhost:8080**。

### 启动参数

```bash
python main.py --port 8080          # 指定端口
python main.py --no-cron            # 不启动定时任务
python main.py --no-dispatch        # 不启动看板自动调度
python main.py --demo-students 5    # 预创建5个演示学生
```

### 配置

编辑 `config.yaml` 设置模型和 API：

```yaml
agent:
  model: "deepseek-chat"
  base_url: "https://api.deepseek.com/v1"
  # api_key 优先从环境变量 OPENAI_API_KEY 读取
```

---

## 前端页面操作

前端有 **4 个页签**，顶部导航栏切换：

### 1. 看板

教学任务管理面板，4 列 Kanban：

```
backlog → in_progress → review → done
(待处理)   (进行中)     (待审核)  (已完成)
```

**创建任务：**
1. 在顶部输入框填写任务标题（如"给张三出 5 道循环题"）
2. 可选填写补充说明
3. 点击"创建任务 (AI 执行)"

**任务自动流转：**
- 创建 → backlog → 最多 30 秒后被 AI Worker 自动认领 → in_progress
- AI 执行完毕 → 自动移入 review
- 教师点击任务卡片审核：**通过** 或 **驳回**（驳回会回到 backlog）

**不需要手动认领或完成 — 全自动。**

### 2. AI 对话

自然语言交互入口，三角色切换：

| 角色 | 用途 | 自动激活的技能 |
|------|------|-------------|
| 学生视角 | 提问编程问题 | student-tutor |
| 教师视角 | 学情分析、出题、写报告 | teacher-assistant |
| 家长视角 | 查看孩子学习情况 | parent-insight |

支持斜杠命令手动切换技能：`/code-reviewer` `/project-guide`

输入学生姓名可将该学生的六维画像注入对话上下文。

### 3. 定时任务

5 个内置自动化任务：

| 任务 | 触发时间 | 做什么 |
|------|---------|--------|
| 每日学习异常巡检 | 每天 8:30 | 检查异常学生 → 输出汇总 |
| 每周学情周报 | 周一 17:00 | 各班教学数据汇总 |
| 每月家长报告 | 每月 1 号 10:00 | 每位学生月度报告 |
| 竞品周报 | 周一 9:00 | 编程教育赛道动态 |
| 论文追踪 | 周三 14:00 | arXiv 教育 AI 论文 |

每个任务旁边有**"立即执行"**按钮，可手动触发。

### 4. 学生画像

查看和刷新学生六维标签数据：
- 学习风格（视觉/听觉/动手/阅读）
- 知识点掌握度
- 兴趣偏好
- 情感状态
- 互动模式
- 进步速度

---

## 核心触发方式

系统有 **5 种触发方式**：

| 方式 | 入口 | 谁触发 | 走哪个 Profile |
|------|------|--------|--------------|
| **Web 对话** | AI 对话页签 | 学生/教师/家长手动输入 | Teacher |
| **看板任务** | 看板页签创建任务 | 教师创建 → AI Worker 自动执行 | AI Worker |
| **定时任务** | 定时任务页签 | Cron 到点自动触发 | AI Monitor |
| **预警规则** | 后台自动轮询 | 条件满足自动建预警任务 | AI Monitor |
| **斜杠命令** | AI 对话中输入 `/code-reviewer` | 手动 | Teacher |

---

## 核心功能模块

```
hermes-edu-agent/
├── main.py              ← 启动入口
├── config.yaml          ← 配置文件
│
├── board/               ← B端看板
│   ├── manager.py       ← SQLite 状态机
│   ├── dispatcher.py    ← 30s 自动调度器
│   └── templates.py     ← 5 种任务模板
│
├── agent/               ← Agent 引擎
│   ├── loop.py          ← LLM 工具调用循环
│   ├── tools.py         ← 6 个内置工具
│   └── skills.py        ← 5 个教学技能
│
├── profile/             ← 学生画像
│   ├── student.py       ← 六维画像 + 双源融合
│   └── store.py         ← JSON 持久化
│
├── cron/                ← 定时任务
│   ├── scheduler.py     ← croniter 调度器
│   └── jobs.py          ← 5 个任务 + 4 条预警规则
│
├── rag/                 ← 知识库检索
│   ├── engine.py        ← RAG 引擎
│   ├── knowledge_store.py ← 统一知识库
│   ├── chunking.py      ← 6 种分块策略
│   ├── metrics.py       ← 5 个评估指标
│   ├── benchmark.py     ← 自动选最优策略
│   ├── pdf_parser.py    ← PDF 双引擎解析
│   └── retrievers/      ← 三路检索 (BM25 + Dense + Keyword)
│
├── web/                 ← Web 前端
│   ├── api.py           ← FastAPI 15 个端点
│   └── static.py        ← 内嵌 HTML 面板
│
└── docs/                ← 设计文档
```

### 三端 Profile 权限

| 工具 | Teacher | AI Worker | AI Monitor |
|------|---------|-----------|------------|
| search_knowledge | ✅ | ✅ | ✅ |
| query_board | ✅ | ✅ | ✅ |
| view_student_profile | ✅ | ✅ | ✅ |
| run_python | ✅ | ✅ | ❌ |
| create_board_task | ✅ | ❌ | ✅(预警时) |
| update_student_profile | ✅ | ❌ | ❌ |

### 学生画像更新 — 双源融合

```
对话结束 → 正则关键词检测 + LLM 语义分析
              │                │
         regex×0.85       LLM 原分
              │                │
              └──── 双源都命中 ────┘
                      │
              regex×0.4 + LLM×0.6
                      │
                   写入画像
```

### PDF 知识库

```bash
# 导入 PDF 到知识库
python -m rag.benchmark docs/example.pdf    # 自动选最优分块策略

# 跑分块策略对比
python -m rag.benchmark docs/example.pdf --compare
```

---

## API 端点

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/` | 前端页面 |
| GET | `/api/board/tasks` | 看板任务列表 |
| POST | `/api/board/tasks` | 创建任务 |
| POST | `/api/board/tasks/{id}/claim` | 认领任务 |
| POST | `/api/board/tasks/{id}/complete` | 完成任务 |
| POST | `/api/board/tasks/{id}/approve` | 审核通过 |
| POST | `/api/board/tasks/{id}/reject` | 驳回任务 |
| GET | `/api/cron/jobs` | 定时任务列表 |
| POST | `/api/cron/trigger/{id}` | 手动触发 |
| POST | `/api/agent/chat` | Agent 对话 |
| GET | `/api/profile/{name}` | 学生画像 |
| POST | `/api/profile/update` | 更新画像 |
| GET | `/api/health` | 健康检查 |
