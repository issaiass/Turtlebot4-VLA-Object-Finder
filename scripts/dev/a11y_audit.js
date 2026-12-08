// Accessibility checks run in the page by scripts/dev/a11y_audit.py (plan task 27-A.1).
// Returns contrast failures, unnamed controls, unlabelled inputs, small targets, duplicate ids and sideways scroll.
() => {
 const out={contrast:[],noname:[],nolabel:[],small:[],dupid:[],nofocus:[],lang:document.documentElement.lang,title:document.title,h:[]};
 const lum=(c)=>{const f=v=>{v/=255;return v<=0.03928?v/12.92:Math.pow((v+0.055)/1.055,2.4)};return 0.2126*f(c[0])+0.7152*f(c[1])+0.0722*f(c[2])};
 const parse=(s)=>{const m=s.match(/rgba?\(([^)]+)\)/); if(!m) return null; const p=m[1].split(/[ ,\/]+/).filter(Boolean).map(Number); return [p[0],p[1],p[2],p.length>3?p[3]:1]};
 const bg=(el)=>{let layers=[];for(let e=el;e;e=e.parentElement){const c=parse(getComputedStyle(e).backgroundColor);if(c&&c[3]>0){layers.push(c); if(c[3]>=1)break}}
   let base=[255,255,255];for(const c of layers.reverse()){base=[0,1,2].map(i=>c[i]*c[3]+base[i]*(1-c[3]))}return base};
 const vis=(e)=>{const r=e.getBoundingClientRect();const s=getComputedStyle(e);return r.width>0&&r.height>0&&s.visibility!=='hidden'&&s.display!=='none'&&!e.closest('[hidden]')};
 const seen=new Set();
 document.querySelectorAll('body *').forEach(el=>{
   if(!vis(el))return;
   const own=[...el.childNodes].some(n=>n.nodeType===3&&n.textContent.trim());
   if(own){const s=getComputedStyle(el);const fg=parse(s.color);const b=bg(el);if(fg){const a=fg[3];const f=[0,1,2].map(i=>fg[i]*a+b[i]*(1-a));
     const L1=lum(f),L2=lum(b);const ratio=(Math.max(L1,L2)+0.05)/(Math.min(L1,L2)+0.05);const px=parseFloat(s.fontSize);const bold=parseInt(s.fontWeight)>=700;
     const need=(px>=24||(px>=18.66&&bold))?3:4.5;const dis=el.closest('[disabled]');
     if(ratio<need&&!dis){const key=el.tagName+el.className+s.color+ratio.toFixed(2);if(!seen.has(key)){seen.add(key);out.contrast.push([ratio.toFixed(2),need,(el.id?'#'+el.id:el.tagName.toLowerCase()+'.'+el.className),el.textContent.trim().slice(0,30)])}}}}
   const t=el.tagName;
   if(['BUTTON','A','INPUT','SELECT','TEXTAREA','SUMMARY'].includes(t)||el.getAttribute('role')==='button'||el.tabIndex>=0){
     if(t==='INPUT'&&el.type==='hidden')return;
     const name=(el.getAttribute('aria-label')||el.getAttribute('aria-labelledby')&&document.getElementById(el.getAttribute('aria-labelledby'))?.textContent||el.labels&&[...el.labels].map(l=>l.textContent).join(' ')||el.textContent||el.title||el.placeholder||'').trim();
     if(!name)out.noname.push((el.id?'#'+el.id:t+'.'+el.className));
     if(['INPUT','SELECT','TEXTAREA'].includes(t)&&!(el.getAttribute('aria-label')||el.getAttribute('aria-labelledby')||(el.labels&&el.labels.length)))out.nolabel.push(el.id||t);
     const r=el.getBoundingClientRect();if((r.width<24||r.height<24)&&t!=='A')out.small.push([el.id||t+'.'+el.className,Math.round(r.width),Math.round(r.height)]);
   }
 });
 const ids={};document.querySelectorAll('[id]').forEach(e=>{ids[e.id]=(ids[e.id]||0)+1});out.dupid=Object.keys(ids).filter(k=>ids[k]>1);
 document.querySelectorAll('h1,h2,h3,h4').forEach(h=>{if(vis(h))out.h.push(h.tagName+':'+h.textContent.trim().slice(0,25))});
 out.main=!!document.querySelector('main,[role=main]');out.nav=!!document.querySelector('nav,[role=navigation]');
 out.imgnoalt=[...document.images].filter(i=>!i.hasAttribute('alt')).map(i=>i.id||i.src.slice(-30));
 out.live=[...document.querySelectorAll('[aria-live],[role=status],[role=alert]')].map(e=>e.id||e.className).slice(0,20);
 out.reflow=document.documentElement.scrollWidth-document.documentElement.clientWidth;
 return out;
}
