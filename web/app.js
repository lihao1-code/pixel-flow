'use strict';
const $ = s => document.querySelector(s);
const labels = {pending:'待入队',queued:'排队中',processing:'处理中',succeeded:'已完成',failed:'失败',partial:'部分失败',validating:'校验中',interrupted:'上传中断'};
const state = {files:[], batch:null, timer:null, selected:null, historyPage:1};
const esc = s => String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const size = n => n==null?'—':(n/1000).toFixed(3)+' KB';
const time = s => s ? new Date(s).toLocaleString('zh-CN',{hour12:false}) : '';
function message(text,ok=false){const el=$('#message');el.hidden=!text;el.textContent=text;el.classList.toggle('success',ok);}
async function api(path){const r=await fetch(path,{cache:'no-store'});let d;try{d=await r.json();}catch{throw new Error('服务器响应异常，请查看容器状态');}if(!r.ok)throw new Error(typeof d.detail==='string'?d.detail:'请求失败');return d;}
function selectFiles(list){
  const added=Array.from(list);if(state.files.length+added.length>20){message('每批最多 20 张图片，请减少后再选择。');return;}
  state.files.push(...added.map(file=>({file,priority:''})));renderFiles();message('');
}
const levels=['high','normal','low'];
function imageSelect(entry,i){
  const el=document.createElement('select');
  el.className='image-level';
  el.setAttribute('aria-label',(english?'Priority for ':'图片优先级 ')+(i+1)+' · '+entry.file.name);
  const def=$('#priority').value;
  el.add(new Option((english?'Auto · ':'默认 · ')+priorityLabel(def),''));
  for(const level of levels)el.add(new Option(priorityLabel(level),level));
  el.value=entry.priority;
  el.dataset.level=entry.priority||def;
  el.onchange=()=>{
    entry.priority=el.value;
    el.dataset.level=entry.priority||$('#priority').value;
    levelSummary();
  };
  return el;
}
function levelSummary(){
  const current=state.files.map(x=>x.priority||$('#priority').value);
  $('#levelCounts').textContent=levels.map(level=>priorityLabel(level)+' '+current.filter(v=>v===level).length).join(' · ');
  $('#followDefault').disabled=!state.files.some(x=>x.priority);
  $('#levelTools').hidden=!state.files.length;
}
function refreshLevels(){
  document.querySelectorAll('.file-item .image-level').forEach((el,i)=>el.replaceWith(imageSelect(state.files[i],i)));
  levelSummary();
}
function clearLevels(){
  for(const entry of state.files)entry.priority='';
  refreshLevels();
}
$('#priority').addEventListener('change',refreshLevels);
$('#followDefault').addEventListener('click',clearLevels);
$('#language').addEventListener('click',refreshLevels);
function historyLevel(params){
  const values=new Set(params.image_priorities||[params.priority]);
  return values.size>1?(english?'Mixed priorities':'混合优先级'):priorityLabel([...values][0]);
}

