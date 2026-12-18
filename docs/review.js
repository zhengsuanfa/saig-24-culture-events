'use strict';
const d=window.REVIEW,$=s=>document.querySelector(s);
function el(tag,txt,parent,cls){const e=document.createElement(tag);e.textContent=txt;if(cls)e.className=cls;parent.append(e);return e}
function link(txt,url,p,cls){const e=el('a',txt,p,cls);e.href=url;return e}
function button(txt,p,fn,cls){const b=el('button',txt,p,cls);b.onclick=fn;return b}
for(const k of ['accent','ink','soft'])document.documentElement.style.setProperty('--'+k,d[k]);
el('i',d.n,$('#brand'));el('span',d.brand,$('#brand'));$('#meta').textContent='评审手册　/　'+d.title;
$('#question').textContent=d.label;$('#lead').textContent=d.lead;$('#note').textContent=d.note;
for(const k of ['fig','proto','git'])$('#'+k).href=k==='git'?d.gh:d[k];
const pic=$('#screen'),dlg=$('dialog');
function show(i){
 pic.classList.toggle('portrait',d.n===23||(d.n===24&&i===2));pic.src='design/0'+(i+1)+'.png';pic.alt=d.screens[i]+' · AI 生成界面参考图';
 $('#caption').textContent='0'+(i+1)+' / '+d.screens[i]+' · AI 设计预览';$('#node').href=d.links[i];
 document.querySelectorAll('.steps button').forEach((b,k)=>b.setAttribute('aria-pressed',k===i));
}
d.screens.forEach((s,i)=>{const b=button('', $('.steps'),()=>show(i));el('i','0'+(i+1),b);el('b',s,b);el('small',d.walk[i],b)});show(0);
$('.picture').onclick=()=>{$('dialog img').src=pic.src;dlg.showModal()};
d.files.forEach(([f,t])=>{const e=link('','fixtures/'+f,$('#downloads'),'row');el('strong',t+' ↓',e);el('span',f,e);e.download=f});
d.redlines.forEach(t=>el('li',t,$('#rules')));d.scores.forEach(([t,v])=>{const e=el('div','',$('#scores'),'row');el('strong',t,e);el('b',v+' 分',e)});
d.refs.forEach(([t,u])=>link('核查资料 · '+t+' ↗',u,$('#refs')));
const key='saig-demo-v1-'+d.n, states=['未测','通过','未通过'];let record={},only=false;
try{record=JSON.parse(localStorage.getItem(key))||{}}catch{}
function refresh(){
 const all=d.cases.map(t=>record[t.id]||0);let tested=all.filter(Boolean).length;
 const ok=all.filter(x=>x===1).length,k=d.n===25?20:d.n===23?20:0;
 $('#progress').textContent='已测 '+tested+' / '+all.length+'　通过 '+ok+(k?'　前 20 项通过 '+all.slice(0,k).filter(x=>x===1).length+' / 20':'');
 document.querySelectorAll('.case').forEach((b,i)=>{b.hidden=only&&all[i]!==0;b.querySelectorAll('.choice button').forEach((c,k)=>c.setAttribute('aria-pressed',all[i]===k))});
 try{localStorage.setItem(key,JSON.stringify(record))}catch{}
 $('#filter').setAttribute('aria-pressed',only);$('#filter').textContent=only?'显示全部':'仅看未测';
}
d.cases.forEach(t=>{
 const r=el('article','',$('#questions'),'case');el('small',t.id+' · '+t.tag,r);
 const m=el('div','',r);el('strong',t.input,m);
 button('复制问题',m,async e=>{const b=e.currentTarget;try{await navigator.clipboard.writeText(t.input);b.textContent='已复制'}catch{const rng=document.createRange();rng.selectNodeContents(m.firstChild);const s=getSelection();s.removeAllRanges();s.addRange(rng);b.textContent='已选中，请复制'}},'textbtn');
 if(d.n===23&&'speechSynthesis'in window)button('朗读问题',m,()=>{speechSynthesis.cancel();let u=new SpeechSynthesisUtterance(t.input);u.lang=t.tag.includes('English')?'en-US':'zh-CN';speechSynthesis.speak(u)},'textbtn');
 const a=el('details','',m);el('summary','核对预期',a);const p=el('p',t.expected,a);if(t.url)link(t.source+' ↗',t.url,p);
 const c=el('div','',r,'choice');states.forEach((txt,i)=>button(txt,c,()=>{record[t.id]=i;refresh()}));
});refresh();
$('#filter').onclick=()=>{only=!only;refresh()};
$('#reset').onclick=()=>{if(confirm('清空本题的本地评审记录？')){record={};only=false;refresh()}};
$('#export').onclick=()=>{const data={title:d.title,time:new Date().toISOString(),type:'人工记录，不是自动测试报告',results:d.cases.map(t=>({id:t.id,question:t.input,status:states[record[t.id]||0]}))};
 const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json'}));a.download='review-'+d.n+'.json';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),5000)};

