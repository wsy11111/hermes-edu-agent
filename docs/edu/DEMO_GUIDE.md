# 面试演示指南

## 演示准备

### 环境准备（演示前 30 分钟）

```bash
# 1. 确保 Hermes Agent 已安装
hermes --version

# 2. 确认插件已就位
ls ~/.hermes/hermes-agent/plugins/context_engine/edu-rag/
ls ~/.hermes/hermes-agent/plugins/memory/student-profile/

# 3. 确认技能已安装
ls ~/.hermes/skills/edu/

# 4. 确认配置正确
hermes config get context.engine
hermes config get memory.provider

# 5. 启动 Hermes（TUI 模式更好看）
hermes --tui
```

### 建议的模型配置

```yaml
# config.yaml
model:
  provider: openrouter
  model: anthropic/claude-sonnet-4-20250514
  # 或使用更快的模型减少等待时间：
  # model: anthropic/claude-haiku-4-5-20251001
```

---

## 演示流程（总时长 12-15 分钟）

### 环节 1：学生提问 — RAG 知识库检索（2 分钟）

**演示内容**：模拟一个新手学生提问

```
Q: "老师，我不懂 Scratch 里面的循环是什么，能教我一下吗？"
```

**观察点**：
- Agent 自动调用 `edu_search(query="Scratch循环")` 检索课程知识库
- 回答引用了课程内容（从预置 14 条数据中检索到「Scratch 循环：重复执行」）
- 同时调用 `student_profile_view` 了解学生画像

**面试讲解**：
> 这是 edu-rag Context Engine 在工作。当检测到教育相关查询时，会自动从课程知识库中检索相关的内容，相当于给大模型配了一个"教材"。知识库目前预置了 14 条示例数据，覆盖 Scratch/Python/AI 通识。

---

### 环节 2：画像适配 — 同一问题不同回答（2 分钟）

**演示内容**：切换学生画像，对比同一问题的差异化回答

```bash
# 模拟"视觉型"学生
> /student visual  # （如果配置了自定义 slash command）
> "怎么在 Scratch 里做一个动画？"
# 观察：回答包含颜色/形状描述，用比喻

# 模拟"动手型"学生  
> "怎么在 Scratch 里做一个动画？"
# 观察：回答引导先动手操作，给出步骤
```

**面试讲解**：
> student-profile 维护了六维学生画像。不同的学习风格标签会触发不同的教学策略。视觉型学生得到更多图形化描述，动手型学生得到逐步操作指导。这是个性化 AI 辅助的核心。

---

### 环节 3：代码评审（2 分钟）

**演示内容**：学生提交一段有问题的代码

```
Q: "老师，我写的贪吃蛇游戏蛇不会变长，帮我看看！"

[附代码]
when green flag clicked
forever
    move 10 steps
    if touching food? then
        change score by 1
        create clone of myself
    end
end
```

**观察点**：
- Agent 调用 `code-reviewer` 技能
- 先肯定做得好的地方
- 指出问题：克隆体没有独立运动逻辑
- 给改进方向但不直接给完整代码

**面试讲解**：
> code-reviewer 技能实现了 4 步评审框架——亮点发现、功能检查、改进建议、进阶挑战。每个反馈都根据学生年龄调整语言难度。

---

### 环节 4：教师端看板（2 分钟）

**演示内容**：教师的管理操作

```bash
# 查看看板状态
hermes kanban list --board=edu

# 创建任务
hermes kanban create --board=edu --title="生成301班循环知识点练习"

# 查看任务结果
hermes kanban show <task_id>
```

**面试讲解**：
> 这是 B端教学管理看板。教师可以创建批量任务，如为全班生成个性化练习题，Hermes 的 Dispatcher 会自动将任务分派给 AI Worker profile 执行，结果回写到看板待审核列。

---

### 环节 5：家长报告生成（1 分钟）

**演示内容**：为家长生成学习报告

```
Q: /parent-report 小明
```

**观察点**：
- 激活 parent-insight 技能
- 输出无术语的家长语言报告
- 包含「亲子互动建议」

**面试讲解**：
> parent-insight 技能解决的是一个实际痛点——家长不懂编程，看不懂孩子的学习数据。这个技能自动将技术数据翻译为家长语言，并给出不需要编程知识的家庭陪伴建议。

---

### 环节 6：竞品分析演示（1 分钟）

**演示内容**：展示预生成的竞品分析报告

```bash
# 查看上次竞品周报
cat ~/hermes-edu-agent/research/latest_competitive_report.md
```

**面试讲解**：
> 配置了 Cron 定时任务，每周一自动扫描编程教育赛道动态，包括直接竞品和平台竞品的产品更新、用户评价、融资动态，输出结构化竞品周报并推送到企业微信。

---

### 环节 7：架构讲解（3 分钟）

**展示架构图**，按层次讲解：

1. **接入层** — 多渠道统一接入（Web/企微/微信）
2. **Hermes Core** — AIAgent 对话循环 + 工具编排
3. **插件层** — edu-rag (Context Engine) + student-profile (Memory Provider)
4. **技能层** — 5 个教学角色技能
5. **编排层** — Kanban 看板 + Cron 定时任务
6. **数据层** — SQLite + JSON + Vector

**关键数据和亮点**：
- 所有功能通过 Hermes 标准插件接口实现，**零核心代码修改**
- 六维画像标签体系，30+ 标签规则
- 三路检索融合（知识点 + 关键词 + 语义）
- 14 条预置课程数据
- 5 个自动化定时任务
- 支持 Profile 隔离（学生/教师/家长数据完全分离）

---

## 常见面试问题预案

### Q: 为什么选择 Hermes Agent 而不是自己从头搭建？
> Hermes 提供了成熟的对话循环、工具编排、记忆管理、技能系统、多平台消息网关。我们不需要重新发明轮子，可以专注于教育领域的差异化功能。这种"在大树上嫁接"的开发思路效率更高、更可持续。

### Q: 画像数据的准确性如何保证？
> 我们用了多轮证据累积 + 指数移动平均的方式。标签置信度不是单次对话决定的，而是多轮对话中逐步建立。同时 TagEngine 同时支持规则匹配和 LLM 分析两种模式，规则模式保证基础准确性，LLM 模式处理复杂语义。

### Q: 如果学生画像错了怎么办？
> 标签是基于置信度的，而非二元的。而且画像会随着新的对话数据不断更新和修正。此外，教师可以在看板中手动调整学生的画像标签。

### Q: 如何处理学生数据隐私？
> 使用 Hermes 的 Profile 隔离机制，每个学生的数据存储在自己的 profile 目录中。同时，给家长的报告严格控制信息边界，不透露其他学生的信息。

### Q: 竞品分析的准确性和时效性如何保证？
> Cron 任务每周一自动执行，使用最新的 web_search 工具抓取多源数据。内容经过 Claude Sonnet 4 模型分析整理。输出是结构化的多维度对比分析，包含机会点和风险预警。