let previews=[];
function renderFiles(){
  $('.upload-panel').classList.toggle('has-files',!!state.files.length);
  $('#clearFiles').hidden=$('.selection-heading').hidden=$('#fileList').hidden=!state.files.length;
  $('#fileCount').textContent=state.files.length+' / 20';
  previews.forEach(u=>URL.revokeObjectURL(u));
  previews=state.files.map(({file:f})=>/^(image\/(jpeg|png|webp))$/.test(f.type)&&f.size<=10485760?URL.createObjectURL(f):'');
  $('#selectionSummary').textContent=state.files.length?`已选择 ${state.files.length} 张图片`:'尚未选择图片';
  $('#selectionSize').textContent=state.files.length?`共 ${size(state.files.reduce((n,{file})=>n+file.size,0))}`:'';
  $('#fileList').innerHTML=state.files.length?state.files.map(({file:f},i)=>`<div class="file-item">${previews[i]?`<img class="thumb" loading="lazy" src="${previews[i]}" alt="">`:`<span class="file-icon">${esc(f.name.split('.').pop().slice(0,5).toUpperCase())}</span>`}<span class="file-name" title="${esc(f.name)}">${esc(f.name)}${f.size>10485760?' · 超过单张限制':''}</span><span class="file-size">${size(f.size)}</span><button class="remove-file" data-index="${i}" aria-label="移除 ${esc(f.name)}">×</button></div>`).join(''):'<div class="selection-empty">选择图片后，在这里查看和移除文件。</div>';
  document.querySelectorAll('.file-item .remove-file').forEach((b,i)=>b.before(imageSelect(state.files[i],i)));
  levelSummary();
}
$('#fileList').addEventListener('click',e=>{const b=e.target.closest('[data-index]');if(b){state.files.splice(Number(b.dataset.index),1);renderFiles();}});
$('#fileInput').addEventListener('change',e=>{selectFiles(e.target.files);e.target.value='';});
$('#dropzone').addEventListener('click',()=>$('#fileInput').click());
$('#dropzone').addEventListener('keydown',e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();$('#fileInput').click();}});
for(const name of ['dragenter','dragover'])$('#dropzone').addEventListener(name,e=>{e.preventDefault();$('#dropzone').classList.add('dragover');});
for(const name of ['dragleave','drop'])$('#dropzone').addEventListener(name,e=>{e.preventDefault();$('#dropzone').classList.remove('dragover');if(name==='drop')selectFiles(e.dataTransfer.files);});
$('#clearFiles').addEventListener('click',()=>{state.files=[];renderFiles();});
function formatChanged(){
  syncSettings();
  const fmt=$('#outputFormat').value,target=$('#compression').value==='target';
  $('#targetControls').hidden=$('#targetKB').disabled=!target;
  const box=$('#allowDownscale');
  if(!target) box.checked=false;
  box.disabled=!target;
  $('#priorityHint').classList.toggle('warning',box.checked);
  $('#priorityHint').textContent=box.checked?'如仍超标，将等比缩小最多 6 次，最终尺寸可能小于设定值。不会更换格式。':'严格保留所选尺寸，超出目标时仍可下载。';
  $('#qualityControls').hidden=target;
  $('#quality').disabled=target||fmt==='PNG';
  $('#qualityValue').textContent=fmt==='PNG'?'不适用':$('#quality').value;
  $('#qualityHint').textContent=fmt==='PNG'?'PNG 仅无损优化，无需指定质量。':'质量越高通常越清晰，文件也可能更大。';
  const note=fmt==='SOURCE'?'按每张原图的格式输出，PNG 仅无损编码。':fmt==='JPEG'?'透明区域将填充为白色。':fmt==='PNG'?'PNG 保留透明度，仅无损优化，不减色。':'WebP 保留透明背景。';
  $('#formatNote').textContent=note+(target?(fmt==='PNG'?'超标时可手动改用 WebP。':'每种尺寸最多试编码 9 次，不自动换格式。'):'文件大小以实测为准。');
}
let sizeChosen=false,formatChosen=false;
$('#compression').addEventListener('change',()=>{
  if($('#compression').value==='target'&&!formatChosen) $('#outputFormat').value='SOURCE';
  if($('#compression').value==='target'&&!sizeChosen){
    $('#resizeMode').value='original';
    resizeChanged();
  }
  formatChanged();
});
$('#allowDownscale').addEventListener('change',formatChanged);
$('#outputFormat').addEventListener('change',()=>{formatChosen=true;formatChanged();});$('#quality').addEventListener('input',formatChanged);
function resizeChanged(){
  const stretch = $('#resizeMode').value === 'stretch';
  $('#originalHint').hidden=$('#resizeMode').value!=='original';
  $('#edgeFields').hidden = $('#longEdge').disabled = $('#resizeMode').value!=='target_edge';
  $('#stretchFields').hidden = $('#targetWidth').disabled = $('#targetHeight').disabled = !stretch;
  const pixels = $('#targetWidth').valueAsNumber * $('#targetHeight').valueAsNumber;
  $('#targetHeight').setCustomValidity(stretch && pixels > 16000000 ? '宽度 × 高度不能超过 1600 万像素' : '');
}
$('#resizeMode').addEventListener('change',()=>{sizeChosen=true;resizeChanged();});
$('#longEdge').addEventListener('input',()=>{sizeChosen=true;});
for(const field of ['#targetWidth','#targetHeight']) $(field).addEventListener('input',()=>{sizeChosen=true;resizeChanged();});
resizeChanged();
$('#parameters').addEventListener('submit',e=>{
  e.preventDefault();if(!state.files.length){message('请先选择至少一张图片。');$('#dropzone').focus();return;}
  if(state.files.reduce((n,{file})=>n+file.size,0)>=104857600){message('整个上传请求最多 104857.6 KB，且包含表单开销，请减少图片。');return;}
  const resize_mode = $('#resizeMode').value;
  const dimensions = resize_mode === 'stretch'
    ? {width:$('#targetWidth').valueAsNumber,height:$('#targetHeight').valueAsNumber}
    : resize_mode==='target_edge'?{long_edge:$('#longEdge').valueAsNumber}:{};
  const params={priority:$('#priority').value,resize_mode,...dimensions,watermark:$('#watermark').value,output_format:$('#outputFormat').value,quality:Number($('#quality').value)};
  params.compression=$('#compression').value;
  if(params.compression==='target'){
    params.allow_downscale=$('#allowDownscale').checked;
    params.target_kb=$('#targetKB').valueAsNumber;
    delete params.quality;
  }
  if(state.files.some(x=>x.priority)){
    params.image_priorities=state.files.map(x=>x.priority||params.priority);
  }
  const form=new FormData();form.append('params',JSON.stringify(params));for(const {file:f} of state.files)form.append('files',f,f.name);
  const xhr=new XMLHttpRequest();xhr.open('POST','/api/batches');xhr.timeout=180000;
  $('.upload-panel').inert=true;$('#priority').disabled=$('#resetSettings').disabled=true;$('#submitButton').disabled=true;$('#batchReplay').disabled=true;message('');$('#uploadStatus').textContent='准备上传…';
  xhr.upload.onprogress=e=>{if(e.lengthComputable){const p=Math.round(e.loaded/e.total*100);$('#uploadStatus').textContent=p<100?`上传进度 ${p}%`:'文件已上传，正在校验并逐图入队…';}};
  const finished=()=>{$('.upload-panel').inert=false;$('#priority').disabled=$('#resetSettings').disabled=$('#submitButton').disabled=false;$('#batchReplay').disabled=!state.batch?.terminal;};
  xhr.onerror=()=>{finished();$('#uploadStatus').textContent='';message('连接中断。请先查看任务历史，避免重复提交同一批。');};
  xhr.ontimeout=()=>{finished();$('#uploadStatus').textContent='';message('请求超时。请先查看任务历史，确认是否已创建批次。');};
  xhr.onload=()=>{finished();let d;try{d=JSON.parse(xhr.responseText);}catch{message('上传响应异常，请查看任务历史或服务状态。');return;}if(xhr.status!==202){message(d.detail||'上传失败');$('#uploadStatus').textContent='';return;}$('#uploadStatus').textContent='批次已创建，可以继续选择下一批图片。';state.files=[];renderFiles();openBatch(d,false);$('#results').scrollIntoView({behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'instant':'smooth',block:'start'});};
  xhr.send(form);
});
function sizeLabel(p){
  if(p.resize_mode==='original') return '保持原始尺寸';
  if(p.resize_mode==='stretch') return '自定义 '+p.width+' × '+p.height+' px';
  if(p.resize_mode==='target_edge') return '目标长边 '+p.long_edge+' px';
  return '旧版长边上限 '+p.long_edge+' px（只缩小）';
}
function applyParams(p,restore){
  const legacy = !p.resize_mode || p.resize_mode==='long_edge';
  $('#batchSizing').textContent = '本批参数 · '+sizeLabel(p)+(legacy?'。上方设置仅用于新上传，旧结果保持不变。':'');
  if(p.compression==='target') $('#batchSizing').textContent+=' · 每张目标 ≤ '+p.target_kb+' KB'+(p.allow_downscale?' · 允许降低分辨率':' · 不额外缩小');
  if(legacy||!restore) return;
  if(!state.files.length)$('#priority').value=p.priority||'normal';
  sizeChosen=false;formatChosen=false;
  $('#allowDownscale').checked=false;
  $('#compression').value=p.compression||'quality';
  $('#targetKB').value=p.target_kb??200;
  $('#resizeMode').value=p.resize_mode;
  if(p.resize_mode==='stretch'){
    $('#targetWidth').value=p.width;
    $('#targetHeight').value=p.height;
  }else if(p.resize_mode==='target_edge') $('#longEdge').value=p.long_edge;
  resizeChanged();
  $('#watermark').value=p.watermark;$('#outputFormat').value=p.output_format;$('#quality').value=p.quality??80;formatChanged();}
