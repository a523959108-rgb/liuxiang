'use strict';
const $ = id => document.getElementById(id);
const state = {period:'today', scope:'proxy', group:'domain', q:'', data:null, selected:null, request:0};
const names = {domain:'域名',app:'应用',node:'代理节点'};
const routes = {proxy:'代理',direct:'直连',blocked:'已拦截',unknown:'出口待识别'};
const esc = text => String(text ?? '').replace(/[&<>"']/g, char => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[char]));
function unit(value){let n=Math.max(0,Number(value)||0),i=0;const units=['B','KB','MB','GB','TB'];while(n>=1024&&i<units.length-1){n/=1024;i++;}return [n.toFixed(i===0?0:n>=100?1:2),units[i]];}
const bytes = n => unit(n).join(' ');
const large = n => {const [a,b]=unit(n);return `${a}<small>${b}</small>`;};
const speed = n => `${bytes(n)}/s`;
const tone = name => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
const date = (ts,options={})=>new Intl.DateTimeFormat('zh-CN',{timeZone:'Asia/Tokyo',...options}).format(new Date(ts*1000));
function params(){return new URLSearchParams({period:state.period,scope:state.scope,group:state.group,q:state.q});}
function filteredActive(data){return data.live.active.filter(c=>(state.scope==='all'||c.route===state.scope)&&(!state.q||[c.app,c.domain,c.node].some(v=>v.toLowerCase().includes(state.q.toLowerCase()))));}
function render(data){
  const live=data.live,online=live.status==='connected',paused=live.status==='paused',total=data.selected.upload+data.selected.download,active=filteredActive(data);
  $('connection-status').textContent=online?'正在采集':paused?'采集已暂停':'连接中断 · 自动重试';
  $('connection-status').classList.toggle('connected',online);
  $('source-dot').classList.toggle('connected',online);
  $('source-dot').classList.toggle('paused',paused);
  $('source-dot').classList.remove('offline');
  $('source-status').textContent=online?(live.endpoint||'本机'):paused?'暂停期间不补计':'等待 Clash 恢复';
  $('source-version').textContent=live.version?`Mihomo ${live.version}`:'等待内核信息';
  $('error').hidden=online||!live.error;$('error').textContent=live.error;
  $('total-label').textContent=state.scope==='proxy'?'代理总用量':state.scope==='direct'?'直连总用量':'已归因总用量';
  $('filter-note').textContent=`${state.scope==='proxy'?'代理出口':state.scope==='direct'?'直连出口':'全部出口'}的已归因用量${state.q?` · 包含「${state.q}」`:''} · 日本时间 UTC+9`;
  $('total').innerHTML=large(total);$('upload').innerHTML=large(data.selected.upload);$('download').innerHTML=large(data.selected.download);
  $('total-foot').textContent=state.q?'当前出口、时间和搜索条件下':'当前时间范围内的已归因流量';
  $('upload-foot').textContent=`占当前筛选用量 ${total?(data.selected.upload/total*100).toFixed(1):'0.0'}%`;
  $('download-foot').textContent=`占当前筛选用量 ${total?(data.selected.download/total*100).toFixed(1):'0.0'}%`;
  $('active-count').textContent=active.length;
  $('live-speed').textContent=`↓ ${speed(live.rate.download)}  ↑ ${speed(live.rate.upload)}`;
  $('export').href='/api/export?'+params();
  $('group-heading').textContent=names[state.group];
  $('row-count').textContent=`${data.rows.length}${data.rows.length===500?'+':''} 个${names[state.group]}`;
  $('clear-search').hidden=!state.q;
  const top=data.rows[0];
  $('insight-title').textContent=top?top.name:'暂时没有可归因流量';
  $('insight-share').textContent=top&&total?`${((top.upload+top.download)/total*100).toFixed(1)}%`:'—';
  $('insight-note').textContent=top?`占当前筛选用量 · ${bytes(top.upload+top.download)}`:'保持采集运行，使用代理后就能看到流量去向。';
  $('ranking-body').innerHTML=data.rows.length?data.rows.map((row,index)=>{
    const sum=row.upload+row.download,share=total?sum/total*100:0;
    const sub=state.group==='app'?`${row.domains} 个域名`:state.group==='domain'?`${row.apps} 个应用`:`${row.domains} 个域名 · ${row.apps} 个应用`;
    return `<tr><td class="rank-col">${index+1}</td><td><button class="name-button" data-drill="${esc(row.name)}" title="查看「${esc(row.name)}」关联的${state.group==='domain'?'应用':'域名'}">${esc(row.name)}<span class="name-sub">${sub}</span></button></td><td><div class="share"><svg viewBox="0 0 100 4" preserveAspectRatio="none" aria-hidden="true"><rect class="bg" width="100" height="4" rx="2"/><rect class="fill" width="${Math.min(100,share).toFixed(2)}" height="4" rx="2"/></svg><span>${share.toFixed(1)}%</span></div></td><td class="num">${bytes(row.download)}</td><td class="num">${bytes(row.upload)}</td><td class="num total-cell">${bytes(sum)}</td></tr>`;
  }).join(''):`<tr><td colspan="6" class="empty">${state.q?'没有匹配的用量记录，试试清除搜索或调整时间范围。':online?'尚未记录到该出口的流量。保持采集运行，浏览网页或下载后再来看。':'Clash 连接恢复后将自动继续采集。已有历史记录会保留。'}</td></tr>`;
  const core=data.core.upload+data.core.download,known=data.routes.reduce((s,r)=>s+r.upload+r.download,0),coverage=core?Math.min(100,known/core*100):0;
  $('accounting-summary').textContent=`当前时间范围：内核总量 ${bytes(core)} · 已归因 ${bytes(known)}${core?`（${coverage.toFixed(1)}%）`:''} · 未归因 ${bytes(data.unattributed)}。未归因部分无法判断代理或直连。`;
  $('connections-tag').textContent=active.length;
  $('connections-body').innerHTML=active.length?active.slice(0,12).map(c=>`<tr><td><button class="name-button" data-connection="${esc(c.id)}">${esc(c.app)}<span class="name-sub">${esc(c.domain)}</span></button></td><td>${esc(c.node)}<span class="route-label">${esc(routes[c.route])} · ${esc(c.network.toUpperCase())}</span></td><td class="num">${speed(c.downloadRate)}</td><td class="num">${speed(c.uploadRate)}</td><td class="num">${bytes(c.upload+c.download)}</td></tr>`).join(''):'<tr><td colspan="5" class="empty">当前筛选下没有活跃连接。</td></tr>';
  $('updated').textContent=`采集始于 ${date(data.started,{month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit'})} · ${live.lastSample?'最后采样 '+date(live.lastSample,{hour:'2-digit',minute:'2-digit',second:'2-digit'}):'等待采样'}（UTC+9）`;
  $('chart-subtitle').textContent=data.bucketSeconds===60?'每分钟用量 · 当前出口与搜索条件':'每小时用量 · 当前出口与搜索条件';
  renderDetail();drawChart();
}
function renderDetail(){
  $('connection-detail').hidden=!state.selected;if(!state.selected)return;
  const c=state.data.live.active.find(item=>item.id===state.selected);
  if(!c){$('detail-content').innerHTML='<dt>状态</dt><dd>这条连接已结束。已采集的流量仍保留在历史排行中。</dd>';return;}
  const fields=[['应用',c.app],['进程路径',c.processPath||'内核未提供'],['目标域名',c.domain],['目标地址',c.destination],['代理链路',c.chain.join(' → ')||'未知'],['匹配规则',`${c.rule} ${c.rulePayload}`],['出口类型',routes[c.route]],['连接建立',c.start],['累计下载',bytes(c.download)],['累计上传',bytes(c.upload)]];
  $('detail-content').innerHTML=fields.map(([k,v])=>`<dt>${k}</dt><dd>${esc(v)}</dd>`).join('');
}
function drawChart(){
  if(!state.data)return;
  const canvas=$('chart'),box=canvas.getBoundingClientRect(),dpr=window.devicePixelRatio||1;
  if(!box.width)return;canvas.width=Math.round(box.width*dpr);canvas.height=Math.round(box.height*dpr);
  const ctx=canvas.getContext('2d');ctx.scale(dpr,dpr);
  const w=box.width,h=box.height,left=60,right=w-4,top=10,bottom=h-24;
  let points=state.data.trend;
  $('chart-empty').hidden=points.some(p=>p.upload+p.download>0);
  if(!points.length)return;
  const bucket=state.data.bucketSeconds;
  const start=Math.floor(Math.max(state.data.since,state.data.started)/bucket)*bucket;
  const end=Math.max(start+bucket,Math.floor(state.data.now/bucket)*bucket);
  const lookup=new Map(points.map(p=>[p.time,p]));points=[];
  for(let t=start;t<=end;t+=bucket)points.push(lookup.get(t)||{time:t,upload:0,download:0});
  // Bound canvas work for long retained ranges without changing tabular totals.
  if(points.length>400){const stride=Math.ceil(points.length/400),reduced=[];for(let i=0;i<points.length;i+=stride){const chunk=points.slice(i,i+stride);reduced.push({time:chunk[0].time,upload:Math.max(...chunk.map(p=>p.upload)),download:Math.max(...chunk.map(p=>p.download))});}points=reduced;$('chart-subtitle').textContent+=' · 密集区间显示峰值';}
  const max=Math.max(1024,...points.map(p=>Math.max(p.download,p.upload)))*1.15;
  const grid=tone('--line-soft'),axis=tone('--text-2');
  ctx.font='11px -apple-system, BlinkMacSystemFont, sans-serif';ctx.fillStyle=axis;ctx.textAlign='right';ctx.lineWidth=1;
  for(let i=0;i<=3;i++){const y=Math.round(bottom-(bottom-top)*i/3)+.5;ctx.strokeStyle=grid;ctx.beginPath();ctx.moveTo(left,y);ctx.lineTo(right,y);ctx.stroke();ctx.fillText(bytes(max*i/3),left-10,y+3.5);}
  const x=t=>left+(right-left)*(t-start)/(end-start),y=n=>bottom-(bottom-top)*n/max;
  ctx.lineJoin='round';
  for(const [key,color,alpha] of [['download',tone('--accent'),.12],['upload',tone('--up'),.07]]){
    ctx.beginPath();points.forEach((p,i)=>i?ctx.lineTo(x(p.time),y(p[key])):ctx.moveTo(x(p.time),y(p[key])));ctx.lineTo(x(points.at(-1).time),bottom);ctx.lineTo(x(points[0].time),bottom);ctx.closePath();ctx.globalAlpha=alpha;ctx.fillStyle=color;ctx.fill();ctx.globalAlpha=1;
    ctx.beginPath();points.forEach((p,i)=>i?ctx.lineTo(x(p.time),y(p[key])):ctx.moveTo(x(p.time),y(p[key])));ctx.strokeStyle=color;ctx.lineWidth=1.5;ctx.stroke();
    if(points.length<3){ctx.beginPath();ctx.arc(x(points[0].time),y(points[0][key]),2.8,0,Math.PI*2);ctx.fillStyle=color;ctx.fill();}
  }
  const ticks=Math.max(1,Math.min(3,Math.floor((end-start)/60)));
  ctx.fillStyle=axis;for(let i=0;i<=ticks;i++){const t=start+(end-start)*i/ticks;ctx.textAlign=i===0?'left':i===ticks?'right':'center';ctx.fillText(date(t,end-start>86400?{month:'2-digit',day:'2-digit'}:{hour:'2-digit',minute:'2-digit'}),left+(right-left)*i/ticks,h-6);}
  canvas.setAttribute('aria-label',`当前筛选流量趋势：${points.length} 个绘图点，下载 ${bytes(state.data.selected.download)}，上传 ${bytes(state.data.selected.upload)}`);
}
let pending=null;
async function refresh(){
  const request=++state.request;if(pending)pending.abort();pending=new AbortController();
  try{
    const response=await fetch('/api/stats?'+params(),{signal:pending.signal,cache:'no-store'});
    if(!response.ok)throw new Error('HTTP '+response.status);
    const data=await response.json();if(request!==state.request)return;state.data=data;render(data);
  }catch(error){if(error.name==='AbortError')return;$('error').hidden=false;$('error').textContent='无法连接本地采集器。请重新打开「流向」应用；源码版可运行「启动流向.command」。历史记录保存在本机。';$('connection-status').textContent='采集器离线';$('connection-status').classList.remove('connected');$('source-dot').classList.remove('connected','paused');$('source-dot').classList.add('offline');$('source-status').textContent='采集器离线';$('live-speed').textContent='—';}
}
function selectButtons(id,key,value){document.querySelectorAll(`#${id} button`).forEach(b=>{const selected=b.dataset[key]===value;b.classList.toggle('selected',selected);b.setAttribute('aria-pressed',String(selected));});}
$('scopes').addEventListener('click',e=>{const b=e.target.closest('[data-scope]');if(!b)return;state.scope=b.dataset.scope;selectButtons('scopes','scope',state.scope);refresh();});
$('groups').addEventListener('click',e=>{const b=e.target.closest('[data-group]');if(!b)return;state.group=b.dataset.group;selectButtons('groups','group',state.group);refresh();});
$('period').addEventListener('change',e=>{state.period=e.target.value;refresh();});
let searchTimer;$('search').addEventListener('input',e=>{state.q=e.target.value;clearTimeout(searchTimer);searchTimer=setTimeout(refresh,220);});
$('clear-search').addEventListener('click',()=>{state.q='';$('search').value='';refresh();});
$('ranking-body').addEventListener('click',e=>{const b=e.target.closest('[data-drill]');if(!b)return;state.q=b.dataset.drill;$('search').value=state.q;state.group=state.group==='domain'?'app':'domain';selectButtons('groups','group',state.group);refresh();});
$('connections-body').addEventListener('click',e=>{const b=e.target.closest('[data-connection]');if(!b)return;state.selected=b.dataset.connection;renderDetail();$('connection-detail').scrollIntoView({block:'nearest',behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'instant':'smooth'});});
$('close-detail').addEventListener('click',()=>{state.selected=null;renderDetail();});
window.addEventListener('resize',drawChart);
matchMedia('(prefers-color-scheme: dark)').addEventListener('change',drawChart);
document.addEventListener('visibilitychange',()=>{if(!document.hidden)refresh();});
setInterval(()=>{if(!document.hidden)refresh();},2000);refresh();

function syncNavigation(){const target=location.hash||"#overview";document.querySelectorAll(".sections .nav").forEach(link=>{const active=link.getAttribute("href")===target;link.classList.toggle("active",active);if(active)link.setAttribute("aria-current","location");else link.removeAttribute("aria-current");});}
window.addEventListener("hashchange",syncNavigation);syncNavigation();
