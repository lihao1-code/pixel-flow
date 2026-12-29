'use strict';

// Preserve PostgreSQL's microseconds even when two starts share a millisecond.
function replayEvents(batches) {
  const events = [];
  for (const batch of batches) {
    for (const image of batch.images) {
      const stamp = image.started_at;
      if (!image.worker_id || !stamp || !Number.isFinite(Date.parse(stamp))) continue;
      const fraction = (stamp.match(/\.(\d+)/)?.[1] || '').padEnd(6, '0');
      const us = Date.parse(stamp) * 1000 + Number(fraction.slice(3, 6));
      const priority = image.priority ?? batch.params?.priority;
      events.push({...image, us, batch:batch.id,
        priority:['high','normal','low'].includes(priority) ? priority : 'unknown'});
    }
  }
  return events.sort((a,b)=>a.us-b.us || a.id.localeCompare(b.id));
}

const replaySelection = new Set();
const tr = (zh,en)=>document.documentElement.lang==='en' ? en : zh;
function priorityLabel(p){
  return ({high:tr('高','High'),normal:tr('普通','Normal'),low:tr('低','Low')})[p] || tr('未知','Unknown');
}
function updateReplaySelection(){
  $('#selectedReplay').disabled=!replaySelection.size;
  $('#selectionHint').textContent=tr('勾选已结束批次 · 已选 ','Finished batches · Selected ')+replaySelection.size+' / 10';
}