function openBatch(d,restore=true){clearTimeout(state.timer);state.batch=d;state.selected=null;location.hash=d.id;try{localStorage.setItem('pixelflow.last',d.id);}catch{}applyParams(d.params,restore);renderBatch();system();}
function info(im,prefix){return im[prefix+'_width']==null?'—':`${im[prefix+'_width']} × ${im[prefix+'_height']}<small>${esc(im[prefix+'_format'])} · ${size(im[prefix+'_bytes'])}</small>`;}
function changeText(im){
  const diff=im.result_bytes-im.original_bytes;
  if(!diff) return '体积不变';
  const pct=Math.abs(diff)*100/im.original_bytes;
  return (diff<0?'体积减少 ':'体积增加 ')+(pct<0.05?'＜0.1':pct.toFixed(1))+'%';
}
function resultState(im){
  if(im.status==='failed') return '处理失败';
  if(im.status!=='succeeded') return labels[im.status];
  return im.encoding?.met==null?'处理成功':im.encoding.met?'处理成功且达标':'处理成功但未达标';
}
function compressionResult(im){
  if(im.status!=='succeeded') return '—';
  const e=im.encoding;
  let html=changeText(im);
  if(!e) return html;
  if(e.met!=null) html+='<small class="'+(e.met?'met-ok':'met-no')+'">目标 '+(e.target_bytes/1000)+' KB</small>';
  html+='<small>'+(e.copied?(e.met&&e.attempts===0?'原图已达标，无需压缩':'保留原文件'):e.quality==null?'无损编码':'质量 '+e.quality)+' · 编码 '+e.attempts+' 次</small>';
  if(e.reductions) html+='<small>从 '+e.requested_width+' × '+e.requested_height+' 缩小 '+e.reductions+' 次</small>';
  return html+(e.reason?'<small class="met-no">'+esc(e.reason)+'</small>':'');
}
function renderBatch(){
  const b=state.batch;$('#emptyResults').hidden=true;$('#batchContent').hidden=false;$('#batchState').textContent=labels[b.status];$('#batchId').textContent=b.id;$('#batchTime').textContent=time(b.created_at);
  $('#batchError').hidden=!b.error;$('#batchError').textContent=b.error||'';
  $('#progressText').textContent=`${b.done} / ${b.total} 张已结束`;$('#progressPercent').textContent=`${b.progress}%`;$('#progressBar').style.width=b.progress+'%';
  $('#statusCounts').innerHTML=`<span>排队 <b>${b.counts.queued+b.counts.pending}</b></span><span>处理中 <b>${b.counts.processing}</b></span><span>成功 <b>${b.counts.succeeded}</b></span><span>失败 <b>${b.counts.failed}</b></span>`;
  $('#statusCounts').insertAdjacentHTML('afterbegin','<strong>当前批次</strong>');
  if(b.params.compression==='target'){
    const missed=b.images.filter(i=>i.encoding?.met===false).length;
    $('#statusCounts').insertAdjacentHTML('beforeend','<span>大小未达标 <b>'+missed+'</b></span>');
  }
  renderMonitor();
  renderAssignments(b);
  const ok=b.images.filter(i=>i.status==='succeeded');
  if(ok.length){
    const sum=k=>ok.reduce((a,i)=>a+i[k],0);
    const delta=sum('original_bytes')-sum('result_bytes');
    $('#statusCounts').insertAdjacentHTML('beforeend','<span>成功图片合计'+(delta<0?'增加':'减少')+' '+size(Math.abs(delta))+'</span>');
  }
  $('#downloadZip').disabled=!(b.terminal&&b.counts.succeeded>0);
  $('#resultRows').innerHTML=b.images.map(im=>`<tr><td>${esc(im.original_name)}<small><span class="level-tag" data-level="${esc(im.priority)}">${priorityLabel(im.priority)}</span> ${esc(im.id.slice(0,8))}</small></td><td><span class="pill ${im.encoding?.met===false?"over-budget":im.status}">${resultState(im)}</span>${im.error?`<div class="error-detail">${esc(im.error)}</div>`:''}</td><td data-heading="${document.documentElement.lang==='en'?'Original':'原图'}">${info(im,'original')}</td><td data-heading="${document.documentElement.lang==='en'?'Output':'处理结果'}">${info(im,'result')}</td><td>${compressionResult(im)}</td><td><code>${im.worker_id?esc(im.worker_id):'—'}</code>${im.duration_ms!=null?`<small>${im.duration_ms} ms</small>`:''}</td><td class="row-actions">${im.status==='succeeded'?`<button data-preview="${im.id}">对比</button><a href="${im.result_url}?download=true">下载</a>`:'—'}</td></tr>`).join('');
  const chosen=b.images.find(x=>x.id===state.selected&&x.status==='succeeded')||b.images.find(x=>x.status==='succeeded');
  if(chosen)showComparison(chosen,false);else $('#comparison').hidden=true;
}
function showComparison(im,scroll){
  const changed=state.selected!==im.id;
  if(changed){$('#beforeImage').src=im.original_url;$('#afterImage').src=im.result_url;state.selected=im.id;}
  $('.wipe').hidden=im.original_width*im.result_height!==im.original_height*im.result_width;
  if(changed&&!$('.wipe').hidden){
    $('#wipeAfter').src=im.result_url;$('#wipeBefore').src=im.original_url;
    $('#wipeSlider').value=50;$('.wipe').style.setProperty('--edge','50%');
  }
  $('#comparison').hidden=false;$('#compareName').textContent=im.original_name;
  $('#beforeMeta').textContent=`${im.original_width} × ${im.original_height} · ${im.original_format} · ${size(im.original_bytes)}`;
  $('#afterMeta').textContent=`${im.result_width} × ${im.result_height} · ${im.result_format} · ${size(im.result_bytes)}`;
  $('#sizeChange').textContent=changeText(im)+' · '+resultState(im);
  if(im.encoding?.met!=null) $('#sizeChange').textContent+=' · 目标 '+im.encoding.target_bytes/1000+' KB'+(im.encoding.reason?' · '+im.encoding.reason:'');
  if(im.encoding?.copied&&im.encoding.attempts===0) $('#sizeChange').textContent+=' · 原图已达标，无需压缩';
  $('#singleDownload').href=im.result_url+'?download=true';
  if(scroll)$('#comparison').scrollIntoView({behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'instant':'smooth',block:'start'});
}
$('#resultRows').addEventListener('click',e=>{const b=e.target.closest('[data-preview]');if(b){const im=state.batch.images.find(x=>x.id===b.dataset.preview);if(im)showComparison(im,true);}});
$('#downloadZip').addEventListener('click',()=>{if(state.batch&&state.batch.terminal)location.href=`/api/batches/${state.batch.id}/download`;});
let snapshot=null;
function renderMonitor(){
  const d=snapshot;
  const sample=Date.parse(d?.sampled_at);
  const live=(d?.queue_ok?d.workers:[]).filter(w=>{
    const age=sample-Date.parse(w.heartbeat);
    // A heartbeat may be written while the API is reading the snapshot.
    return Number.isFinite(age) && age>=-1000 && age<=12000;
  }).sort((a,b)=>a.id.localeCompare(b.id));
  const values=[['全局等待',d?.queued_jobs],['确认处理中',d?.confirmed_busy],['累计成功',d?.totals?.succeeded],['累计失败',d?.totals?.failed]];
  $('#systemBadge').classList.toggle('available',!!live.length);
  $('#queues').innerHTML=['high','normal','low'].map((p,i)=>'<span class="'+p+'">'+['高优先级','普通优先级','低优先级'][i]+' <b>'+(d?.queues?.[p]??'—')+'</b></span>').join('');
  $('#metrics').innerHTML=values.map(([title,n])=>'<div>'+title+'<strong>'+(n??'—')+'</strong></div>').join('');
  $('#liveScope').textContent=live.length?'近期心跳 '+live.length+' 个 · 编号按当前 ID 排序':'暂无近期心跳';
  $('#workers').innerHTML=live.map((w,index)=>{
    const status=w.state, job=w.current;
    const task=job?'批次 '+job.batch_id.slice(0,8)+' · '+job.original_name+' · '+job.id.slice(0,8):status==='idle'?'无当前任务':'任务尚未确认';
    return '<div class="worker-line"><strong>Worker-'+(index+1)+'</strong><code>'+esc(w.id)+'</code><b class="'+status+'">'+({busy:'处理中',idle:'空闲',unknown:'状态未知'}[status])+'</b><span>'+esc(task)+'</span></div>';
  }).join('')||'<p class="watch-hint">暂无可确认的实时节点，状态未知。</p>';
  $('#sampleTime').textContent=d?.queue_ok?'采样 '+time(d.sampled_at)+' · 每 2 秒刷新':'队列状态未知 · 正在重试';
  $('#systemBadge').textContent=live.length?live.length+' Worker · '+d.queued_jobs+' 张等待':d?.queue_ok?'Worker 状态未知 · '+d.queued_jobs+' 张等待':'队列状态未知';
}

