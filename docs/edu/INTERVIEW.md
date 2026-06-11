# Hermes Edu Agent — 面试常见 56 问答

## 一、项目概览（Q1-Q5）

### Q1: 用一句话介绍这个项目？

基于 Nous Research 开源的 Hermes Agent 框架，面向 K12 编程教育二次开发的三角色（学生/教师/家长）AI 智能体系统，具备 RAG 课程知识库、六维学生画像、分角色教学技能、B 端教学管理看板和自动化运营能力。

### Q2: 项目解决什么核心痛点？

1. **学生端**：大班教学无法个性化——每个学生水平、风格、兴趣不同，但老师不可能对 30 个学生逐一适配
2. **教师端**：学情分析、练习生成、学生预警全部依赖人工，效率低下
3. **家长端**：家长不懂编程，无法看懂技术数据，不知道该怎么做亲子互动

### Q3: 面向哪些用户角色？为什么这样分？

学生、教师、家长三个角色。它们的需求完全不同——学生要"教我"，老师要"帮我管理"，家长要"翻译给我听"。在 Hermes 中通过 Profile 隔离实现三端数据独立、工具集独立、技能独立，互不干扰。

### Q4: 项目代码量多大？

核心插件代码约 2000 行 Python，技能定义和配置文件约 500 行。这是刻意控制的结果——在成熟框架上做二次开发，重点是设计而非堆代码。业务逻辑高度集中在两个插件（edu-rag、student-profile）和五个技能（skills/edu/），每个文件职责清晰。

### Q5: 你是如何确保"零核心代码侵入"的？

Hermes 提供了三个标准扩展点 ABC：ContextEngine、MemoryProvider、Plugin register(ctx)。我的两个插件分别实现了 ContextEngine（edu-rag）和 MemoryProvider（student-profile），通过 `plugin.yaml` + `register(ctx)` 函数注册。技能则是纯声明式的 SKILL.md 文件，放在 `~/.hermes/skills/edu/` 目录下自动发现。全程没有修改 `run_agent.py` 或 `model_tools.py` 的任何一行。

---

## 二、架构与框架（Q6-Q13）

### Q6: 描述一下项目整体架构？

六层架构（自顶向下）：

- **接入层**：企业微信 Bot / 微信小程序 / Web Chat / TUI Dashboard，多渠道统一接入


接入通道	主要使用角色	场景
企业微信 Bot	教师、家长	教师日常办公（学情查看/任务审批/预警通知），家长接收月度报告+即时咨询
微信小程序	学生、家长	学生课后的 AI 辅导入口，家长查看成长报告
Web Chat	学生（上课中）、教师（后台）	课堂配套的 Web 端 AI 对话，教师管理后台
TUI Dashboard	开发者、运维、教师管理员	CLI 终端看板，Kanban 任务管理、系统监控
- **Hermes Core**：对话循环引擎（AIAgent）+ 工具编排系统（model_tools）+ 记忆管理
- **插件层**：edu-rag（Context Engine）负责课程知识注入；student-profile（Memory Provider）负责画像维护
- **技能层**：5 个声明式教学技能（SKILL.md），定义角色身份、行为规则、工作流程
- **编排层**：Kanban 看板（多 Profile 协作工作流）+ Cron 调度器（5 个定时任务）
- **数据层**：SQLite FTS5（对话/记忆）+ JSON File（画像持久化）+ 知识库 JSON（14 条预置数据）
补充：
Cron 调度器
就是定时自动执行任务的系统，类似 Linux crontab。5 个定时任务的节奏：

任务	cron 表达式	时机	技能	输出
每日学习异常巡检	30 8 * * *	每天 8:30	teacher-assistant	异常学生汇总表
每周学情周报	0 17 * * 1	周一 17:00	teacher-assistant	各班教学周报
每月家长报告	0 10 1 * *	每月 1 号 10:00	parent-insight + teacher-assistant	每位学生月度成长报告
竞品周报	0 9 * * 1	周一 9:00	web+search	赛道动态+机会点+风险预警
论文追踪	0 14 * * 3	周三 14:00	web+search	arXiv 论文摘要+可借鉴点
### Q7: 为什么选择 Hermes Agent 框架而不是 LangChain/AutoGen/CrewAI？

1. **Hermes 是完整 Agent 应用而非组件库**：LangChain 给你一堆零件自己拼；Hermes 提供开箱即用的对话循环、工具编排、记忆系统、上下文压缩、消息网关
2. **插件体系设计优良**：Context Engine、Memory Provider、Model Provider 都有标准 ABC，只需实现接口即可注入
3. **内置闭环学习能力**：技能自创建/自改进、Curator 系统自动管理技能生命周期
4. **多平台消息网关现成**：Telegram、Discord、Slack、WhatsApp、企业微信等 20+ 平台已集成

核心思路——框架负责通用能力，我做教育领域的差异化。

### Q8: Hermes 的 ContextEngine 和 MemoryProvider 有什么区别？

| 维度 | ContextEngine | MemoryProvider |
|------|-------------|----------------|
| **管理对象** | 当前对话的上下文窗口 | 跨会话的持久化记忆 |
| **核心方法** | should_compress() / compress() | sync_turn() / prefetch() / system_prompt_block() |
| **触发时机** | 每次 LLM 调用前后 | 每轮对话结束后 / 每轮对话开始前 |
| **本项目的使用** | edu-rag — 检测教育查询并注入课程知识 | student-profile — 更新六维画像标签 |
| **典型问题** | "超长对话怎么压缩不丢信息" | "怎么从对话中提取持久化的用户特征" |

### Q9: 插件是怎么被 Hermes 发现和加载的？

Hermes 的插件发现机制在启动时扫描 `plugins/` 目录（可通过配置指定路径），找到同时包含 `plugin.yaml` 和 `__init__.py` 的子目录。对每个匹配到的插件：

1. 动态 `importlib.import_module()` 加载包的 `__init__.py`
2. 调用包内的 `register(ctx)` 函数，ctx 提供 `register_context_engine()`、`register_memory_provider()`、`register_model_provider()` 等注册方法
3. 插件实现对应的 ABC 子类并注册到 ctx
4. Hermes 在所有会话生命周期钩子中自动调用已注册的插件

### Q10: AIAgent 的对话循环是怎样的？

```
用户消息 → pre_llm_call hooks（edu-rag 注入知识 + student-profile 注入画像）
    → 构建 system prompt（基础前缀 + 画像摘要 + RAG 上下文 + 教学策略）
    → LLM 调用
    → 解析响应（可能包含工具调用）
    → 工具执行循环（最多 90 轮迭代）
    → post_llm_call hooks（student-profile.sync_turn() 更新画像）
    → 返回最终回答
```

用户可随时通过 Ctrl+C 或发送新消息中断当前执行。

### Q11: Hermes 的 Profile 隔离是怎么工作的？

每个 Profile 有独立的 `HERMES_HOME` 目录：
- 独立的 config.yaml 和 .env（API key 隔离）
- 独立的 SQLite 数据库（会话/记忆隔离）
- 独立的 skills/ 目录
- 独立的日志文件

在 edu agent 中：
- `~/.hermes/profiles/teacher` — 教师工作区，有管理类技能
- `~/.hermes/profiles/edu-worker` — AI Worker 工作区，有执行类技能
- `~/.hermes/profiles/edu-monitor` — 监控 Worker 工作区

学生数据通过 `student-profiles/` 目录下的 JSON 文件隔离，不同学生之间数据完全不互通。