function initReplay(){
  const dialog=$('#replay'), history=$('#historyDialog');
  let timer, generation=0;
  const stop=()=>{ clearInterval(timer); timer=null; };
  dialog.addEventListener('close',()=>{stop();generation++;dialog.replaceChildren();});
  history.addEventListener('close',()=>{replaySelection.clear();updateReplaySelection();});
  $('#historyButton').addEventListener('click',updateReplaySelection);
  $('#multiReplay').onclick=()=>$('#historyButton').click();
  $('#batchReplay').onclick=()=>{if(state.batch)open([state.batch.id]);};
  $('#historyList').addEventListener('change',e=>{
    const id=e.target.dataset.pick;
    if(!id)return;
    if(!e.target.checked)replaySelection.delete(id);
    else if(replaySelection.size<10)replaySelection.add(id);
    else {e.target.checked=false;alert(tr('最多选择 10 个批次','Select up to 10 batches'));}
    updateReplaySelection();
  });
  $('#historyList').addEventListener('click',e=>{
    const id=e.target.closest('[data-replay]')?.dataset.replay;
    if(id)open([id]);
  });
  $('#selectedReplay').onclick=()=>open([...replaySelection]);

  async function open(ids){
    const token=++generation;
    stop();
    dialog.innerHTML=`<div class="dialog-heading"><div><div class="eyebrow">PIXELFLOW / WORKER</div>
      <h2 id="replayTitle">${tr('任务调度回放','Worker replay')}</h2></div>
      <button class="icon-button" aria-label="${tr('关闭','Close')}" id="closeReplay">×</button></div>
      <div id="replayBody">${tr('正在读取批次…','Loading…')}</div>`;
    $('#closeReplay').onclick=()=>dialog.close();
    dialog.showModal();
    const body=$('#replayBody');
    try{
      const batches=await Promise.all(ids.map(id=>api('/api/batches/'+id)));
      if(token!==generation || !dialog.open)return;
      if(batches.some(b=>!b.terminal)){
        body.textContent=tr('仍有批次未结束，请处理完成后再回放。','Wait for all selected batches to finish.');
        return;
      }
      const events=replayEvents(batches);
      if(!events.length){
        body.textContent=tr('没有可回放的 Worker 开始记录。上传校验失败的图片未进入处理。','No recorded starts. Invalid uploads do not reach a worker.');
        return;
      }
      render(body,batches,events);
    }catch(err){
      if(token===generation)body.textContent=tr('读取失败，请重新打开任务历史。','Refresh history. ')+err.message;
    }
  }

  function render(body,batches,events){
    const total=events.length, skipped=batches.reduce((n,b)=>n+b.images.length,0)-total;
    const workers=[...new Set(events.map(x=>x.worker_id))].sort();
    const levels=['high','normal','low','unknown'].filter(p=>events.some(x=>x.priority===p));
    const sameTime=events.some((x,i)=>i && x.us===events[i-1].us);
    body.innerHTML=`<div class="rp-caption">${batches.length}${tr(' 个批次',' batches')} · ${workers.length} Worker · ${tr('按实际处理开始时间排序，非完成顺序','Sorted by recorded start time')}
      ${skipped?' · '+skipped+tr(' 张缺少开始记录，已跳过',' skipped without start records'):''}
      ${sameTime?tr(' · 同时刻按图片 ID 排列',' · Ties ordered by image ID'):''}</div>
      <div class="rp-stats">${levels.map(p=>`<div class="rp-${p}">${priorityLabel(p)} <b id="num-${p}"></b></div>`).join('')}</div>
      <div class="rp-toolbar"><strong id="rpStep"></strong>
        <button id="rpReset">${tr('从头','Reset')}</button><button id="rpPrev">${tr('上一步','Back')}</button>
        <button id="rpPlay"></button><button id="rpNext">${tr('下一步','Next')}</button>
        <select id="rpSpeed" aria-label="${tr('每步间隔','Step interval')}">
          <option value="2000">2 s</option><option value="1200" selected>1.2 s</option><option value="500">0.5 s</option><option value="200">0.2 s</option>
        </select></div>
      <input type="range" min="0" max="${total}" value="0" id="rpSeek" aria-label="${tr('回放进度','Progress')}">
      <div id="rpInfo"></div><div class="rp-lanes"></div>
      <p class="rp-caption">${tr('数字是所选批次中的全局开始序号。点击色块查看图片信息，浅色表示尚未播到。每步等间隔，不代表原始耗时。','Numbers are start positions across selected batches. Click a tile to inspect. Faded tiles are upcoming. Playback uses fixed intervals.')}</p>`;
    const area=$('.rp-lanes');
    const chips=[];
    const lanes=workers.map((id,i)=>{
      const lane=document.createElement('section');
      const indexes=events.flatMap((x,k)=>x.worker_id===id?[k]:[]);
      lane.innerHTML=`<div class="rp-head"><strong>Worker ${i+1}</strong><code>${esc(id)}</code><span></span></div><div class="rp-grid"></div>`;
      const grid=lane.querySelector('.rp-grid');
      for(const k of indexes){
        const x=events[k], chip=document.createElement('button');
        chip.className='rp-'+x.priority;
        chip.textContent=(k+1)+' · '+priorityLabel(x.priority);
        chip.title=x.original_name;
        chip.onclick=()=>jump(k+1);
        grid.append(chip);chips[k]=chip;
      }
      area.append(lane);
      return {indexes,count:lane.querySelector('span')};
    });
    const play=$('#rpPlay'), seek=$('#rpSeek'), speed=$('#rpSpeed');
    let n=0;
    function paint(pos){
      n=Math.max(0,Math.min(pos,total));
      if(n===total)stop();
      seek.value=n;
      $('#rpStep').textContent=n+' / '+total;
      play.textContent=timer?tr('暂停','Pause'):n===total?tr('重播','Replay'):tr('播放','Play');
      $('#rpPrev').disabled=!n;
      $('#rpNext').disabled=n===total;
      for(const p of levels){
        const indexes=events.filter(x=>x.priority===p);
        $('#num-'+p).textContent=events.slice(0,n).filter(x=>x.priority===p).length+' / '+indexes.length;
      }
      for(const lane of lanes)lane.count.textContent=lane.indexes.filter(i=>i<n).length+' / '+lane.indexes.length;
      chips.forEach((chip,k)=>{
        chip.classList.toggle('future',k>=n);
        chip.classList.toggle('now',k===n-1);
      });
      const x=events[n-1], info=$('#rpInfo');
      if(!x){info.textContent=tr('点击播放或下一步，查看每张图片由哪个 Worker 处理。','Play or step through the recorded starts.');return;}
      const stamp=time(x.started_at)+'.'+String(x.us%1000000).padStart(6,'0');
      info.innerHTML=`<strong>Worker ${workers.indexOf(x.worker_id)+1} · ${priorityLabel(x.priority)} · ${esc(x.original_name)}</strong>
        <small>${esc(stamp)} · ${tr('批次','Batch')} ${esc(x.batch.slice(0,8))} · ${tr('图片','Image')} ${esc(x.id.slice(0,8))} · ${x.status==='failed'?tr('失败','Failed'):tr('成功','Success')} · ${x.duration_ms==null?'—':esc(x.duration_ms)+' ms'}</small>`;
      const chip=chips[n-1], box=area.getBoundingClientRect(), rect=chip.getBoundingClientRect();
      if(rect.top<box.top || rect.bottom>box.bottom)area.scrollTop+=rect.top-box.top-box.height/2;
    }
    function jump(pos){stop();paint(pos);}
    function start(){
      stop();
      timer=setInterval(()=>paint(n+1),Number(speed.value));
      paint(n===total?1:n+1);
    }
    play.onclick=()=>timer?jump(n):start();
    $('#rpReset').onclick=()=>{jump(0);area.scrollTop=0;};
    $('#rpPrev').onclick=()=>jump(n-1);
    $('#rpNext').onclick=()=>jump(n+1);
    seek.oninput=()=>jump(Number(seek.value));
    speed.onchange=()=>{if(timer){stop();timer=setInterval(()=>paint(n+1),Number(speed.value));}};
    paint(0);
  }
}
if(typeof document!=='undefined')initReplay();
if(typeof module!=='undefined')module.exports={replayEvents};