function renderAssignments(batch){
  $('#batchReplay').disabled=!batch.terminal || $('#submitButton').disabled;
  $('#batchReplay').title=batch.terminal?'':'批次结束后可回放';
  const groups=new Map();
  for(const img of batch.images){
    if(!img.worker_id) continue;
    const entry=groups.get(img.worker_id)||{ok:0,failed:0,processing:0};
    if(img.status==='succeeded') entry.ok++;
    if(img.status==='failed') entry.failed++;
    if(img.status==='processing') entry.processing++;
    groups.set(img.worker_id,entry);
  }
  $('#assignmentTitle').textContent=batch.terminal?'历史批次分工':'本批分工';
  $('#workerScope').textContent='批次 '+batch.id.slice(0,8)+' · 已结束 '+batch.done+' / '+batch.total+' 张（含失败）';
  $('#batchWorkers').innerHTML=[...groups].sort(([a],[b])=>a.localeCompare(b)).map(([id,g])=>{
    const done=g.ok+g.failed;
    return '<div class="assignment-line"><code>'+esc(id)+'</code><strong>完成 '+done+' 张</strong><span>成功 '+g.ok+' · 失败 '+g.failed+(g.processing?' · 处理记录 '+g.processing:'')+'</span><div class="progress-track"><div style="width:'+100*done/batch.total+'%"></div></div></div>';
  }).join('')||'<p class="watch-hint">本批暂无节点领取记录。</p>';
  const unassigned=batch.images.filter(i=>!i.worker_id&&i.status==='failed').length;
  $('#assignmentNote').textContent='按本批单图记录汇总，节点 ID 仅代表当时的分工，不表示当前在线。'+(unassigned?'另有 '+unassigned+' 张在分配前失败。':'');
}
let sequence=0;
async function system(){
  clearTimeout(state.timer);
  const epoch=++sequence, id=state.batch?.id;
  async function read(path){
    try{
      const r=await fetch(path,{cache:'no-store',signal:AbortSignal.timeout(4500)});
      return r.ok?await r.json():null;
    }catch{return null;}
  }
  // Publish both samples together. Neither request can overwrite a newer selection.
  const active=id&&!state.batch.terminal;
  const [metrics,batch]=await Promise.all([read('/api/system'),active?read('/api/batches/'+id):null]);
  if(epoch!==sequence)return;
  snapshot=metrics;
  if(!metrics){$('#space').textContent='存储状态未知';$('#ttl').textContent='';}
  if(metrics?.free_bytes!=null){
    $('#space').textContent='可用空间 '+(metrics.free_bytes/1073741824).toFixed(1)+' GiB';
    $('#ttl').textContent=metrics.retention_hours?'完成 '+metrics.retention_hours+' 小时后自动清理':'自动清理已关闭';
  }
  if(batch){
    state.batch=batch;
    renderBatch();
  }else renderMonitor();
  if(active&&!batch)$('#sampleTime').textContent='批次刷新失败，显示上次结果 · 正在重试';
  state.timer=setTimeout(system,2000);
}
document.addEventListener('visibilitychange',()=>{
  if(!document.hidden){snapshot=null;renderMonitor();system();}
});
let historyRequest=0;
async function loadHistory(){
  const request=++historyRequest;
  $('#historyList').textContent='正在读取任务历史…';
  $('#previousHistory').disabled=$('#nextHistory').disabled=true;
  try{
    const d=await api('/api/batches?page='+state.historyPage);
    if(request!==historyRequest)return;
    $('#historyList').innerHTML=d.items.length?d.items.map(b=>`<div class="batchRow"><input type="checkbox" data-pick="${b.id}" aria-label="选择批次 ${b.id.slice(0,8)}" ${replaySelection.has(b.id)?'checked':''}><button class="history-item" data-batch="${b.id}"><strong>${time(b.created_at)} · ${b.total} 张 · ${historyLevel(b.params)}</strong><small>成功 ${b.succeeded} · 失败 ${b.failed} · ${esc(sizeLabel(b.params))} · ${b.params.output_format==='SOURCE'?'跟随原图':b.params.output_format}${b.params.compression==='target'?' · '+b.params.target_kb+' KB/张':''}</small><small>${esc(b.id)}</small></button><button class="text-button" data-replay="${b.id}">回放</button><button class="removeBatch" data-remove="${b.id}">删除</button></div>`).join(''):'<p class="field-hint">还没有批次，上传后会显示在这里。</p>';$('#historyPage').textContent=`第 ${d.page} 页 / 共 ${Math.max(1,Math.ceil(d.total/20))} 页`;$('#previousHistory').disabled=d.page===1;$('#nextHistory').disabled=d.page*20>=d.total;}catch(e){if(request===historyRequest)$('#historyList').textContent=e.message;}}
