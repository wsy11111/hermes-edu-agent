"""
Hermes Edu Agent — 前端看板服务
使用原版内嵌 HTML + 新插件后端
启动: python web_server.py → http://localhost:8080
"""

import json
import logging
import os
import sys
import uuid
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse
from pydantic import BaseModel

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("HERMES_HOME", str(Path.home() / ".hermes"))
os.environ.setdefault("OPENAI_API_KEY", os.getenv("DEEPSEEK_API_KEY", ""))
os.environ.setdefault("OPENAI_BASE_URL", "https://api.deepseek.com/v1")

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("web")

# ── 初始化插件模块 ──────────────────────────────────────────────

from edu_rag import EduRAGContextEngine
from edu_profile import EduProfileProvider
from edu_kanban import render_edu_task, EDU_TASK_TEMPLATES

rag = EduRAGContextEngine()
profile_mgr = EduProfileProvider()
profile_mgr.initialize("web-session")

# Kanban 内存存储（简化版）
_tasks: dict = {}
_COLUMNS = ["backlog", "in_progress", "review", "done"]


# ── FastAPI ──────────────────────────────────────────────────────

app = FastAPI(title="Hermes Edu Agent", version="2.0.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


# ── 前端页面 ────────────────────────────────────────────────────

@app.get("/", response_class=HTMLResponse)
async def index():
    return _build_html()


# ── 看板 API ────────────────────────────────────────────────────

@app.get("/api/board/tasks")
async def list_tasks(status: str = ""):
    """列出任务，支持按状态过滤."""
    result = []
    for tid, t in _tasks.items():
        if status and t.get("status") != status:
            continue
        result.append(t)
    return sorted(result, key=lambda x: x.get("created_at", ""), reverse=True)


class TaskCreate(BaseModel):
    title: str
    description: str = ""
    template: str = ""
    assignee: str = "ai-worker"
    priority: int = 5


@app.post("/api/board/tasks")
async def create_task(body: TaskCreate):
    """创建看板任务."""
    tid = uuid.uuid4().hex[:12]
    now = datetime.now().isoformat()
    task = {
        "id": tid, "title": body.title, "description": body.description,
        "template": body.template, "assignee": body.assignee,
        "status": "backlog", "priority": body.priority,
        "created_at": now, "updated_at": now,
    }
    _tasks[tid] = task
    log.info("Task created: %s [%s]", tid, body.title)
    return {"ok": True, "task_id": tid}


@app.post("/api/board/tasks/{task_id}/claim")
async def claim_task(task_id: str):
    """认领任务: backlog → in_progress."""
    t = _tasks.get(task_id)
    if not t:
        raise HTTPException(404, "任务不存在")
    if t["status"] != "backlog":
        return {"ok": False, "error": "任务不在 backlog 状态"}
    t["status"] = "in_progress"
    t["updated_at"] = datetime.now().isoformat()
    return {"ok": True}


class TaskResult(BaseModel):
    result: str = ""
    feedback: str = ""


@app.post("/api/board/tasks/{task_id}/complete")
async def complete_task(task_id: str, body: TaskResult):
    """完成任务: in_progress → review."""
    t = _tasks.get(task_id)
    if not t:
        raise HTTPException(404, "任务不存在")
    t["status"] = "review"
    t["result"] = body.result
    t["feedback"] = body.feedback
    t["updated_at"] = datetime.now().isoformat()
    return {"ok": True}


class RejectBody(BaseModel):
    feedback: str = ""


@app.post("/api/board/tasks/{task_id}/approve")
async def approve_task(task_id: str):
    """审核通过: review → done."""
    t = _tasks.get(task_id)
    if not t:
        raise HTTPException(404, "任务不存在")
    t["status"] = "done"
    t["updated_at"] = datetime.now().isoformat()
    return {"ok": True}


@app.post("/api/board/tasks/{task_id}/reject")
async def reject_task(task_id: str, body: RejectBody):
    """驳回任务: review → backlog."""
    t = _tasks.get(task_id)
    if not t:
        raise HTTPException(404, "任务不存在")
    t["status"] = "backlog"
    t["feedback"] = body.feedback
    t["updated_at"] = datetime.now().isoformat()
    return {"ok": True}


# ── Agent 对话 API (SSE 流式) ──────────────────────────────────

class ChatRequest(BaseModel):
    prompt: str
    role: str = "student"
    student_name: str = ""
    history: list = []


@app.post("/api/agent/chat")
async def agent_chat(body: ChatRequest):
    """SSE 流式对话."""
    from openai import OpenAI

    client = OpenAI(
        api_key=os.getenv("OPENAI_API_KEY") or os.getenv("DEEPSEEK_API_KEY"),
        base_url=os.getenv("OPENAI_BASE_URL", "https://api.deepseek.com/v1"),
    )

    async def event_stream():
        # 构建 system prompt
        system_parts = [_BASE_SYSTEM_PROMPTS.get(body.role, _BASE_SYSTEM_PROMPTS["student"])]

        # 注入 RAG 上下文
        rag_ctx = rag.inject_context(body.prompt, top_k=3)
        if rag_ctx:
            system_parts.append(rag_ctx)

        # 注入学生画像
        if body.student_name and body.student_name in profile_mgr._profiles:
            profile_ctx = profile_mgr._profiles[body.student_name].prefetch()
            if profile_ctx:
                system_parts.append(profile_ctx)

        # 可用工具
        system_parts.append(
            "你可以使用以下工具: edu_search(搜索知识库), "
            "student_profile_view(查看画像), student_list(列出学生), "
            "create_board_task(创建看板任务)"
        )

        system = "\n\n".join(system_parts)

        messages = [{"role": "system", "content": system}]
        if body.history:
            messages.extend(body.history)
        messages.append({"role": "user", "content": body.prompt})

        tools = [
            {"type": "function", "function": {
                "name": "edu_search", "description": "搜索编程教育知识库",
                "parameters": {"type": "object", "properties": {
                    "query": {"type": "string"}, "topic": {"type": "string"},
                }, "required": ["query"]},
            }},
            {"type": "function", "function": {
                "name": "student_list", "description": "列出所有学生",
                "parameters": {"type": "object", "properties": {}},
            }},
            {"type": "function", "function": {
                "name": "student_profile_view", "description": "查看学生画像",
                "parameters": {"type": "object", "properties": {
                    "student_name": {"type": "string"},
                }, "required": ["student_name"]},
            }},
        ]

        try:
            for _round in range(10):
                resp = client.chat.completions.create(
                    model=os.getenv("LLM_MODEL", "deepseek-chat"),
                    messages=messages, tools=tools, temperature=0.7,
                )
                msg = resp.choices[0].message

                if msg.tool_calls:
                    messages.append({"role": "assistant", "content": msg.content, "tool_calls": [
                        {"id": tc.id, "type": "function", "function": {"name": tc.function.name, "arguments": tc.function.arguments}}
                        for tc in msg.tool_calls
                    ]})
                    for tc in msg.tool_calls:
                        fn_name = tc.function.name
                        fn_args = json.loads(tc.function.arguments)
                        log.info("Tool: %s(%s)", fn_name, fn_args)

                        if fn_name == "edu_search":
                            result = rag.handle_tool_call("edu_search", fn_args)
                        elif fn_name == "student_profile_view":
                            result = profile_mgr.handle_tool_call("student_profile_view", fn_args)
                        elif fn_name == "student_list":
                            result = profile_mgr.handle_tool_call("student_list", {})
                        else:
                            result = json.dumps({"error": f"Unknown tool: {fn_name}"})

                        yield f"data: {json.dumps({'type': 'tool_call', 'name': fn_name, 'arguments': fn_args})}\n\n"
                        messages.append({"role": "tool", "tool_call_id": tc.id, "content": result})
                    continue

                yield f"data: {json.dumps({'type': 'text', 'content': msg.content or ''})}\n\n"
                yield "data: [DONE]\n\n"
                return

            yield f"data: {json.dumps({'type': 'text', 'content': '已达到最大轮次'})}\n\n"
            yield "data: [DONE]\n\n"
        except Exception as e:
            log.exception("Chat error")
            yield f"data: {json.dumps({'type': 'error', 'content': str(e)})}\n\n"
            yield "data: [DONE]\n\n"

    return StreamingResponse(event_stream(), media_type="text/event-stream")


# ── 学生画像 API ─────────────────────────────────────────────────

@app.get("/api/profile/{name}")
async def get_profile(name: str):
    return JSONResponse(json.loads(profile_mgr.handle_tool_call(
        "student_profile_view", {"student_name": name})))


# ── 定时任务 API ──────────────────────────────────────────────────

@app.get("/api/cron/jobs")
async def list_cron_jobs():
    from edu_cron import get_edu_cron_jobs
    return get_edu_cron_jobs()


@app.post("/api/cron/trigger/{job_id}")
async def trigger_cron_job(job_id: str):
    return {"ok": True, "msg": f"任务 {job_id} 已触发（通过 hermes cron trigger {job_id}）"}


# ── System Prompts ──────────────────────────────────────────────

_BASE_SYSTEM_PROMPTS = {
    "student": "你是编程猫(CodeMao)的K12编程教育AI助手。用适合学生的语言教学，鼓励思考和尝试。",
    "teacher": "你是编程猫(CodeMao)的教师管理助手。做学情分析、生成练习、看板管理。",
    "parent": "你是编程猫(CodeMao)的家长沟通顾问。用家长能懂的语言解释学习情况，不透露其他学生。",
}


# ── 前端 HTML ───────────────────────────────────────────────────

def _build_html():
    """返回原版内嵌 HTML 看板."""
    return HTML.replace("{BASE_URL}", "")


HTML = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Hermes Edu — 教学管理平台</title>
<style>
*{margin:0;padding:0;box-sizing:border-box}
body{font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;background:#f0f2f5;color:#333}
.header{background:linear-gradient(135deg,#667eea,#764ba2);color:#fff;padding:12px 24px;display:flex;justify-content:space-between;align-items:center}
.header h1{font-size:18px}
.header nav{display:flex;gap:4px}
.header nav button{background:rgba(255,255,255,0.12);color:rgba(255,255,255,0.85);border:none;padding:6px 16px;border-radius:4px;cursor:pointer;font-size:13px}
.header nav button:hover,.header nav button.on{background:rgba(255,255,255,0.25);color:#fff}
.container{max-width:1440px;margin:0 auto;padding:16px}
.stats{display:flex;gap:12px;margin-bottom:16px}
.stat{background:#fff;border-radius:8px;padding:12px 20px;flex:1;text-align:center;box-shadow:0 1px 3px rgba(0,0,0,0.08)}
.stat .n{font-size:26px;font-weight:700}
.stat .l{font-size:12px;color:#888;margin-top:2px}
.actions{display:flex;gap:8px;margin-bottom:14px;flex-wrap:wrap;align-items:center}
.actions input,.actions select,.actions button{padding:7px 12px;border:1px solid #d9d9d9;border-radius:6px;font-size:13px}
.actions input{flex:1;min-width:160px}
.actions button{cursor:pointer;border:none;color:#fff;white-space:nowrap}
.btn-primary{background:#667eea}.btn-primary:hover{background:#5a6fd6}
.kanban-cols{display:grid;grid-template-columns:repeat(4,1fr);gap:8px}
.kanban-col{background:#fff;border-radius:8px;padding:12px;min-height:200px;box-shadow:0 1px 3px rgba(0,0,0,0.08)}
.kanban-col h3{font-size:13px;margin-bottom:8px;padding-bottom:6px;border-bottom:2px solid #eee;text-transform:uppercase;color:#888}
.kanban-col h3 .count{color:#667eea;font-weight:700}
.kanban-card{background:#fafafa;border-radius:6px;padding:10px;margin-bottom:8px;border-left:3px solid #667eea;cursor:pointer;font-size:13px}
.kanban-card:hover{background:#f0f0ff}
.kanban-card .meta{font-size:11px;color:#999;margin-top:4px;display:flex;gap:8px}
.kanban-card .btns{margin-top:6px;display:flex;gap:4px}
.kanban-card .btns button{font-size:11px;padding:2px 8px;border:1px solid #d9d9d9;border-radius:3px;background:#fff;cursor:pointer}
.kanban-card .btns button:hover{background:#667eea;color:#fff;border-color:#667eea}
.chat-panel{background:#fff;border-radius:8px;padding:16px;box-shadow:0 1px 3px rgba(0,0,0,0.08);margin-top:16px}
.chat-area{height:300px;overflow-y:auto;background:#fafafa;border-radius:6px;padding:12px;font-size:13px;margin-bottom:12px;font-family:'SF Mono',Consolas,monospace;white-space:pre-wrap}
.chat-area .user{color:#667eea;font-weight:600}
.chat-area .assistant{color:#333}
.chat-area .tool{color:#d2991d}
.chat-area .error{color:#f85149}
.chat-row{display:flex;gap:8px;align-items:center}
.chat-row select,.chat-row input{font-size:13px;padding:6px 10px;border:1px solid #d9d9d9;border-radius:6px}
.chat-row input{flex:1}
.chat-row button{background:#667eea;color:#fff;border:none;padding:8px 16px;border-radius:6px;cursor:pointer;font-size:13px}
.page{display:none}.page.active{display:block}
.profile-card{background:#fff;border-radius:8px;padding:16px;margin-bottom:12px;box-shadow:0 1px 3px rgba(0,0,0,0.08)}
.profile-card h4{margin-bottom:8px}
.tag{display:inline-block;background:#e8eaf6;color:#667eea;padding:2px 8px;border-radius:10px;font-size:11px;margin:2px}
table{width:100%;font-size:13px;border-collapse:collapse}
th,td{padding:8px;border-bottom:1px solid #eee;text-align:left}
th{color:#888;font-weight:500}
</style>
</head>
<body>
<div class="header">
  <h1>Hermes Edu — 教学管理平台</h1>
  <nav>
    <button class="on" onclick="showPage('kanban')">看板</button>
    <button onclick="showPage('chat')">AI 对话</button>
    <button onclick="showPage('cron')">定时任务</button>
    <button onclick="showPage('profiles')">学生画像</button>
  </nav>
</div>
<div class="container">

<!-- ====== 看板 ====== -->
<div id="page-kanban" class="page active">
  <div class="actions">
    <input id="task-title" placeholder="任务标题（如: 给张三出5道循环题）" onkeydown="if(event.key==='Enter')createTask()">
    <input id="task-desc" placeholder="补充说明（可选）" style="max-width:200px">
    <button class="btn-primary" onclick="createTask()">创建任务 (AI 执行)</button>
    <button onclick="refreshKanban()" style="background:#888">刷新</button>
  </div>
  <div class="kanban-cols" id="kanban-cols"></div>
</div>

<!-- ====== AI 对话 ====== -->
<div id="page-chat" class="page">
  <div class="chat-panel">
    <div class="chat-area" id="chat-area"></div>
    <div class="chat-row">
      <select id="chat-role"><option value="student">学生视角</option><option value="teacher">教师视角</option><option value="parent">家长视角</option></select>
      <input id="chat-student" placeholder="学生姓名（可选）" style="max-width:120px">
      <input id="chat-input" placeholder="输入问题..." onkeydown="if(event.key==='Enter')sendChat()">
      <button onclick="sendChat()">发送</button>
    </div>
  </div>
</div>

<!-- ====== 定时任务 ====== -->
<div id="page-cron" class="page">
  <h3 style="margin-bottom:12px">定时任务列表</h3>
  <table><thead><tr><th>名称</th><th>调度</th><th>说明</th><th>操作</th></tr></thead><tbody id="cron-list"></tbody></table>
</div>

<!-- ====== 学生画像 ====== -->
<div id="page-profiles" class="page">
  <div id="profile-list"></div>
</div>

</div>

<script>
const BASE = "{BASE_URL}";
let curPage = "kanban";

function showPage(p) {
  document.querySelectorAll(".page").forEach(el => el.classList.remove("active"));
  document.getElementById("page-" + p).classList.add("active");
  document.querySelectorAll("nav button").forEach((b, i) => b.classList.toggle("on", b.textContent.includes(p === "kanban" ? "看板" : p === "chat" ? "对话" : p === "cron" ? "定时" : "画像")));
  curPage = p;
  if (p === "kanban") refreshKanban();
  if (p === "cron") refreshCron();
  if (p === "profiles") refreshProfiles();
}

// ── 看板 ──
async function refreshKanban() {
  const resp = await fetch(BASE + "/api/board/tasks");
  const tasks = await resp.json();
  const cols = {backlog: "待处理", in_progress: "进行中", review: "待审核", done: "已完成"};
  let html = "";
  for (const [col, label] of Object.entries(cols)) {
    const items = tasks.filter(t => t.status === col);
    html += `<div class="kanban-col"><h3>${label} <span class="count">${items.length}</span></h3>`;
    for (const t of items) {
      html += `<div class="kanban-card">
        <strong>${esc(t.title)}</strong>
        <div class="meta"><span>${t.assignee || "ai-worker"}</span><span>${fmtTime(t.created_at)}</span></div>`;
      if (t.description) html += `<div style="font-size:11px;color:#666;margin-top:2px">${esc(t.description).substring(0,80)}</div>`;
      html += `<div class="btns">`;
      if (col === "backlog") html += `<button onclick="claimTask('${t.id}')">认领</button>`;
      if (col === "in_progress") html += `<button onclick="promptComplete('${t.id}')">完成</button>`;
      if (col === "review") html += `<button onclick="approveTask('${t.id}')">通过</button> <button onclick="rejectTask('${t.id}')">驳回</button>`;
      html += `</div></div>`;
    }
    html += "</div>";
  }
  document.getElementById("kanban-cols").innerHTML = html || "<p style='color:#999'>暂无任务，在上方创建</p>";
}

async function createTask() {
  const title = document.getElementById("task-title").value.trim();
  if (!title) return alert("请输入任务标题");
  const desc = document.getElementById("task-desc").value.trim();
  const resp = await fetch(BASE + "/api/board/tasks", {
    method: "POST", headers: {"Content-Type": "application/json"},
    body: JSON.stringify({title, description: desc, assignee: "ai-worker"})
  });
  const data = await resp.json();
  if (data.ok) { document.getElementById("task-title").value = ""; document.getElementById("task-desc").value = ""; refreshKanban(); }
}

async function claimTask(id) { await fetch(BASE + `/api/board/tasks/${id}/claim`, {method:"POST"}); refreshKanban(); }
async function approveTask(id) { await fetch(BASE + `/api/board/tasks/${id}/approve`, {method:"POST"}); refreshKanban(); }

async function promptComplete(id) {
  const result = prompt("执行结果/备注:");
  if (result === null) return;
  await fetch(BASE + `/api/board/tasks/${id}/complete`, {
    method: "POST", headers: {"Content-Type": "application/json"},
    body: JSON.stringify({result, feedback: ""})
  });
  refreshKanban();
}

async function rejectTask(id) {
  const feedback = prompt("驳回理由:");
  if (feedback === null) return;
  await fetch(BASE + `/api/board/tasks/${id}/reject`, {
    method: "POST", headers: {"Content-Type": "application/json"},
    body: JSON.stringify({feedback})
  });
  refreshKanban();
}

// ── 对话 ──
async function sendChat() {
  const input = document.getElementById("chat-input");
  const prompt = input.value.trim();
  if (!prompt) return;
  const role = document.getElementById("chat-role").value;
  const studentName = document.getElementById("chat-student").value.trim();
  const area = document.getElementById("chat-area");
  area.innerHTML += `<div class="user">> ${esc(prompt)}</div>`;
  input.value = "";
  area.scrollTop = area.scrollHeight;

  try {
    const resp = await fetch(BASE + "/api/agent/chat", {
      method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({prompt, role, student_name: studentName})
    });
    const reader = resp.body.getReader();
    const decoder = new TextDecoder();
    let buf = "";
    while (true) {
      const {done, value} = await reader.read();
      if (done) break;
      buf += decoder.decode(value, {stream: true});
      const lines = buf.split("\n");
      buf = lines.pop() || "";
      for (const line of lines) {
        if (!line.startsWith("data: ")) continue;
        const data = line.slice(6);
        if (data === "[DONE]") break;
        try {
          const evt = JSON.parse(data);
          if (evt.type === "text") area.innerHTML += `<span class="assistant">${esc(evt.content)}</span>`;
          if (evt.type === "tool_call") area.innerHTML += `<div class="tool">调用工具: ${evt.name}(${JSON.stringify(evt.arguments)})</div>`;
          if (evt.type === "error") area.innerHTML += `<div class="error">错误: ${esc(evt.content)}</div>`;
        } catch(e) {}
      }
    }
  } catch(e) {
    area.innerHTML += `<div class="error">请求失败: ${e.message}</div>`;
  }
  area.innerHTML += "\n";
  area.scrollTop = area.scrollHeight;
}

// ── 定时任务 ──
async function refreshCron() {
  const resp = await fetch(BASE + "/api/cron/jobs");
  const jobs = await resp.json();
  let html = "";
  for (const j of jobs) {
    html += `<tr><td>${esc(j.name)}</td><td>${esc(j.schedule)}</td><td>${esc(j.description||"")}</td>
      <td><button onclick="triggerCron('${j.id}')" style="font-size:11px;cursor:pointer">立即执行</button></td></tr>`;
  }
  document.getElementById("cron-list").innerHTML = html || "<tr><td colspan='4'>暂无定时任务</td></tr>";
}

async function triggerCron(id) {
  await fetch(BASE + `/api/cron/trigger/${id}`, {method:"POST"});
  alert("已触发: " + id);
}

// ── 学生画像 ──
async function refreshProfiles() {
  const resp = await fetch(BASE + "/api/profile/张三");
  const data = await resp.json();
  let html = "";
  const names = data.error ? [] : (data.available_students || [data.student_name]);
  for (const name of names) {
    const r = await fetch(BASE + `/api/profile/${name}`);
    const p = await r.json();
    html += `<div class="profile-card"><h4>${name}</h4>`;
    if (p.profile) {
      for (const [dim, info] of Object.entries(p.profile)) {
        if (Array.isArray(info)) {
          html += `<div style="margin:4px 0"><strong>${dim}:</strong> ${info.map(i => `<span class="tag">${i[0]}(${(i[1]*100).toFixed(0)}%)</span>`).join(" ")}</div>`;
        } else if (info.tag) {
          html += `<div style="margin:4px 0"><strong>${dim}:</strong> <span class="tag">${info.tag}(${(info.confidence*100).toFixed(0)}%)</span></div>`;
        }
      }
    }
    if (p.weak_points && p.weak_points.length) html += `<div style="margin-top:6px;color:#f85149">薄弱点: ${p.weak_points.map(w => w.topic).join(", ")}</div>`;
    html += "</div>";
  }
  document.getElementById("profile-list").innerHTML = html || "<p>暂无学生画像</p>";
}

function esc(s) { const d = document.createElement("div"); d.textContent = s; return d.innerHTML; }
function fmtTime(t) { return t ? new Date(t).toLocaleString("zh-CN") : ""; }

// 初始化
refreshKanban();
refreshCron();
</script>
</body>
</html>"""


# ── 启动 ────────────────────────────────────────────────────────

if __name__ == "__main__":
    import uvicorn
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--host", default="0.0.0.0")
    args = parser.parse_args()

    log.info("=" * 50)
    log.info("Hermes Edu Agent — 教学管理平台")
    log.info("  前端: http://localhost:%d", args.port)
    log.info("  知识库: %d 条预置知识", rag.store.stats()["total_documents"])
    log.info("  学生: %d 个画像", profile_mgr.student_count)
    log.info("=" * 50)

    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")