### Q12: Hermes 原生的上下文压缩机制是怎样的？

Hermes 的 ContextCompressor 实现了一套成熟的五阶段压缩算法（[agent/context_compressor.py:346](agent/context_compressor.py#L346)）：

**阶段 1 — 裁剪旧工具结果（免费，无 LLM 调用）**
先把历史中已经失效的 tool_result 消息清理掉。因为 tool_result 通常体量大（文件内容、搜索结果等），且在后续对话中不再需要引用。这一步不消耗任何 API 调用。

**阶段 2 — 保护头部 + 按 token 预算确定尾部**
- 头部保护：保留 system prompt + 前几轮交换（共 3 条），这是 Agent 的身份和行为基础
- 尾部保护：**不是固定消息条数**，而是用约 20K tokens 的预算从后往前找切割点。这意味着上下文窗口大的模型（200K）相比小模型（32K）能保留更多近期对话

**阶段 3 — 调用 LLM 生成结构化摘要**
中间被压缩的部分不是简单丢弃，而是构造一个结构化的摘要 prompt 发给 LLM，要求模型提炼：
- 当前活跃的任务和目标
- 已完成的步骤和关键决策
- 文件修改记录
- 未完成的事项

**阶段 4 — 迭代更新摘要**
第二次压缩时，不会重新总结全部历史，而是找到上次的摘要消息，只对**新增的中间部分**做增量更新。这避免了重复工作，且摘要越来越精炼。

**阶段 5 — 清理孤儿工具调用**
压缩后可能出现 tool_call 消息找不到对应 tool_result 的情况（被压缩掉了），ContextCompressor 的 `_sanitize_tool_pairs()` 会清除这些不配对的条目，防止 API 报错。
具体，压缩会打乱工具调用→工具返回的成对结构，导致API报错。_sanitize_tool_pairs() 要么删掉多余的那个，要么补上缺失的那个，让对话历史在形式上符合API的配对要求。
**除此之外的工程细节**：

| 机制 | 说明 |
|------|------|
| **角色交替处理** | 插入摘要时智能选择 role（assistant 或 user），避免出现连续两个同 role 消息导致 API 拒绝 |
| **摘要失败降级** | LLM 摘要失败时自动插入静态 fallback marker，告知模型"中间内容已丢失，请基于当前状态继续"，而非静默丢弃 |
| **防抖动** | 追踪 `_ineffective_compression_count`，若连续压缩节省不到 10% token 则跳过，避免无限压缩循环 |
| **主题聚焦** | 支持 `/compress <focus_topic>` 引导压缩方向，优先保留与特定主题相关的上下文 |
| **END OF CONTEXT SUMMARY 分隔符** | 摘要结尾插入明确的分隔标记，防止弱模型把历史摘要当作新的用户指令重新执行 |

**edu-rag 的压缩策略**：edu-rag 作为 ContextEngine 插件，在 `update_model()` 时创建一个内部 ContextCompressor 实例，将所有压缩相关方法（`compress()`、`should_compress()`、`update_from_response()`、`should_compress_preflight()`）**全权委托给原生压缩器**。edu-rag 自身只负责 RAG 知识注入和 `edu_search` 工具，不重新发明压缩轮子。

### Q13: 系统如何保证跨平台（企微/微信/CLI）体验一致？

所有平台都通过 Hermes Gateway 接入同一个 Agent Core。Gateway 做协议适配（Telegram Bot API、企业微信回调、微信 XML 等），核心对话逻辑完全复用 `run_agent.py` 的 AIAgent 类。平台间甚至支持对话连续性——在 CLI 上开始的对话可以在 Telegram 上继续。

---

## 三、RAG 知识库 — Edu RAG 2.0 架构（Q14-Q22）

> 以下为重构后的 RAG 架构方案。当前 v1 使用 JSON + 关键词匹配 + MiniLM，v2 升级为六层 Agentic RAG Pipeline。

### Q14: 为什么需要重构 RAG？当前 v1 有哪些瓶颈？

| 瓶颈 | v1 现状 | 影响 |
|------|---------|------|
| 检索质量 | `_compute_relevance()` 纯关键词字符串碰撞，无语义理解 | 学生问"那个一直转的方块"搜不到"循环"相关内容 |
| 硬编码触发 | `_is_edu_query()` 维护 38 个硬编码触发词 | 无法覆盖长尾查询，"帮我看看为啥不动"可能漏触发 |
| 无重排序 | 三路结果简单加权相加 | 第 1 名和第 5 名可能都是"循环基础"，缺少多样性 |
| 无查询改写 | 学生口语化查询直接搜索 | "怎么让游戏变好玩"这种模糊查询召回极差 |
| 存储简陋 | JSON 文件，单机无并发，无量化 | 14 条 OK，14 万条不可用 |
| 无评估 | 无法量化检索质量 | 不知道改代码后是变好还是变坏 |

### Q15: v2 整体架构是怎样的？

六层 Agentic RAG Pipeline：

```
Layer 0: Data Ingestion    → 语义分块 + 多表示索引 + LLM 自动元数据提取
Layer 1: Embedding & Store → BGE-M3 (Qdrant) + BM25 + Neo4j 知识图谱
Layer 2: Query Processing  → 查询分类 → LLM改写 → HyDE → 多跳分解
Layer 3: Hybrid Retrieval  → 四路召回 + RRF 融合 + 学生画像路由
Layer 4: Re-ranking        → Cross-encoder 精排 + MMR 多样性去重 + 个性化
Layer 5: Context Assembly  → 自适应格式化 + 引文溯源 + 追问生成
Layer 6: Evaluation        → Ragas 离线评估 + 在线反馈闭环
```

### Q16: 每层的具体技术选型和设计？

**Layer 0 — 数据摄入**

- **语义分块**：替代固定长度切分，用 LLM 识别文档的自然语义边界，每个 chunk 附加上下文前缀（参考 Anthropic Contextual Retrieval："`{文档标题} > {章节路径}\n{chunk 内容}`"）
- **多表示索引**：每个 chunk 存储三种表示 — 原始内容（直接检索）、LLM 摘要（语义匹配）、假设问题（Query-Document 对齐，如"Python 怎么用 for 循环打印数字？"）
- **LLM 自动元数据提取**：入库时由 LLM 自动标注 category / grade_level / difficulty / knowledge_points / prerequisites，取代人工标注

**Layer 1 — 嵌入与多索引存储**

| 组件 | 选型 | 理由 |
|------|------|------|
| 向量数据库 | **Qdrant** | 单二进制部署 + 标量量化(f32→uint8, 内存-75%) + HNSW + payload filtering，适合 K12 十万级数据 |
| 嵌入模型 | **BGE-M3** (BAAI) | 单模型同时支持 Dense(1024d) + Sparse(lexical) + ColBERT(多向量)，MTEB 中文榜单 Top3 |
| 重排序 | **BGE-Reranker-v2-m3** | Cross-encoder 精排，多语言，与 BGE-M3 配套生态 |
| 知识图谱 | **Neo4j 5.x** | Cypher 查询 + 图算法(PageRank/社区发现)，建模知识点前置依赖 |
| 缓存 | **Redis** | 高频查询 embedding 缓存，命中率 > 60% |

Qdrant vs 其他方案：
- ChromaDB：单机嵌入式，生产并发弱，无内置量化
- Pinecone：闭源、昂贵、数据出境风险
- Milvus：功能强但依赖 etcd + MinIO + Pulsar，K12 场景运维过重
- ElasticSearch：非向量原生，HNSW 实现不如 Qdrant

**Layer 2 — 查询理解与改写**

四步处理链：

1. **查询分类**（轻量级分类器 → LLM few-shot）：
   - `concept_explanation`（"什么是循环"）→ 知识库 + 图谱概念展开
   - `debugging`（"我的贪吃蛇撞墙不动了"）→ 错误模式匹配 + 知识点检索
   - `project_help`（"怎么做一个计算器"）→ 项目模板匹配 + 多步分解
   - `exercise_request`（"出几道 Python 列表题"）→ 练习库 + 画像薄弱点

2. **LLM 查询改写**（复用 Hermes 现有 LLM，~200 tokens/次）：
   ```
   学生输入: "那个...就是那个一直转的方块怎么搞"
   改写输出: "Scratch 重复执行循环 使用方法 教学"
   ```

3. **HyDE**（Hypothetical Document Embeddings，假设文档嵌入）：
   ```
   学生: "怎么让我的游戏变好玩"
   LLM 生成假设答案: "游戏变好玩的方法包括: 添加音效和背景音乐、设计多个关卡、
     增加得分系统、添加不同难度的敌人、制作排行榜、增加道具系统..."
   → 用这段精炼假设答案做向量检索 → 匹配到相关课程内容
   ```
   K12 场景特别有效：学生表达模糊 + 课程文档正式，HyDE 用 LLM 生成的"假文档"桥接 semantic gap。成本仅 200 tokens/query。

4. **多跳分解**：复杂问题拆子问题链
   ```
   "怎么在贪吃蛇里加排行榜"
   → Q1: "贪吃蛇如何存储分数"（变量/数据结构）
   → Q2: "如何保存多局最高分"（文件读写/持久化）
   → Q3: "如何在屏幕上显示排行榜"（列表显示/排序/UI）
   ```

**Layer 3 — 混合多路检索**

四路召回 → RRF 融合：

| 路径 | 技术 | 权重 | 场景 |
|------|------|------|------|
| Dense Vector | BGE-M3 → Qdrant HNSW | high | 语义相近的自然语言查询 |
| Sparse Lexical | BGE-M3 sparse / BM25 | medium | 术语精确匹配（"range 函数"） |
| Knowledge Graph | Neo4j Cypher 遍历前置/关联知识点 | high | 概念展开 / "接下来学什么" |
| Error Pattern | 专用错误模式索引 | boost | debugging 类型查询 |

**RRF（Reciprocal Rank Fusion）替代线性加权**：

```
RRF_score(d) = Σ 1 / (k + rank_i(d))   # k 取 60

为什么不用线性加权？
线性加权: 向量相似度 0.9 vs BM25 得分 5.2 → 分数不可比
RRF: 只看排名 → 天然跨源可比 → 对 TOP-K 边缘抖动不敏感
```

**学生画像路由**：根据 student_profile 动态调整 grade_level/difficulty 过滤 → 薄弱点提权 → 学习风格匹配文档类型。

**Layer 4 — 重排序与个性化**

- **召回-精排两阶段**：Top-20 粗排 → BGE-Reranker-v2-m3 Cross-encoder → Top-5 精排（延迟 50-100ms GPU / 200-400ms CPU）
- **MMR 多样性去重**：`argmax [λ × relevance(d) - (1-λ) × max_similarity(d, selected)]`，防止 5 条全返回"循环基础"
- **个性化排序**：薄弱知识点 +0.2 权重、难度偏离 > 2 降权、兴趣偏好 +0.1 权重

**Layer 5 — 上下文组装与引文**

按查询类型的自适应格式化模板 + 每个检索结果附带来源标记 `[1][2]`，LLM 回答时引用溯源。

**Layer 6 — 评估与反馈闭环**

- 离线：Ragas 框架（Context Precision / Recall / Faithfulness / Answer Relevancy），50 条标注查询
- 在线：👍/👎 显式反馈 → 练习完成率 → 追问次数（检索越差追问越多）
- 持续改进：正负样本 → 微调 BGE-M3 → 用户模式更新图谱边权重 → 新错误模式自动入库

### Q17: 知识图谱在编程教育场景有什么独特价值？

编程知识点之间有严格的**前置依赖关系**，这是其他领域 RAG 没有的特点：

```
不会变量 → 不可能学会列表
不会循环 → 不可能学会遍历
不会条件判断 → 不可能学会游戏逻辑
```

Neo4j 建模：
```
Node: KnowledgePoint {name, category, difficulty}
Edge: PREREQUISITE_OF、RELATED_TO、SUBTOPIC_OF、EXTENDS
```

三个核心应用：
1. **"接下来学什么"** → 图遍历当前节点 out-degree，返回后继知识点推荐路径
2. **"为什么卡住了"** → 图反向追溯 in-degree，检查前置知识是否掌握（画像中置信度低的前置标签）
3. **"应该先补什么"** → PageRank 计算关键路径节点，优先补充基础薄弱点

### Q18: 为什么选 BGE-M3 而不是其他嵌入模型？

BGE-M3 的独特优势：

| 对比 | BGE-M3 | text-embedding-3 (OpenAI) | mGTE (Alibaba) | Jina v3 |
|------|--------|--------------------------|----------------|---------|
| Dense | 1024d ✅ | 256-3072d ✅ | 768d ✅ | 1024d ✅ |
| Sparse (lexical) | ✅ 原生 | ❌ 需外挂 BM25 | ❌ | ❌ |
| ColBERT (多向量) | ✅ 原生 | ❌ | ❌ | ❌ (Jina v4) |
| 多语言 | ✅ 100+ 语言 | ✅ | ✅ | ✅ |
| 开源 | ✅ 完全开源 | ❌ API only | ✅ | ✅ |
| MTEB 中文排名 | Top 3 | N/A (no eval) | Top 5 | Top 10 |
| 配套 Reranker | ✅ BGE-Reranker-v2-m3 | ❌ 需 Cohere API | ❌ | ✅ (jina-reranker) |

**一个模型覆盖三种检索模式**是选型核心：Dense 做语义召回、Sparse 做术语精确匹配、ColBERT 做细粒度 Token 交互。免去维护多个模型的工程复杂度，BAAI 生态完整。

### Q19: HyDE 在 K12 场景为什么特别有效？

K12 学生编程教育场景的独特挑战：**学生表达能力弱，课程文档用词正式**。

```
学生: "怎么让我的游戏变好玩" (模糊，口语)
课程文档: "通过添加音效反馈、多关卡设计、计分系统和难度曲线提升游戏体验" (学术化)
```

直接检索 → embedding 分布无交集 → 召回失败。

HyDE 的核心思路：**让 LLM 先生成一个假设答案，用这个精炼答案去检索**。LLM 生成的假设答案用词规范、内容丰富、与课程文档处于同一语义空间，大幅提升召回质量。

成本极低：约 200 tokens/query，在 Hermes 环境复用现有 LLM，零额外开销。不需要训练、不需要额外模型——本质上是用 Prompt Engineering 解决 semantic gap。

### Q20: 性能优化策略有哪些？

| 优化 | 方案 | 收益 |
|------|------|------|
| 向量量化 | Qdrant scalar quantization (f32→uint8) | 内存 -75%，速度 +2x，精度损失 < 1% |
| 查询缓存 | Redis 缓存高频查询 embedding + 结果 | 高频命中率 > 60% |
| 异步流水线 | 查询分类/改写/检索/重排全链路 asyncio | 端到端延迟 -40% |
| 批量处理 | teacher-assistant 50 学生批量 → batch embed | < 3s 完成整班 |
| 分层检索 | 先 payload 过滤(category/grade) 再向量检索 | 候选集缩小 70% |

### Q21: 新旧架构的指标对比预期？

| 指标 | v1 (当前) | v2 (目标) |
|------|----------|----------|
| Recall@5 | ~0.45 (关键词匹配，无语义) | ~0.85 (HyDE + BGE-M3 + RRF) |
| MRR | ~0.40 | ~0.82 |
| 延迟 (P50) | ~50ms (JSON 遍历) | ~120ms (Qdrant HNSW + reranker) |
| 查询覆盖 | 38 个触发词白名单 | 全量（LLM 改写 + 分类路由） |
| 多语言 | 中英文混合 MiniLM | BGE-M3 100+ 语言原生 |
| 多样性 | 无去重（5 条可能是同一篇） | MMR 去重保证覆盖度 |
| 可观测性 | 无指标 | Ragas 四维评估 + 在线信号 |
| 规模上限 | ~1K 条（JSON 遍历线性退化） | 100K+（Qdrant HNSW 对数复杂度） |

### Q22: 与 Hermes 的集成方式？

保持现有插件架构不变，替换 `EduRAGContextEngine` 实现：

```
plugins/context_engine/edu-rag-2/
  __init__.py          # EduRAGv2ContextEngine (实现 ContextEngine ABC)
  pipeline.py          # RAG Pipeline 编排器
  chunker.py           # 语义分块
  embeddings.py        # BGE-M3 嵌入封装
  qdrant_store.py      # Qdrant 客户端封装
  neo4j_store.py       # 知识图谱操作
  query_processor.py   # 查询分类 + 改写 + HyDE + 多跳
  retriever.py         # 四路检索 + RRF 融合
  reranker.py          # Cross-encoder 精排 + MMR
  personalizer.py      # 画像驱动的个性化
  evaluator.py         # Ragas 评估
```

对外工具接口不变：`edu_search` / `edu_knowledge_points` / `edu_stats` schema 保持兼容。压缩逻辑仍委托 Hermes 原生 `ContextCompressor`（五阶段算法），edu-rag-2 仅负责 RAG 注入。

---

## 四、学生画像系统（Q23-Q28）

### Q23: 学生画像有哪些维度？为什么是六个？

1. **学习风格**（视觉型/动手型/听觉型）——决定"怎么教"
2. **知识掌握**（按知识点粒度追踪）——决定"教什么"
3. **进度阶段**（入门/基础/进阶/竞赛）——决定"教到什么深度"
4. **兴趣偏好**（游戏/动画/故事/算法/工具）——决定"用什么主题教"
5. **学习习惯**（每日/周末/碎片/不定期）——决定"什么节奏教"
6. **互动特征**（主动提问/被动接受/同伴互助/自学探索）——决定"用什么语气教"

维度的设计原则：太多则画像模糊（每个标签置信度分散），太少则不够个性化。六个维度刚好覆盖"教什么、怎么教、什么时候教"三个核心教学决策面，每个维度 3-5 个标签，总计约 30 个标签。

### Q24: 画像数据从哪里来？

**全部来自学生在 Agent 中的对话记录**。不依赖外部数据源、不依赖教师手动标注。每轮对话结束后，`TagEngine.analyze_turn()` 分析学生消息文本：

- 学习风格：关键词匹配（"看看"→视觉型，"试试"→动手型，"讲讲"→听觉型）
- 知识掌握：提取知识点 + 正负信号检测（"懂了"→正向，"报错了"→负向）
- 兴趣偏好：项目类型词匹配（"游戏"→游戏开发，"动画"→动画制作）
- 进度阶段：话题关键词匹配（"什么是循环"→基础学习，"算法优化"→进阶提升）
- 互动特征：交互模式匹配（"让我试"→自学探索，"好的"→被动接受）

### Q25: TagEngine 的置信度是怎么计算的？

使用**指数移动平均（EMA）**：

```
new_confidence = old_confidence × (1 - α) + signal × α
```

其中 α = 0.3，signal 为单次检测到的增量（正信号 +0.15~0.2，负信号 -0.1，中性 +0.05）。

效果：
- 单次对话不会让标签剧烈跳动（EMA 平滑了噪声）
- 多轮对话中一致的模式会逐渐推高置信度（如：连续 10 次表现出"视觉偏好"，置信度趋近 1.0）
- 偶尔的不一致行为会被平均掉
- 每个标签有 `evidence_count` 记录证据条数，evidence_count < 2 的标签不纳入薄弱点判断

### Q26: TagEngine 的规则模式 vs LLM 模式有什么区别？

**规则模式**（当前使用）：
- 30+ 正则规则覆盖 6 个维度的特征提取
- 零延迟、零成本、离线可用
- 基础场景覆盖好（学习风格、兴趣偏好）
- 弱点：无法处理反讽（"我懂了"其实没懂）、无法理解复杂语义

**LLM 模式**（设计预留）：
- 调用轻量模型（如 Haiku）深度分析每轮对话
- 更准确区分心流状态（沮丧 vs 挑战）、反讽识别、情感细腻度
- 成本略高但画像质量显著提升
- 两种模式可以混合运行：规则做快速更新，LLM 做定期的深度校准

### Q27: 学生画像如何影响教学回答？

每轮对话前，`StudentProfileProvider.prefetch()` 返回画像摘要，注入 system prompt。LLM 据此调整教学策略：

```
[system prompt 片段]
## 学生画像 (ID: zhangsan-301)
- 学习风格: 视觉型
- 进度阶段: 基础学习
- 兴趣偏好: 游戏开发
- 互动特征: 动手型

## 教学策略（视觉型学习者）
- 多用图表、Scratch 积木截图、代码注释中的示意图
- 用颜色区分不同概念
```

同一个问题"怎么用 Scratch 做循环"会有不同的回答方式——视觉型学生得到流程图+积木截图描述，动手型学生被引导先操作再讲解，听觉型学生得到对话式问答讲解。

### Q28: 如果学生画像判断错了怎么办？

1. **标签是置信度的而非二元的**。不存在"你就是视觉型"，只有"当前 67% 置信度认为你是视觉型"
2. **画像持续更新**。随着新数据积累，错误的标签会自然衰减（EMA 机制 + 新证据方向不同）
3. **教师可手动修正**。看板提供画像标签的管理界面
4. **证据可追溯**。每个标签都有 `evidence_count` 和 `last_updated`，可以回溯为什么系统得出这个结论

---

## 五、技能系统（Q29-Q34）

### Q29: 五个教学技能分别是什么？如何分工？

| 技能 | 中文名称 | 目标角色 | 核心职责 |
|------|---------|---------|---------|
| **student-tutor** | AI 辅导老师 | 学生 | 根据画像适配教学方式，用 edu_search 检索课程知识，引导式辅导 |
| **teacher-assistant** | AI 教学助手 | 教师 | 班级学情分析、个性化练习批量生成、教学复盘 |
| **parent-insight** | 家长洞察报告 | 家长 | 将技术数据翻译为家长语言，生成学习报告和亲子互动建议 |
| **code-reviewer** | AI 代码评审 | 学生/教师 | 4 步评审框架（亮点→功能检查→改进→进阶），按年龄调整语言 |
| **project-guide** | 项目引导师 | 学生 | 5 阶段脚手架式项目引导（想法→拆解→实现→测试→展示） |

student-tutor（AI 辅导老师）用到的工具：
- 使用 `student_profile_view` 了解学生的画像
- 使用 `edu_search(query="学生的问题")` 检索课程内容
- 使用 `student_weak_points` 了解薄弱点

### Q30+: 各教育技能是怎么触发的？它们调用了什么工具？

**触发机制（4 层路由）**：

| 层级 | 机制 | 说明 |
|------|------|------|
| **L1 — LLM 自主选择**（主要方式） | system prompt 注入技能列表 → LLM 判断用户意图 → 调用 `skill_view("技能名")` 加载 | [prompt_builder.py](agent/prompt_builder.py#L1183) 将所有已安装技能的名称+描述渲染进 system prompt，LLM 根据对话内容自行决定加载哪个技能 |
| **L2 — 关键词触发** | RAG 插件检测用户消息关键词 → 自动注入课程知识 | [edu-rag](plugins/context_engine/edu-rag/__init__.py#L274) 内置 38 个触发词（scratch、python、怎么做、报错、bug 等），匹配后执行三路检索并注入 |
| **L3 — 斜杠命令** | 用户显式输入 `/skill-name` | [skill_commands.py](agent/skill_commands.py) 解析斜杠命令，直接加载对应技能 |
| **L4 — 编排触发** | Kanban 看板 + Cron 定时任务 | [edu-board-config.yaml](kanban/edu-board-config.yaml) 按 Profile 路由技能；[edu-jobs.yaml](cron/edu-jobs.yaml) 按定时规则指定技能 |

**各技能的工具调用详情**：

| 技能 | edu_search | student_profile_view | student_weak_points | session_search | 其他 |
|------|-----------|---------------------|--------------------|----------------|------|
| **student-tutor** | ✅ 检索课程内容 | ✅ 了解学生画像 | ✅ 找薄弱点 | ✅ 搜索历史会话 | — |
| **teacher-assistant** | ✅ 检索课程内容 | ✅ 了解班级画像 | ✅ 找薄弱点 | — | 文件读写、搜索、委派 |
| **parent-insight** | — | ✅ 查看孩子画像 | — | — | 报告生成 |
| **code-reviewer** | 可选 | ✅ 了解学生水平 | — | — | 4 步评审框架 |
| **project-guide** | ✅ 检索参考 | ✅ 了解基础 | ✅ 找薄弱点 | — | 5 阶段脚手架引导 |

**工具来源**：

| 工具 | 注册位置 | 所属模块 |
|------|---------|---------|
| `skill_view` / `skills_list` | [skills_tool.py](tools/skills_tool.py#L1490) | Hermes 技能系统 |
| `edu_search` / `edu_knowledge_points` / `edu_stats` | [edu-rag/\_\_init\_\_.py](plugins/context_engine/edu-rag/__init__.py#L283) | edu-rag 插件（ContextEngine） |
| `student_profile_view` / `student_weak_points` | [student-profile/\_\_init\_\_.py](plugins/memory/student-profile/__init__.py#L147) | student-profile 插件（MemoryProvider） |
| `session_search` | Hermes 内置 | FTS5 全文搜索 |

**完整链路示例**（学生问"怎么做贪吃蛇"）：

```
用户消息 "怎么做贪吃蛇"
  → L2 关键词触发：edu-rag 匹配"贪吃蛇"+"怎么做"，三路检索注入知识
  → L1 LLM 自主选择：判断为辅导场景，调用 skill_view("student-tutor")
  → student-tutor 技能加载后：
      → 调用 student_profile_view(dimension="all") 了解学生画像
      → 调用 edu_search(query="贪吃蛇项目", category="python") 检索课程
      → 调用 student_weak_points(threshold=0.3) 了解薄弱点
      → 结合画像+知识+薄弱点 → 生成个性化回答
  → 回答后：student-profile.sync_turn() 更新画像标签
```

### Q30: SKILL.md 里具体定义了什么？和写一个 Prompt 有什么区别？

每个 SKILL.md 定义三个层次：

1. **身份定义**（Who）：角色定位、服务对象、核心原则
2. **行为规则**（How）：什么场景用什么工具、怎么响应、什么不能说、输出格式要求
3. **工作流程**（What）：具体任务的步骤拆解

和普通 Prompt 的核心区别：

| 维度 | Prompt 模板 | SKILL.md |
|------|-----------|----------|
| **生命周期** | 手动管理，散落各处 | Curator 系统自动追踪使用频率，长期不用自动归档 |
| **工具绑定** | 需要手动指定 | 声明式绑定，技能内可直接调用工具 |
| **版本管理** | 无 | 含 version、author、metadata |
| **发现机制** | 靠记忆 | Hermes 自动扫描 skills/ 目录并加载 |
| **组合能力** | 单打独斗 | 多技能可组合（parent-report 任务同时启用 parent-insight + teacher-assistant） |

**版本管理的具体体现**（以 student-tutor 的 SKILL.md 头部为例）：

```yaml
---
name: student-tutor
description: "编程猫 AI 辅导老师"
version: 1.0.0
author: Hermes Edu Agent
license: MIT
platforms: [linux, macos, windows]
metadata:
  hermes:
    tags: [education, tutoring, scratch, python, ai, personalized]
    category: education
    related_skills: [code-reviewer, project-guide]
    config:
      STUDENT_LEVEL:
        description: "学生当前学段（primary/junior/senior）"
        prompt: "Student Grade Level"
---
```

普通 Prompt 只是一段自然语言，没有结构化元数据；SKILL.md 有 `version`（可追踪迭代历史）、`author`（归属清晰）、`metadata.tags`（Curator 按标签分类和搜索）、`metadata.related_skills`（技能间关联关系可被调度器利用）。这些结构化字段让技能可以**被系统管理而非被人脑记忆**——Curator 按 category 归档、按 version 判断是否需要更新、按 tags 做技能检索匹配。

### Q31: 为什么把"AI 老师"拆成 5 个技能而不是一个？

1. **语言风格完全不同**：对小学生"你做得太棒了！那个克隆体的创意太酷了"，对家长"孩子本月在游戏开发方向展现了明显的兴趣，完成了 3 个 Scratch 项目"
2. **工具需求不同**：辅导需要 edu_search、画像查询；管理需要文件读写、搜索、委派
3. **精准度和可维护性**：一个大 Prompt 什么都要考虑，指令冲突概率高。拆开后每个技能职责单一，修改一个不影响其他
4. **Hermes Curator 可按技能粒度管理**：如果 student-tutor 效果不好，可以单独迭代这个技能

### Q32: code-reviewer 的 4 步评审框架怎么设计的？

1. **亮点发现**（至少 2 个）——先肯定。具体，不可笼统。"你用克隆体实现敌人的方式很有创意"对，"代码写得不错"错
2. **功能检查**——程序是否实现了预期？有 bug 吗？边界条件？
3. **可改进之处**（最多 3 个）——按优先级排序，每个附带"问题是什么 → 为什么值得改进 → 改进方向"。**不直接给完整代码**
4. **进阶挑战**——"如果你觉得太简单了..."的延伸建议

这个框架的设计原理：先建立信心 → 客观检查 → 增量改进（不要信息过载） → 保持挑战感。

### Q33: project-guide 的 5 阶段脚手架是怎么做的？

1. **想法定义**：帮学生明确到底要做什么，画出来或写下来
2. **拆解规划**：把大项目拆成 3-5 个可执行的小步骤
3. **逐步实现**：引导学生逐步写代码，每步完成后验证
4. **测试修复**：教学生如何自己测试（最小可行测试）
5. **展示反思**：总结学到了什么，有什么可以改进的

五个阶段的教育学原理是**有支架的自主学习**（Scaffolded Self-Regulated Learning）——初期给更多指导（阶段 1-2），随着学生能力提升逐渐放手（阶段 4-5）。

### Q34: 技能的效果怎么衡量、怎么迭代？

当前通过 Hermes Curator 系统追踪：
- 技能调用频率（热门技能 vs 冷门技能）
- 使用的工具和成功率

迭代方向：
1. **A/B 对比**：同一场景下两个版本的技能，对比学生理解度（追问确认的正确率）
2. **画像数据反馈**：使用 code-reviewer 后，学生的薄弱知识点置信度是否提升（说明指导有效）
3. **教师审核率**：看板 review 列中教师"通过"vs"打回"的比例

---

## 六、B 端管理与自动化（Q35-Q39）

### Q35: B 端教学管理看板怎么运作的？

工具链：
```
教师创建任务（CLI 或企微 /kanban create）
  → 进入 backlog 列
    → Dispatcher（每 30 秒轮询）

  → 发现新任务 → 自动创建 AI Worker Profile
    → Worker 以独立会话 + 独立工具集执行任务
      → 执行完毕 → 结果写入 review 列
        → 推送通知给教师
          → 教师审核通过 → done
          → 教师打回 → backlog（附修改意见）
```

支持的任务模板：学情分析、个性化练习生成、教学周报、家长报告、学生预警。

### Q36: Dispatcher 怎么保证任务不丢失、不重复执行？

1. **轮询间隔 30 秒**：backlog → in_progress 状态变更使用原子操作
2. **任务心跳**：Worker 每 60 秒更新心跳时间戳
3. **过期回收**（reclaim）：10 分钟无心跳的 in_progress 任务自动回收到 backlog，重新分配
4. **连续失败封锁**：同一任务连续失败 5 次自动封锁，需要人工介入
5. **最大并发 3 个**：防止同时太多 Worker 争抢 API rate limit

### Q37: 四个学习预警规则是什么？

1. **连续正确率下降**（高紧急度）：连续 3 周正确率 trend 向下 → 触发 student-alert 任务
2. **超过 3 天未登录**（中）：last_active_days > 3 → 可能流失风险
3. **高频负面情绪**（中）：本周对话中 negative_signal_ratio > 0.4 且轮次 > 10 → 挫败感积累
4. **单一知识点停留过久**（低）：time_on_topic > expected_time × 2 → 学习节奏问题

满足条件时 Monitor Worker 自动创建高优先级预警任务，推送到教师企微。

### Q38: 五个 Cron 定时任务分别做什么？

| 任务 | 频率 | 时机 | 输出 |
|------|------|------|------|
| 每日学习异常巡检 | 每天 8:30 | 课前准备 | 异常学生汇总表（按紧急度排序） |
| 每周学情周报 | 周一 17:00 | 周末总结 | 各班教学周报（内容回顾+正确率+Top3+需关注学生） |
| 每月家长报告 | 每月 1 号 | 月初汇报 | 每位学生月度成长报告（家长语言，300 字内） |
| 竞品周报 | 周一 9:00 | 周一早会 | 赛道动态+竞品对比+机会点+风险预警 |
| 论文追踪 | 周三 14:00 | 周中研究 | arXiv 教育 AI 论文摘要+相关性评级+可借鉴点 |

Cron 任务全部通过企微投递，支持脱机无人值守运行，错过 2 小时内可追赶。

### Q39: 竞品分析的框架是什么？

**扫描范围**（4 个层次）：
- 直接竞品：核桃编程、小码王、傲梦编程、VIPCODE
- 平台竞品：学而思编程、猿编程、有道小图灵
- 国际参考：Scratch Foundation、Code.org、Tynker、Khan Academy CS
- AI 趋势：大模型在 K12 编程教育中的新应用

**分析维度**（5 个）：产品功能更新、定价/商业模式变化、用户反馈/评分变化、AI 功能亮点、融资/合作动态

**输出结构**：本周关键动态摘要（3-5 条）→ 与编程猫的对比分析 → 机会点识别 → 风险预警

不是简单的关键词聚合，而是经过 Claude 模型的多维度结构化分析。

---

## 七、数据与安全（Q40-Q42）

### Q40: 学生数据隐私怎么处理？

1. **Profile 级数据隔离**：每个学生一个独立 JSON 文件，按 student_id 索引
2. **三端数据分目录**：teacher/ai-worker/ai-monitor 各有独立 HERMES_HOME
3. **家长报告信息边界**：只给该学生的数据，不透露班级排名或其他学生信息
4. **Cron 任务 skip_memory=true**：定时任务不写入用户记忆，防止污染个人画像
5. **无云上传**：所有数据本地存储，不依赖第三方云服务

### Q41: Hermes 原生的跨会话记忆机制是怎样的？

Hermes Agent 有三层记忆架构（源码 `agent/memory_manager.py` + `tools/memory_tool.py` + `tools/session_search_tool.py`）：

**Layer 1 — 文件记忆（MEMORY.md + USER.md）**
- `memory` 工具：Agent 主动写入持久化事实（用户偏好、环境配置、项目约定）
- 冻结快照模式：会话开始时加载快照注入 system prompt，会话期间写入落盘但不刷新快照（保护 prefix cache）
- 条目用 § 分隔，2,200 字符上限（MEMORY.md）、1,375 字符上限（USER.md）
- 详见 Q52

**Layer 2 — 会话原文搜索（session_search + FTS5）**
- 所有历史会话的所有消息（content + tool_name + tool_calls）存入 SQLite `messages` 表
- FTS5 虚拟表自动建全文索引，TIGGER 在 INSERT/UPDATE/DELETE 时自动同步
- Agent 调用 `session_search(query="循环")` → FTS5 MATCH 查询 → 按 session 分组 → 辅助 LLM 摘要 → 返回摘要
- 详见 Q52

**Layer 3 — 外部 Memory Provider（可选插件）**
- MemoryProvider ABC：system_prompt_block() / prefetch() / sync_turn() / get_tool_schemas()
- 最多激活一个外部 provider（`memory_manager.py:213` 强制限制，防止工具 schema 膨胀）
- edu agent 的 student-profile 插件就是这一层的实现

**edu agent 的三层分工**：

| 场景 | 用哪层 | 举例 |
|------|-------|------|
| 记住学生的稳定特征 | student-profile（Layer 3） | "张三视觉型，循环掌握度 0.2" |
| 回顾上次教学细节 | session_search（Layer 2） | "上次教的循环三步法是什么" |
| 记录环境/配置事实 | memory 工具（Layer 1） | "这个班级使用 Scratch 3.0 版本" |

**edu agent 对原生机制的沿用**：
- `memory` 工具：直接使用，无需定制（写入 MEMORY.md/USER.md）
- `session_search` 工具：配置启用，无需改代码（`_HERMES_CORE_TOOLS` 已包含）
- student-profile：扩展自 MemoryProvider ABC，作为外部插件注入

**当前状态**：edu agent 的三个 Profile（teacher/ai-worker/ai-monitor）均已配置 `session_search` 工具集（`kanban/edu-board-config.yaml`），student-profile 的 `prefetch()` 中也追加了 session_search 使用提示。

### Q42: 系统的错误处理是怎么设计的？

1. **LLM 调用层**：`tenacity` 库做指数退避重试（最多 3 次），针对 rate limit 和 transient error瞬态错误
2. **工具执行层**：工具调用失败返回结构化错误信息给 LLM，让 LLM 自主决策下一步
3. **Cron 层**：grace_window 5 分钟 + catchup_window 2 小时 + max_runtime 3 分钟硬超时错过时间在 2 小时以内的，恢复后补跑一次；超过 2 小时的，直接跳到下一次预定时间，不补。任务到了预定时间，但调度器可能因为系统繁忙、上一轮还没结束等原因，晚了几分钟才轮到它。grace_window 的意思是：只要没晚超过 5 分钟，照常执行

4. **Kanban 层**：Dispatcher 心跳监控 + 过期任务回收 + 连续失败封锁
5. **日志层**：`hermes_logging.py` 提供 profile-aware 日志，agent.log（INFO+）、errors.log（WARNING+）分开  errors.log只记警告和错误。快速定位故障时看这个，不会被海量 INFO 淹没。
两级日志分离：agent.log 全量日志，所有 agent/tool/session 活动都记在这里。日常排查问题时看这个。

任务领取 → 开始执行 → 心跳每60秒更新
                │
                ├─ 正常完成 → review 列 → 通知教师 ✅
                │
                └─ Worker 崩溃 → 心跳停止
                      │
                      ▼
                Dispatcher 发现超过10分钟无心跳
                      │
                      ├─ 第 1-4 次失败 → reclaim 回 backlog，换 Worker 重试
                      │
                      └─ 第 5 次失败 → 封锁任务 + 企微通知教师
---

## 八、产品与设计决策（Q43-Q47）

### Q43: 这个项目最难的部分是什么？

**不是技术实现，是设计决策**。

三个关键决策：

1. **学生画像到底分几个维度**：太多了画像模糊（标签置信度分散），太少了不够个性化。最终选择 6 维，每维 3-5 个标签，刚好覆盖"教什么、怎么教、什么时候教"三个核心教学决策面

2. **技能拆分 vs 合一**：做一个全能的"AI 老师"还是拆成多个角色？拆开后语言风格和工具集各自精准，且 Hermes Curator 可以按技能粒度管理。但也引入了技能调度和组合的复杂度

3. **知识库规模**：预置 14 条示例数据 vs 导入真实课程数据？考虑到面试演示时间限制和迭代灵活性，先用示例数据跑通全链路，后续替换为真实数据

### Q44: 如果重新做，你会改什么？

1. **知识库用真正的向量数据库**：现在的 JSON + 关键词索引在 14 条数据量下没问题，但生产环境需要 ChromaDB 或 Qdrant
2. **TagEngine 加入 LLM 分析模式**：规则匹配覆盖基础场景但无法处理反讽、隐喻等复杂语义
3. **增加 A/B 实验框架**：教学策略的效果需要数据验证——"视觉型学生用视觉化讲解后的正确率是否真的比普通讲解高"
4. **教师端数据 Dashboard 可视化**：目前看板是文本交互的，做可视化图表会更直观

### Q45: 为什么画像维度中没有"年龄/年级"？

年龄/年级不是通过对话推断的特征，而是已知的静态属性。它作为学生的基础信息单独存储，不纳入动态画像维度。但不同的年龄/年级会影响：
- code-reviewer 的语言难度选择（小学生 vs 初中生）
- student-tutor 的代码行数限制（小学生 ≤20 行）
- 知识库检索的 grade_level 过滤

### Q46: 单个学生画像从零开始需要多少轮对话才能建立？

- **学习风格**：约 3-5 轮即可区分视觉型 vs 动手型 vs 听觉型（信号明确）
- **兴趣偏好**：约 5-10 轮，学生做的项目类型能较快暴露
- **知识掌握**：约 10-20 轮，需要覆盖足够多的知识点才有意义
- **进度阶段**：约 15-20 轮，需要综合知识广度和深度
- **互动特征**：约 10-15 轮，互动模式需要多轮验证
- **学习习惯**：约 20+ 轮，需要时间维度的数据（登录频率、学习时长）

系统设计为"冷启动友好"——初始状态所有标签等概率分布，随着对话数据积累逐步收敛。

### Q47: 这个项目中最自豪的一个技术设计是什么？

**三路检索融合策略**。每种检索方式有自己的最优场景：知识点匹配适合概念类（"什么是循环"），关键词检索适合操作类（"怎么做贪吃蛇"），语义检索适合语言描述类（"我想做一个角色碰到边缘就反弹的效果"）。单用任何一种都有盲区，三者融合可以覆盖绝大部分真实的学生提问。这个设计直接源于对教育场景中学生提问模式的分析。

---

## 九、AI/LLM 技术（Q48-Q51）

### Q48: 项目中用到了哪些 Prompt Engineering 技术？

1. **角色锚定**（Persona Anchoring）：每个技能第一行定义角色身份和核心原则
2. **结构化输出**：code-reviewer 要求 Markdown 表格格式输出；所有技能要求具体而非笼统的描述
3. **负面示例**：student-tutor 明确列出"禁用行为"（不要输出超过 20 行代码、不要说时间复杂度）
4. **策略注入**：学习风格触发的教学策略差异（视觉型→比喻，动手型→操作引导）
5. **约束传递链**：系统画像 → 注入 system prompt → LLM 按策略回答 → sync_turn 更新画像

### Q49: 为什么选择 Claude Sonnet 4 作为主力模型？

1. **指令遵循能力强**：技能中有大量"怎么做"和"不要怎么做"的约束，Claude 在这方面的 obedience 表现最好
2. **代码理解和生成**：评审 Scratch 和 Python 代码需要准确的理解能力
3. **长上下文窗口**：教育对话中需要携带画像 + RAG + 技能指令 + 多轮历史，200K 窗口够用
4. **中英双语平衡**：编程术语多为英文，教学语言为中文，Claude 在代码-中文混合场景稳定

但 Hermes 不绑定模型——切换只需 `hermes model` 命令，OpenRouter 上的 200+ 模型都能用。

### Q50: 怎么处理 LLM 幻觉在教育场景的影响？

1. **知识库锚定**：edu-rag 保证回答基于课程内容而非模型记忆
2. **置信度机制**：TagEngine 使用 EMA 方式更新标签，单次分析不会导致画像剧烈变化
3. **技能约束**：student-tutor 的禁用行为包括"不要用大学级术语"和"不要直接给完整答案"——减少了模型自由发挥的空间
4. **教师审核**：Kanban 的 review 列让教师确认 AI 生成内容的准确性
5. **竞品分析用 web_search 实时抓取**：不依赖模型训练数据中的过时信息

### Q51: Agent 的 token 成本怎么控制？

1. **ContextEngine 压缩**：上下文超过窗口 50% 时触发五阶段 LLM 摘要压缩（参见 Q12）
2. **RAG 按需触发**：非教育查询不注入知识库，每月节省大量 token
3. **技能按需加载**：只有当前 Profile 启用的技能才占用 system prompt
4. **工具 schema 按需加载**：`model_tools.py` 只加载启用的工具集的 schema，不是所有 40+ 工具
5. **Haiku 用于轻量任务**：TagEngine 的 LLM 模式设计为使用 Haiku，成本为 Sonnet 的 1/10
Claude Haiku 是 Anthropic 的轻量级模型，和 Claude Sonnet、Claude Opus 同属 Claude 模型家族。
---

## 十、对比、迭代与行业认知（Q52-Q54）

### Q52: 和 Khan Academy 的 Khanmigo / Duolingo Max 比，这个方案的差异在哪？

| 维度 | Khanmigo / Duolingo Max | Hermes Edu Agent |
|------|------------------------|-------------------|
| **定位** | 面向单一用户（学生）的 AI 辅导 | 面向前端学生+后端教师+家长的三角色系统 |
| **个性化** | 基于做题数据的自适应 | 基于对话的六维画像（风格+知识+兴趣+习惯+互动） |
| **管理端** | 教师 Dashboard 数据看板 | 教师可创建任务、AI Worker 执行、看板审核的协作流 |
| **扩展性** | 绑定平台 | 开源框架，任何 LLM/平台/工具可插拔 |
| **时效性** | 内部课程数据 | 5 个 Cron 自动化任务（竞品/论文/巡检/周报/月报） |

核心差异：Khanmigo 是个产品，Hermes Edu Agent 是个基于开源框架的可定制系统。

### Q53: 你怎么看 AI Agent 在 K12 教育领域的趋势？

1. **从 Demo 到生产**：2025-2026 是 Agent 基础设施爆发期，教育领域的 Agent 正在从 PoC 走向生产环境
2. **从通用到垂直**：通用 Agent 无法满足教育场景的专业需求（教学法、学生心理、家长沟通），垂直 Agent 是趋势
3. **从单 Agent 到多 Agent 协作**：学生辅导 Agent + 教师管理 Agent + 家长沟通 Agent 的分工协作
4. **合规和隐私是关键门槛**：教育数据的敏感性决定了本地部署 + Profile 隔离的价值
5. **个性化是最大增量**：大班教学 → 个性化 AI 辅导的确定性最高

### Q54: 如果有更多时间，你最想做什么？

1. **引入真实课程数据**：对接编程猫的课程管理系统 API，用 5000+ 真实课程替换 14 条示例，验证 RAG 的扩展性
2. **A/B 实验框架**：验证"不同学习风格使用不同策略"是否真的提升了学习效果
3. **语音交互**：K12 学生文字输入能力弱于成人，语音交互能显著降低使用门槛
4. **教师 Dashboard 可视化**：把 Kanban 的文本交互变成 Web 图表（学情热力图、学生进度甘特图）
5. **情感计算**：在画像中加入情感维度（当前对话的心流状态——沮丧 vs 挑战 vs 无聊），在得意时给挑战，在沮丧时给支持和更简单的任务
### Q55：跨会话记忆如何实现的？
FTS5 在 Hermes 里做了两件事：

1. 全量消息持久化
Hermes 把所有会话的消息存在 state.db 这个 SQLite 里，不是扔在临时 JSONL 文件里。表结构：FTS5 在这一步只负责"从几十万条历史消息里秒级找出包含'循环'的消息"。


messages 表（基础表）          messages_fts 表（FTS5 虚拟表）
├── id                        ├── 全文索引 → content（消息正文）
├── session_id                ├── 全文索引 → tool_name（工具名）
├── role (user/assistant/tool)└── 全文索引 → tool_calls
├── content
├── tool_name / tool_calls
└── timestamp
2. 跨会话全文搜索
这是 FTS5 的核心价值。search_messages() 方法让 Agent 能搜历史消息：


用户: "上次你教我那个循环怎么用来着？"

Agent 在后台:
  → _sanitize_fts5_query("循环") 
  → SELECT ... FROM messages_fts WHERE messages_fts MATCH '循环'
  → 查到 3 条历史对话中提到"循环"的消息 + 上下文
  → 返回给 LLM 作为参考
支持 FTS5 标准查询语法：

简单关键词：docker、循环
精确短语："exact phrase"
布尔：docker OR kubernetes、python NOT java
前缀：deploy*
对 CJK（中文）的特殊处理：FTS5 默认的 unicode61 分词器只对空格分隔的拉丁文字做分词，对中文这种无空格连续文本效果很差。所以 Hermes 建了第二张 trigram 表 messages_fts_trigram，把中文切成 3-gram 再建索引。比如"怎么做贪吃蛇"被切成 ['怎么做', '么做贪', '做贪吃', '贪吃蛇']，这样搜"贪吃蛇"时就能精确命中，而不是被默认分词器当成一整个无法切分的 blob。

为什么不用 JSONL 文件
之前 Hermes 用 session_xxxxx.jsonl 存每条消息，搜索只能按 session_id 遍历扫描全部文件。FTS5 是 B-tree 索引，毫秒级匹配，不随消息量线性增长。对于"根据用户一句话找回三个月前的某轮对话"这种场景是刚需。
---
Q56：
完整记忆架构（4 层栈）

Layer 4: 外部记忆提供者 (可选插件)
  Honcho / Mem0 / Holographic 等 8 种后端
  MemoryProvider ABC → 标准生命周期钩子

Layer 3: 上下文窗口管理
  ContextCompressor → 五阶段压缩
  压缩前触发 hook → Agent 把关键事实刷回 Layer 1

Layer 2: 会话持久化 + FTS5 全文索引 ★ FTS5 在这里
  state.db → messages 表 → messages_fts 虚拟表
  session_search 工具 → Agent 按需搜索历史对话

Layer 1: 文件记忆 (始终激活)
  MEMORY.md (2,200 字符) → Agent 认为该记住的事实
  USER.md (1,375 字符) → 用户偏好和画像
  会话开始时冻结快照注入 system prompt
## 附录：回答模式参考

### 面试官类型与适配策略

| 面试官类型 | 多强调 | 少说 |
|-----------|-------|------|
| 技术面试官 | 架构、插件机制、RAG 三路检索、EMA 算法、五阶段压缩 | 教育场景描述 |
| 产品面试官 | 用户痛点、多角色设计、画像驱动个性化 | 技术实现细节 |
| 业务面试官 | 竞品分析、成本控制、运营自动化、合规 | 代码细节 |
| 综合面试官 | 项目全貌、设计决策、最大的挑战和学习 | 单个技术点过深 |

### 数据记忆要点

- 两个插件：edu-rag（Context Engine）+ student-profile（Memory Provider）
- 六维画像：学习风格 / 知识掌握 / 进度阶段 / 兴趣偏好 / 学习习惯 / 互动特征
- RAG 架构：六层 Agentic Pipeline（语义分块 → BGE-M3+Qdrant+Neo4j → 查询改写+HyDE → 四路检索+RRF → Cross-encoder精排+MMR → Ragas评估）
- 五个技能：student-tutor / teacher-assistant / parent-insight / code-reviewer / project-guide
- 五个 Cron 任务：每日巡检 / 每周周报 / 每月报告 / 竞品周报 / 论文追踪
- 四个预警规则：成绩连续下降 / 3 天未登录 / 高频负面情绪 / 单一知识点停留过久
- 三条看板角色：teacher / ai-worker / ai-monitor
- 框架版本：Hermes Agent v0.13.0（Nous Research）
- 主力模型：Claude Sonnet 4 (via OpenRouter)
- 代码量：~2000 行核心 + 500 行配置
- 压缩机制：委托原生 ContextCompressor（五阶段：裁剪 → token预算切尾 → LLM摘要 → 迭代更新 → 清理孤儿对）
- 三层记忆：MEMORY.md（文件记忆）+ session_search + FTS5（对话原文搜索）+ student-profile（结构化画像）