$('#historyButton').addEventListener('click',()=>{state.historyPage=1;$('#historyDialog').showModal();loadHistory();});$('#closeHistory').addEventListener('click',()=>$('#historyDialog').close());
$('#previousHistory').addEventListener('click',()=>{if(state.historyPage>1){state.historyPage--;loadHistory();}});$('#nextHistory').addEventListener('click',()=>{state.historyPage++;loadHistory();});
$('#historyList').addEventListener('click',async e=>{const b=e.target.closest('[data-batch]');if(!b)return;try{openBatch(await api('/api/batches/'+b.dataset.batch));$('#historyDialog').close();$('#results').scrollIntoView({behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'instant':'smooth'});}catch(e){message(e.message);}});

// The native selects remain the single source of submitted values.
const syncSegments=[];
for(const [id,words] of [['outputFormat',['原格式','WebP','JPG','PNG']],['compression',['指定质量','目标文件大小']]]){
  const select=$('#'+id),label=$('label[for="'+id+'"]');
  const group=document.createElement('div');
  group.className='segments';
  group.setAttribute('role','group');
  label.id=id+'Label';
  group.setAttribute('aria-labelledby',label.id);
  select.after(group);
  select.hidden=true;
  const buttons=[...select.options].map((o,i)=>{
    const b=document.createElement('button');
    b.type='button';b.textContent=words[i];
    b.onclick=()=>{select.value=o.value;select.dispatchEvent(new Event('change',{bubbles:true}));};
    group.append(b);
    return b;
  });
  syncSegments.push(()=>buttons.forEach((b,i)=>b.setAttribute('aria-pressed',String(i===select.selectedIndex))));
}
function syncSettings(){
  syncSegments.forEach(fn=>fn());
  $('#quality').style.setProperty('--level',100*($('#quality').value-1)/94+'%');
}
syncSettings();
$('#resetSettings').onclick=()=>{
  $('#parameters').reset();
  clearLevels();
  sizeChosen=formatChosen=false;
  resizeChanged();formatChanged();
  $('#resetSettings').focus({preventScroll:true});
};
async function loadSample(i){
  const image=$('[data-scene="'+i+'"] img');
  await image.decode();
  const canvas=document.createElement('canvas');
  canvas.width=960;canvas.height=640;
  canvas.getContext('2d').drawImage(image,0,0);
  const format=['png','jpeg','webp'][i];
  const blob=await new Promise(resolve=>canvas.toBlob(resolve,'image/'+format,.92));
  if(!blob)throw Error('Sample');
  return new File([blob],['violet','sunset','lagoon'][i]+'.'+blob.type.split('/')[1],{type:blob.type});
}
$('.examples').onclick=async e=>{
  const item=e.target.closest('[data-scene]');
  if(!item&&!e.target.closest('#addAll'))return;
  try{selectFiles(await Promise.all((item?[Number(item.dataset.scene)]:[1,2,0]).map(loadSample)));}
  catch{message('示例加载失败，请选择本地图片。');}
};
for(const link of document.querySelectorAll('.topbar a[href^="#"]')){
  link.onclick=e=>{e.preventDefault();$(link.hash).scrollIntoView({behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'instant':'smooth'});};
}
new IntersectionObserver(([entry])=>{
  $('nav a[href="#monitor"]').classList.toggle('on',entry.isIntersecting);
  $('nav a[href="#studio"]').classList.toggle('on',!entry.isIntersecting);
},{threshold:.25}).observe($('#monitor'));

