# Hermes Edu Agent v2.0.0

基于 [Nous Research Hermes Agent](https://github.com/NousResearch/hermes-agent) v0.16 插件架构二次开发的 K12 编程教育 AI 智能体。

## 架构

```
┌─────────────────────────────────────────────────────────────────┐
│             Hermes Agent v0.16 Core (不动)                       │
│  AIAgent → Model Providers (30+) → Tool Registry → Gateway      │
├─────────────────────────────────────────────────────────────────┤
│  插件层 (hermes-edu)                                             │
│  ┌──────────────────────┐  ┌──────────────────────────────────┐ │
│  │ edu-rag              │  │ edu-profile                      │ │
│  │ ContextEngine        │  │ ProfileManager                   │ │
│  │ · BM25+Dense+Keyword │  │ · 六维学生画像                   │ │
│  │ · Reranker 精排      │  │ · EMA 置信度                     │ │
│  │ · 14条预置知识       │  │ · 双源融合更新                   │ │
│  │ · 38个触发词         │  │ · JSON 持久化                    │ │
│  └──────────────────────┘  └──────────────────────────────────┘ │
├─────────────────────────────────────────────────────────────────┤
│  技能层 (5 个 SKILL.md)                                          │
│  student-tutor / teacher-assistant / parent-insight             │
│  code-reviewer / project-guide                                  │
├─────────────────────────────────────────────────────────────────┤
│  编排层 (Hermes 原生 Kanban + Cron)                               │
│  · 5 种教学任务模板     · 5 个定时任务     · 4 条预警规则        │
└─────────────────────────────────────────────────────────────────┘
```

## 快速开始

### 前置条件

- Python 3.11+
- LLM API Key (DeepSeek / OpenAI / Anthropic 等)

### 方式一：Web 面板启动（推荐）

```bash
# 1. 克隆项目
git clone https://github.com/wsy11111/hermes-edu-agent.git
cd hermes-edu-agent

# 2. 安装依赖
pip install fastapi uvicorn openai pyyaml

# 3. 配置 API Key
echo "DEEPSEEK_API_KEY=sk-xxx" >> ~/.hermes/.env

# 4. 启动
python web_server.py --port 8080
```

浏览器打开 **http://localhost:8080**，即可使用教学管理面板：
- **看板** — 4 列 Kanban（创建/认领/完成/审核）
- **AI 对话** — SSE 流式，三角色切换（学生/教师/家长）
- **定时任务** — 5 个教学自动化任务
- **学生画像** — 六维画像 + 教学策略建议

### 方式二：Hermes Agent 插件模式

```bash
# 1. 安装 Hermes Agent
pip install hermes-agent

# 2. 链接插件
ln -s $(pwd) ~/.hermes/plugins/hermes-edu

# 3. 启用插件
hermes plugins enable hermes-edu

# 4. 启动 Hermes Dashboard
hermes dashboard --port 8842

# 或 CLI 模式
hermes --skill hermes-edu:student-tutor
```

编辑 `~/.hermes/config.yaml`：

```yaml
plugins:
  enabled:
    - hermes-edu

model:
  provider: deepseek
  default: deepseek-chat
```

## 功能模块

### 1. 教学技能 (Skills)

5 个教学角色技能，通过 SKILL.md 声明式定义：

| 技能 | 角色 | 用途 |
|------|------|------|
| `student-tutor` | 学生 | 个性化编程辅导，适配学习风格 |
| `teacher-assistant` | 教师 | 学情分析、练习生成、教学周报 |
| `parent-insight` | 家长 | 成长报告、术语翻译、亲子建议 |
| `code-reviewer` | 学生 | 适龄代码评审，三明治反馈法 |
| `project-guide` | 学生 | 脚手架式项目引导 |

使用方式：
```bash
hermes --skill hermes-edu:student-tutor    # CLI 启动指定技能
/skill student-tutor                        # 对话中切换技能
```

### 2. 知识库 RAG (edu-rag)

BM25 + Dense + Keyword 三路检索，Cross-encoder 精排。

**预置知识：** 14 条，覆盖 Scratch (7) + Python (6) + AI 通识 (1)

**检索流程：** 用户查询 → 查询改写 → 三路检索 → Reranker 精排 → Top-K

**工具：**
- `edu_search` — 搜索编程教育知识库
- `edu_rag_stats` — 查看知识库统计

### 3. 学生画像 (edu-profile)

六维学生画像系统，对话驱动自动更新。

| 维度 | 可选标签 |
|------|---------|
| learning_style | visual / auditory / kinesthetic / reading |
| knowledge_mastery | 按知识点: 0.0-1.0 |
| interest | game / animation / story / tool / math / art / music |
| emotional_state | positive / neutral / frustrated / disengaged |
| interaction | active / passive / curious / avoidant |
| progress_speed | fast / normal / slow / stuck |

**更新机制：** 对话结束 → 正则关键词检测 + LLM 语义分析 → 双源融合 (regex×0.85 | LLM×原分 | 双源→0.4:0.6)

**工具：**
- `student_profile_view` — 查看学生画像 + 教学策略建议
- `student_profile_update` — 更新学生画像标签
- `student_list` — 列出所有学生

**演示数据：** 张三、李四、王五 (3 个预置学生)

### 4. 看板任务 (Kanban)

基于 Hermes 原生 7 状态看板，5 种教学任务模板：

| 模板 | 优先级 | 用途 |
|------|--------|------|
| `learning_analysis` | high | 学情分析：薄弱点诊断 + 改进建议 |
| `exercise_generation` | medium | 分层练习生成：基础/提高/挑战 |
| `weekly_report` | medium | 教学周报：正确率 + 进步趋势 |
| `parent_report` | medium | 家长报告：300字，零术语 |
| `student_alert` | high | 学生预警：干预方案制定 |

使用方式：
```bash
/edu-task learning_analysis 张三    # 创建学情分析任务
hermes kanban list                   # 查看看板
```

### 5. 定时任务 (Cron)

5 个教学自动化任务：

| 任务 | 调度 | 说明 |
|------|------|------|
| 每日学习异常巡检 | 每天 8:07 | 检查失联/情绪/正确率异常 |
| 每周学情周报 | 周一 17:03 | 班级教学数据汇总 |
| 每月家长报告 | 每月1号 10:03 | 每位学生月度报告 |
| 竞品周报 | 周一 9:07 | 编程教育赛道动态 |
| 论文追踪 | 周三 14:13 | arXiv 教育 AI 论文 |

### 6. 预警规则 (Alerts)

4 条自动预警规则，触发时在看板创建高优先级任务：

| 规则 | 紧急度 | 触发条件 |
|------|--------|---------|
| 连续正确率下降 | 高 | 连续 3 周正确率趋势向下 |
| 超过3天未登录 | 中 | 流失风险检测 |
| 高频负面情绪 | 中 | 负面信号占比 > 40%，对话 > 10 轮 |
| 知识点停留过久 | 低 | 花费时间 > 预期 × 2 |

## 斜杠命令

| 命令 | 用途 |
|------|------|
| `/edu-status` | 查看插件状态：知识库、画像、定时任务 |
| `/edu-search <关键词>` | 手动搜索编程知识库 |
| `/edu-task <模板> <学生>` | 创建教学看板任务 |
| `/edu-cron` | 查看定时任务列表 |

## API 工具

| 工具 | 所属模块 |
|------|---------|
| `edu_search` | edu-rag: 搜索知识库 |
| `edu_rag_stats` | edu-rag: 知识库统计 |
| `student_profile_view` | edu-profile: 查看画像 |
| `student_profile_update` | edu-profile: 更新画像 |
| `student_list` | edu-profile: 学生列表 |

## 目录结构

```
hermes-edu-agent/
├── __init__.py                    # register(ctx) — 插件入口
├── plugin.yaml                    # 插件元数据
├── pyproject.toml                 # pip install 支持
│
├── edu_rag/                       # ContextEngine: 知识库 RAG
│   ├── __init__.py                #   EduRAGContextEngine
│   ├── knowledge_store.py         #   统一知识库
│   ├── knowledge.py               #   14条预置知识
│   ├── triggers.py                #   38个触发词
│   ├── _utils.py                  #   Embedding (TF-IDF 兜底)
│   └── retrievers/                #   BM25/Dense/Keyword/Reranker
│
├── edu_profile/                   # ProfileManager: 学生画像
│   ├── __init__.py                #   EduProfileProvider
│   ├── student.py                 #   六维画像 + EMA + 双源融合
│   └── store.py                   #   JSON 原子写入
│
├── edu_cron/                      # 定时任务 + 预警规则
│   ├── __init__.py                #   5个定时任务注册
│   └── alerts.py                  #   4条预警规则引擎
│
├── edu_kanban/                    # 看板模板
│   └── __init__.py                #   5种任务模板
│
├── skills/edu/                    # SKILL.md 教学技能
│   ├── student-tutor/SKILL.md
│   ├── teacher-assistant/SKILL.md
│   ├── parent-insight/SKILL.md
│   ├── code-reviewer/SKILL.md
│   └── project-guide/SKILL.md
│
├── archive/                       # 原 edu-agent 参考代码
└── docs/                          # 设计文档
```

## 技术栈

- **Agent 框架:** Hermes Agent v0.16 (Nous Research)
- **语言:** Python 3.11+
- **LLM:** DeepSeek / Claude / GPT / 任意 OpenAI-compatible
- **检索:** BM25 (rank-bm25) + Dense (sentence-transformers/TF-IDF) + Keyword
- **精排:** Cross-encoder (BGE-Reranker / TF-IDF fallback)
- **存储:** JSON 文件 (学生画像) + SQLite (看板, Hermes 原生)
- **调度:** Hermes 原生 cron (croniter)

## 扩展点映射

| Hermes 扩展点 | 本插件实现 | 对应原模块 |
|-------------|----------|----------|
| ContextEngine | `EduRAGContextEngine` | `archive/rag/` |
| Tool Registry | `edu_search` 等 5 个工具 | `archive/agent/tools.py` |
| Skills (SKILL.md) | 5 个教学技能 | `archive/agent/skills.py` |
| Hooks | pre/post_llm_call, on_session_start | — |
| Kanban | 5 种任务模板 | `archive/board/templates.py` |
| Cron | 5 个定时任务 | `archive/cron/jobs.py` |
| Slash Commands | /edu-status 等 4 个 | — |

## License

MIT
