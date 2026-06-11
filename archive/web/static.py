"""
内嵌前端 HTML — B端教学管理面板.

含: 4列 Kanban 看板 / AI 对话（角色切换）/ 定时任务管理 / 学生画像.
"""

KANBAN_HTML = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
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
.btn-success{background:#5cb85c}.btn-success:hover{background:#4cae4c}
.btn-danger{background:#d9534f}.btn-danger:hover{background:#c9302c}
.btn-warning{background:#f0ad4e;color:#333!important}.btn-warning:hover{background:#ec971f}
.board{display:grid;grid-template-columns:repeat(4,1fr);gap:12px}
.col{background:#fafafa;border-radius:8px;padding:10px;min-height:240px}
.col h3{font-size:13px;color:#666;margin-bottom:10px;padding-bottom:6px;border-bottom:2px solid #e8e8e8;display:flex;justify-content:space-between}
.col h3 .cnt{background:#e8e8e8;border-radius:10px;padding:0 7px;font-size:11px}
.task{background:#fff;border-radius:6px;padding:10px;margin-bottom:6px;box-shadow:0 1px 2px rgba(0,0,0,0.05);cursor:pointer;transition:box-shadow .15s;font-size:12px}
.task:hover{box-shadow:0 2px 6px rgba(0,0,0,0.12)}
.task .t{font-weight:600;margin-bottom:3px;font-size:13px}
.task .m{font-size:11px;color:#999;display:flex;justify-content:space-between}
.task .p{display:inline-block;padding:1px 5px;border-radius:3px;font-size:10px}
.task .p.hi{background:#fff0f0;color:#d9534f}.task .p.mid{background:#fff8e1;color:#f0a040}.task .p.lo{background:#f0f0f0;color:#888}
.task .tag{display:inline-block;background:#e8f0fe;color:#4a6fa5;font-size:10px;padding:1px 5px;border-radius:3px;margin-right:4px}
.modal{display:none;position:fixed;top:0;left:0;width:100%;height:100%;background:rgba(0,0,0,0.4);z-index:100}
.modal.on{display:flex;align-items:center;justify-content:center}
.modal-inner{background:#fff;border-radius:10px;padding:20px;width:520px;max-width:92vw;max-height:82vh;overflow-y:auto;font-size:13px}
.modal-inner h3{margin-bottom:12px}
.modal-inner p{margin-bottom:5px;color:#555}
.modal-btns{display:flex;gap:6px;margin-top:14px;flex-wrap:wrap}
.modal-btns button{padding:7px 16px;border-radius:5px;border:none;cursor:pointer;font-size:13px}
/* panels */
.panel{display:none}
.panel.on{display:block}
/* chat */
.chat-box{background:#fff;border-radius:8px;padding:16px;min-height:360px;max-height:480px;overflow-y:auto;margin-bottom:10px;box-shadow:0 1px 3px rgba(0,0,0,0.08);font-size:13px;line-height:1.65}
.chat-msg{margin-bottom:10px;padding:8px 12px;border-radius:8px;white-space:pre-wrap}
.chat-msg.u{background:#e8f0fe;text-align:right}
.chat-msg.a{background:#f5f5f5}
.chat-input{display:flex;gap:8px}
.chat-input textarea{flex:1;padding:8px;border:1px solid #d9d9d9;border-radius:6px;font-size:13px;resize:none;height:56px}
.chat-input button{padding:0 20px;background:#667eea;color:#fff;border:none;border-radius:6px;cursor:pointer;font-size:13px;white-space:nowrap}
.chat-toolbar{display:flex;gap:8px;margin-bottom:8px;align-items:center}
.chat-toolbar select{padding:5px 8px;border:1px solid #d9d9d9;border-radius:4px;font-size:12px}
/* cron */
.cron-list{display:grid;gap:8px}
.cron-item{background:#fff;border-radius:8px;padding:12px 16px;box-shadow:0 1px 3px rgba(0,0,0,0.06);display:flex;justify-content:space-between;align-items:center}
.cron-item .ci-left{flex:1}
.cron-item .ci-name{font-weight:600;font-size:14px}
.cron-item .ci-meta{font-size:11px;color:#999;margin-top:2px}
/* profile */
.profile-card{background:#fff;border-radius:8px;padding:16px;margin-bottom:10px;box-shadow:0 1px 3px rgba(0,0,0,0.06)}
.profile-card h4{margin-bottom:6px}
.profile-card .tags{display:flex;flex-wrap:wrap;gap:4px;margin-bottom:8px}
.profile-card .tg{display:inline-block;background:#e8f0fe;color:#4a6fa5;font-size:11px;padding:2px 8px;border-radius:4px}
.profile-card .bar{height:6px;background:#e0e0e0;border-radius:3px;margin:3px 0 8px}
.profile-card .bar-inner{height:6px;background:#667eea;border-radius:3px}
.loading{color:#999;font-style:italic;text-align:center;padding:12px}
</style>
</head>
<body>
<div class="header">
  <h1>Hermes Edu — 教学管理平台</h1>
  <nav>
    <button onclick="showTab('board')" id="nav-board" class="on">看板</button>
    <button onclick="showTab('chat')" id="nav-chat">AI 对话</button>
    <button onclick="showTab('cron')" id="nav-cron">定时任务</button>
    <button onclick="showTab('profile')" id="nav-profile">学生画像</button>
  </nav>
</div>
<div class="container">

<!-- ============ Panel: Board ============ -->
<div class="panel on" id="panel-board">
<div class="stats">
  <div class="stat"><div class="n" id="sn-backlog" style="color:#8b8b8b">0</div><div class="l">待处理</div></div>
  <div class="stat"><div class="n" id="sn-in_progress" style="color:#4a90d9">0</div><div class="l">进行中</div></div>
  <div class="stat"><div class="n" id="sn-review" style="color:#f0a040">0</div><div class="l">待审核</div></div>
  <div class="stat"><div class="n" id="sn-done" style="color:#5cb85c">0</div><div class="l">已完成</div></div>
</div>
<div class="actions">
  <input id="new-title" placeholder="任务标题，如：给张三出5道循环练习题" onkeydown="if(event.key==='Enter')createTask()">
  <input id="new-desc" placeholder="补充说明（可选）" style="max-width:220px">
  <button class="btn-primary" onclick="createTask()">+ 创建任务 (AI 执行)</button>
</div>
<div class="board" id="board"></div>
</div>

<!-- ============ Panel: Chat ============ -->
<div class="panel" id="panel-chat">
<div class="chat-toolbar">
  <select id="chat-role" onchange="switchRole()">
    <option value="student">学生视角</option>
    <option value="teacher">教师视角</option>
    <option value="parent">家长视角</option>
  </select>
  <input id="chat-student" placeholder="学生姓名(可选)" style="width:120px;padding:5px 8px;border:1px solid #d9d9d9;border-radius:4px;font-size:12px">
  <span style="font-size:11px;color:#888">/code-reviewer /project-guide 等斜杠命令切换技能</span>
</div>
<div class="chat-box" id="chat-box"><div class="chat-msg a">你好！我是编程猫 AI 教学助手。<br><br>选择角色后即可开始对话：<br>• <b>学生</b> — 解答编程问题、代码指导<br>• <b>教师</b> — 学情分析、练习生成、看板管理<br>• <b>家长</b> — 学习报告、亲子建议<br><br>试试输入：<b>帮我设计一道Python for循环练习题</b></div></div>
<div class="chat-input">
  <textarea id="chat-input" placeholder="输入你的问题..." onkeydown="if(event.key==='Enter'&&!event.shiftKey){event.preventDefault();sendChat()}"></textarea>
  <button onclick="sendChat()">发送</button>
</div>
</div>

<!-- ============ Panel: Cron ============ -->
<div class="panel" id="panel-cron">
<div class="cron-list" id="cron-list"><div class="loading">加载中...</div></div>
</div>

<!-- ============ Panel: Profile ============ -->
<div class="panel" id="panel-profile">
<div class="actions">
  <button class="btn-primary" onclick="loadProfiles()">刷新学生列表</button>
</div>
<div id="profile-list"><div class="loading">点击刷新加载学生画像</div></div>
</div>

</div><!-- .container -->

<div class="modal" id="modal"><div class="modal-inner" id="modal-inner"></div></div>

<script>
const COLS=['backlog','in_progress','review','done'];
const NAMES={backlog:'待处理',in_progress:'进行中',review:'待审核',done:'已完成'};
let curTab='board';

async function api(url,o={}){
  o.headers={'Content-Type':'application/json',...(o.headers||{})};
  if(o.body&&typeof o.body==='object')o.body=JSON.stringify(o.body);
  let r=await fetch(url,o);
  if(!r.ok){let e=await r.text();throw new Error(e)}
  return r.json();
}

// ── Board ──
async function refreshBoard(){
  let d=await api('/api/board/tasks');
  let c=d.stats.by_status;
  COLS.forEach(k=>document.getElementById('sn-'+k).textContent=c[k]||0);
  let tasks=d.tasks||[];
  document.getElementById('board').innerHTML=COLS.map(col=>{
    let ts=tasks.filter(t=>t.status===col);
    return '<div class="col"><h3>'+NAMES[col]+' <span class="cnt">'+ts.length+'</span></h3>'+
      ts.map(t=>{
        let tplTag=t.template?'<span class="tag">'+t.template+'</span>':'';
        return '<div class="task" onclick="detail(\''+t.id+'\')"><div class="t">'+esc(t.title)+'</div>'+
          '<div class="m">'+tplTag+'<span>'+(t.assignee==='ai-worker'?'AI执行':esc(t.assignee))+'</span><span class="p '+(t.priority>=7?'hi':t.priority>=4?'mid':'lo')+'">P'+t.priority+'</span></div></div>';
      }).join('')
    +'</div>';
  }).join('');
}

async function createTask(){
  let title=document.getElementById('new-title').value.trim();
  if(!title)return alert('请输入标题');
  await api('/api/board/tasks',{method:'POST',body:{
    title,description:document.getElementById('new-desc').value,
    assignee:'ai-worker'}});
  document.getElementById('new-title').value='';document.getElementById('new-desc').value='';
  refreshBoard();
}

async function detail(id){
  let d=await api('/api/board/tasks');
  let t=d.tasks.find(x=>x.id===id);if(!t)return;
  let m=document.getElementById('modal');
  document.getElementById('modal-inner').innerHTML=
    '<h3>'+esc(t.title)+'</h3>'+
    '<p><b>状态:</b> '+NAMES[t.status]+' | <b>执行:</b> '+(t.assignee==='ai-worker'?'AI执行':esc(t.assignee))+' | <b>优先级:</b> P'+t.priority+'</p>'+
    (t.template?'<p><b>模板:</b> '+esc(t.template)+'</p>':'')+
    '<p><b>描述:</b> '+esc(t.description||'(无)')+'</p>'+
    (t.result?'<p><b>结果:</b> <pre style="font-size:11px;white-space:pre-wrap;max-height:200px;overflow-y:auto">'+esc(t.result)+'</pre></p>':'')+
    (t.feedback?'<p><b>反馈:</b> '+esc(t.feedback)+'</p>':'')+
    '<p style="font-size:11px;color:#999">创建: '+(t.created_at||'')+' | 更新: '+(t.updated_at||'')+'</p>'+
    '<div class="modal-btns">'+
    (t.status==='backlog'?'<button class="btn-success" onclick="doAct(\''+id+'\',\'claim\')">认领</button>':'')+
    (t.status==='in_progress'?'<button class="btn-success" onclick="doAct(\''+id+'\',\'complete\')">完成</button>':'')+
    (t.status==='review'?'<button class="btn-success" onclick="doAct(\''+id+'\',\'approve\')">通过</button><button class="btn-danger" onclick="doAct(\''+id+'\',\'reject\')">驳回</button>':'')+
    '<button class="btn-warning" onclick="closeModal()">关闭</button></div>';
  m.classList.add('on');
}

async function doAct(id,type){
  let url='/api/board/tasks/'+id;
  if(type==='claim'){await api(url+'/claim',{method:'POST'});}
  else if(type==='complete'){
    let result=prompt('请输入任务执行结果（如：已生成5道练习题、已分析完毕等）:','任务已执行完成');
    if(result===null)return; // user cancelled
    await api(url+'/complete',{method:'POST',body:{result:result}});
  }
  else if(type==='approve')await api(url+'/approve',{method:'POST'});
  else if(type==='reject'){
    let fb=prompt('请输入驳回原因:','需要修改');
    if(fb===null)return;
    await api(url+'/reject',{method:'POST',body:{feedback:fb}});
  }
  closeModal();refreshBoard();
}
function closeModal(){document.getElementById('modal').classList.remove('on');}

// ── Chat ──
function switchRole(){
  let role=document.getElementById('chat-role').value;
  document.getElementById('chat-box').innerHTML+='<div class="chat-msg a loading">已切换到<b>'+role+'</b>视角</div>';
}

async function sendChat(){
  let inp=document.getElementById('chat-input'),prompt=inp.value.trim();
  if(!prompt)return;
  let box=document.getElementById('chat-box');
  let role=document.getElementById('chat-role').value;
  let student=document.getElementById('chat-student').value.trim();
  box.innerHTML+='<div class="chat-msg u">['+role+'] '+esc(prompt)+'</div>';
  box.innerHTML+='<div class="chat-msg a loading">思考中...</div>';
  inp.value='';box.scrollTop=box.scrollHeight;
  try{
    let d=await api('/api/agent/chat',{method:'POST',body:{prompt,role,student_name:student}});
    let loaders=box.querySelectorAll('.loading');loaders.forEach(l=>l.remove());
    box.innerHTML+='<div class="chat-msg a">'+esc(d.response)+'</div>';
  }catch(e){
    let loaders=box.querySelectorAll('.loading');loaders.forEach(l=>l.remove());
    box.innerHTML+='<div class="chat-msg a" style="color:#d9534f">错误: '+esc(e.message)+'</div>';
  }
  box.scrollTop=box.scrollHeight;
  if(curTab==='board')refreshBoard();
}

// ── Cron ──
async function loadCron(){
  let d=await api('/api/cron/jobs');
  let jobs=d.jobs||[];
  document.getElementById('cron-list').innerHTML=jobs.map(j=>'<div class="cron-item">'+
    '<div class="ci-left"><div class="ci-name">'+esc(j.name)+'</div>'+
    '<div class="ci-meta">'+esc(j.schedule)+' | '+esc(j.description||'')+' | 运行'+j.run_count+'次 | '+(j.last_run_at?'上次:'+j.last_run_at:'未运行')+' | '+(j.last_status||'')+'</div></div>'+
    '<button class="btn-primary" style="font-size:11px;padding:5px 12px" onclick="triggerCron(\''+j.id+'\')">立即执行</button>'+
  '</div>').join('');
}

async function triggerCron(id){
  let btn=event.target;
  btn.disabled=true; btn.textContent='执行中...';
  try{
    await api('/api/cron/trigger/'+id,{method:'POST'});
    btn.textContent='已触发';
    // 等2秒后刷新列表看结果
    setTimeout(loadCron,2000);
  }catch(e){
    alert('触发失败: '+e.message);
    btn.disabled=false; btn.textContent='立即执行';
  }
}

// ── Profile ──
async function loadProfiles(){
  let d=await api('/api/profiles');
  let students=d.students||[];
  if(!students.length){document.getElementById('profile-list').innerHTML='<div class="loading">暂无学生画像</div>';return}
  let html='';
  for(let s of students){
    try{
      let p=await api('/api/profile/'+s);
      html+='<div class="profile-card"><h4>'+esc(s)+'</h4><div class="tags">';
      for(let dim in p.tags){
        let tags=p.tags[dim];
        for(let tv in tags){
          if(tags[tv]>0.2)html+='<span class="tg">'+dim+':'+tv+' ('+Math.round(tags[tv]*100)+'%)</span>';
        }
      }
      html+='</div>';
      if(Object.keys(p.knowledge).length){
        html+='<div style="font-size:11px;color:#888">知识点: ';
        for(let k in p.knowledge){
          let v=p.knowledge[k];
          html+='<span style="margin-right:8px">'+k+' <div class="bar" style="display:inline-block;width:60px"><div class="bar-inner" style="width:'+Math.round(v*100)+'%"></div></div> '+Math.round(v*100)+'%</span>';
        }
        html+='</div>';
      }
      html+='</div>';
    }catch(e){}
  }
  document.getElementById('profile-list').innerHTML=html||'<div class="loading">无数据</div>';
}

// ── Tab switching ──
function showTab(tab){
  curTab=tab;
  ['board','chat','cron','profile'].forEach(t=>{
    document.getElementById('panel-'+t).classList.toggle('on',t===tab);
    document.getElementById('nav-'+t).classList.toggle('on',t===tab);
  });
  document.getElementById('chat-student').style.display=tab==='chat'?'inline':'none';
  if(tab==='board')refreshBoard();
  if(tab==='cron')loadCron();
  if(tab==='profile')loadProfiles();
}

function esc(s){return(s||'').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');}

// Init
refreshBoard();
</script>
</body>
</html>"""
