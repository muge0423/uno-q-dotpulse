'use strict';
const byId = id => document.getElementById(id);
const states = {
  idle: ['待機', '等待 Dot 回報下一個任務。', '藍燈短閃'],
  thinking: ['工作中', 'Dot 正在處理任務。', '紫燈閃爍'],
  decision: ['等待決定', '請回到 Dot 的對話查看問題並回覆。', '黃燈快閃'],
  done: ['完成', 'Dot 已回報完成，請到對話查看結果。', '綠燈常亮'],
  error: ['異常', 'Dot 回報任務異常，請到對話查看原因。', '紅燈常亮']
};
const dots = Array.from({length:104}, () => byId('grid').appendChild(document.createElement('b')));
const entries = Array.from(document.querySelectorAll('[data-id]'));
let previousList = '';
function replyLabel(t) {
  if (!t?.target_count) return null;
  if (t.state==='decision') return '待你確認';
  if (t.state==='thinking') return t.reason?'處理中':'等待回覆';
  return null;
}
function renderTasks(s,live) {
  const tasks = s?.tasks || [];
  const queue = s?.queue || [];
  const current = live && tasks.find(t=>t.task_id===s.display_task_id);
  const signature = JSON.stringify([tasks,queue,s?.display_task_id,live]);
  if (signature===previousList) return;
  previousList = signature;
  byId('current').textContent = current ? '#'+current.number+'　'+current.name : 'DOT　/　目前狀態';
  const active = tasks.filter(t=>t.active);
  const archived = tasks.filter(t=>!t.active).sort((a,b)=>b.updated-a.updated);
  const waiting = queue.filter(id=>id!==current?.task_id).length;
  const counts = [active.filter(t=>t.state!=='done').length+' 項未結束'];
  if(current?.state==='done') counts.push('完成通知播放中');
  if(waiting) counts.push(waiting+' 項通知待播');
  byId('count').textContent = live ? counts.join('　·　') : '等待重新連線';
  function span(style,value){
    const node=document.createElement('span');
    node.className=style;
    node.textContent=value;
    return node;
  }
  function row(t){
    const el=document.createElement('div');
    const selected=current && current.task_id===t.task_id;
    el.className='task'+(selected?' live':'');
    const when=new Date(t.updated*1000).toLocaleTimeString('zh-TW',{hour12:false});
    const position=queue.indexOf(t.task_id);
    const status=span('task-state',replyLabel(t) || (t.state==='idle'?'已取消':states[t.state][0]));
    status.dataset.id=t.state;
    status.prepend(document.createElement('i'));
    const detail=t.state==='decision' && t.reason ? (t.reason==='full'?'已收齊':'已到期') :
      t.decision_action==='ack'?'已確認':t.decision_action==='process'?'已同意處理':'';
    const meta=(detail?detail+'　':'')+(selected?'燈板顯示中':position>=0?'完成佇列第 '+(position+1)+' 項':when);
    const title = span('title',t.name);
    if(t.target_count){
      title.append(span('tally','　回覆 '+t.received+' / '+t.target_count));
      const bar = document.createElement('progress');
      bar.max=t.target_count;
      bar.value=t.received;
      bar.setAttribute('aria-label',t.name+' 已收到的回覆');
      title.append(bar);
    }
    el.append(span('num','#'+t.number),title,span('meta',meta),status);
    return el;
  }
  byId('list').replaceChildren(...active.map(row));
  if(!active.length)byId('list').append(span('empty',live?'目前沒有進行中的任務':'尚未取得任務清單'));
  byId('recent').hidden=!archived.length;
  byId('recent').querySelector('summary').textContent='近期紀錄（'+archived.length+'）';
  byId('history').replaceChildren(...archived.map(row));
}
function render(s) {
  const live = Boolean(s?.ok && s.connected && /^[0-7]{104}$/.test(s.frame) && Object.hasOwn(states,s.frame_state));
  renderTasks(s,live);
  const key = live ? s.frame_state : 'error';
  let [label,hint,color] = states[key];
  const task=live && s.tasks?.find(t=>t.task_id===s.display_task_id);
  if(replyLabel(task)){
    label=replyLabel(task);
    const n=task.received+' / '+task.target_count;
    if(key==='decision'){
      hint=task.reason==='deadline'?'已到期，收到 '+n+'。請回 Dot 確認或延期。':
        '已收到全部回覆（'+n+'）。請回 Dot 確認已閱或指定下一步。';
    }else if(task.reason){
      hint='你已同意處理，Dot 正在執行後續工作。';
    }else{
      const left=Math.max(0,Math.ceil(task.deadline-s.board_time));
      const duration=(left>=3600?Math.floor(left/3600)+' 小時 ':'')+Math.floor(left%3600/60)+' 分 '+left%60+' 秒';
      hint='已收到 '+n+'。距截止還有 '+duration+'。';
    }
  }else if(task?.decision_action==='ack' && key==='done'){
    hint='已確認通知，任務已結束。';
  }
  byId('link').dataset.live = live ? 'yes' : 'no';
  byId('link').textContent = live ? 'UNO Q 已連線' : 'UNO Q 未連線';
  if (byId('name').textContent !== label) byId('name').textContent = label;
  const detail = live ? hint : '收不到板端畫面。請檢查 USB 連線並重新啟動 DotPulse。';
  if (byId('hint').textContent !== detail) byId('hint').textContent = detail;
  byId('seq').textContent = live ? 'MCU 序號 '+s.seq : '無有效回執';
  const rgb = live && s.rgb?.ok && s.rgb.state===key;
  byId('color').textContent = rgb ? color : live ? 'RGB 尚未確認' : '暫停顯示';
  byId('led').style.background = rgb ? 'rgb('+s.rgb.readback.map(x=>x?255:36).join(',')+')' : '#78928c';
  entries.forEach(el => live && el.dataset.id===key ? el.setAttribute('aria-current','true') : el.removeAttribute('aria-current'));
  dots.forEach((el,i) => el.style.setProperty('--intensity',live ? Number(s.frame[i])/7 : 0));
}
async function poll() {
  const controller = new AbortController();
  const timeout = setTimeout(()=>controller.abort(),4500);
  try {
    const response = await fetch('/api/status',{cache:'no-store',signal:controller.signal});
    render(response.ok ? await response.json() : null);
  } catch { render(null); }
  finally {
    clearTimeout(timeout);
    setTimeout(poll,document.hidden?1800:320);
  }
}
poll();