formatChanged();system();
let last=location.hash.slice(1);try{last=last||localStorage.getItem('pixelflow.last');}catch{}
if(last&&/^[0-9a-f-]{36}$/.test(last))api('/api/batches/'+last).then(d=>openBatch(d,false)).catch(()=>message('原批次暂不可访问，可在任务历史中重新查找。'));

$('#wipeSlider').oninput=e=>$('.wipe').style.setProperty('--edge',e.target.value+'%');
function theme(dark){
  document.documentElement.classList.toggle('dark',dark);
  $('#theme').setAttribute('aria-pressed',String(dark));
  $('#theme').title=dark?'浅色':'深色';
  $('#theme path').setAttribute('d',dark?'M12 7a5 5 0 1 1 0 10a5 5 0 1 1 0-10M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1 1m12 12 1 1M5 19l1-1M18 6l1-1':'M20.6 14.5A9 9 0 0 1 9.5 3.4a9 9 0 1 0 11.1 11.1Z');
}
theme(localStorage.getItem('pixel-theme')==='dark');
$('#theme').onclick=()=>{
  const dark=!document.documentElement.classList.contains('dark');
  theme(dark);localStorage.setItem('pixel-theme',dark?'dark':'light');
};
$('#historyList').addEventListener('click',async e=>{
  const id=e.target.closest('[data-remove]')?.dataset.remove;
  if(!id || !confirm(document.documentElement.lang==='en'?'Permanently delete this batch, its originals and results?':'永久删除这批原图、处理结果和记录？此操作无法撤销。')) return;
  try {
    const r=await fetch('/api/batches/'+id,{method:'DELETE'});
    if(!r.ok)throw new Error((await r.json()).detail);
    if(state.batch?.id===id){
      clearTimeout(state.timer);state.batch=null;state.selected=null;sequence++;
      localStorage.removeItem('pixelflow.last');history.replaceState(null,'',location.pathname);
      $('#batchContent').hidden=true;$('#emptyResults').hidden=false;$('#comparison').hidden=true;
      $('#batchState').textContent='等待上传';$('#downloadZip').disabled=true;system();
    }
    replaySelection.delete(id);updateReplaySelection();state.historyPage=1;loadHistory();
  } catch(err){alert(err.message);}
});
