// Pelage — client Supabase partagé
import { createClient } from 'https://cdn.jsdelivr.net/npm/@supabase/supabase-js@2/+esm';
export const SUPA_URL = 'https://cncjihvrhkprqwbbyxst.supabase.co';
export const SUPA_KEY = 'sb_publishable_jzmmlSZU0-2JFxh299FJdw_VdzCAaJ3';
// Client principal (schéma public) — utilisé par la recherche publique
export const sb = createClient(SUPA_URL, SUPA_KEY, {
  auth: { persistSession: true, autoRefreshToken: true, detectSessionInUrl: true, flowType: 'pkce' }
});
// Client sur le schéma pelage (admin, pro, écritures authentifiées)
export const sbp = createClient(SUPA_URL, SUPA_KEY, {
  db: { schema: 'pelage' },
  auth: { persistSession: true, autoRefreshToken: true, detectSessionInUrl: true, flowType: 'pkce' }
});

export const CSS = `
*{box-sizing:border-box;min-width:0}
body{margin:0;background:#FAF6F0;color:#2E2A26;font:16px/1.6 Inter,system-ui,sans-serif;overflow-x:clip}
a{color:#4F6E55}a:hover{color:#2E2A26}
header.topbar{position:sticky;top:0;z-index:1000;background:rgba(250,246,240,0.94);border-bottom:1px solid #E8DFD2;backdrop-filter:blur(6px)}
.hwrap{max-width:1160px;margin:0 auto;padding:12px 24px;display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:12px}
.logo{display:flex;align-items:center;gap:10px;text-decoration:none;color:#2E2A26;font:800 22px Nunito,sans-serif}
.navlinks{display:flex;gap:18px;font-size:14px;font-weight:500;align-items:center}
.navlinks a{text-decoration:none;color:#2E2A26}
.wrap{max-width:1160px;margin:0 auto;padding:0 24px}
h1{font:800 clamp(28px,4.2vw,40px)/1.1 Nunito,sans-serif;color:#2E2A26;margin:0}
h2{font:800 22px Nunito,sans-serif;color:#2E2A26;margin:0 0 12px}
.btn{font:600 14px Inter,sans-serif;border:0;border-radius:999px;padding:10px 20px;min-height:42px;cursor:pointer;background:#4F6E55;color:#fff;text-decoration:none;display:inline-flex;align-items:center;justify-content:center;gap:6px}
.btn:hover{background:#3E5C44}
.btn.ghost{background:transparent;color:#2E2A26;border:1.5px solid #E8DFD2}
.btn.ghost:hover{background:#F6F1EA}
.btn.dark{background:#2E2A26}
.btn.danger{background:transparent;color:#8A4B2E;border:1.5px solid #E8CBB8}
.btn.danger:hover{background:#FBF1EA}
input,select,textarea{font:15px Inter,sans-serif;color:#2E2A26;background:#FFFFFF;border:1.5px solid #E8DFD2;border-radius:12px;padding:11px 13px;min-height:44px;width:100%}
input:focus,select:focus,textarea:focus,button:focus-visible,a:focus-visible{outline:2px solid #4F6E55;outline-offset:1px}
label{font-size:13px;font-weight:600;color:#6E655B;display:block;margin-bottom:4px}
.card{background:#FFFFFF;border:1.5px solid #E8DFD2;border-radius:20px;padding:18px}
.pill{display:inline-flex;align-items:center;gap:6px;background:#F1E8DC;color:#5A524A;padding:4px 10px;border-radius:999px;font-size:12.5px;font-weight:600}
.pill.on{background:#EEF3EE;color:#4F6E55}
.toast{position:fixed;bottom:24px;left:50%;transform:translateX(-50%);background:#2E2A26;color:#FAF6F0;padding:12px 22px;border-radius:999px;font-weight:600;box-shadow:0 8px 24px rgba(0,0,0,.18);opacity:0;pointer-events:none;transition:opacity .2s,transform .2s;z-index:2000;font-size:14px}
.toast.show{opacity:1;transform:translateX(-50%) translateY(-4px)}
`;

export function toast(t){ const el=document.createElement('div'); el.className='toast'; el.textContent=t; document.body.appendChild(el); requestAnimationFrame(()=>el.classList.add('show')); setTimeout(()=>{el.classList.remove('show'); setTimeout(()=>el.remove(),300)},1800); }
export function km(a,b){ const R=6371,r=x=>x*Math.PI/180; const dLat=r(b.lat-a.lat), dLng=r(b.lng-a.lng); const h=Math.sin(dLat/2)**2+Math.cos(r(a.lat))*Math.cos(r(b.lat))*Math.sin(dLng/2)**2; return 2*R*Math.asin(Math.sqrt(h)); }
export function kmStr(d){ return d<1?'< 1 km':(d<10?d.toFixed(1).replace('.',','):Math.round(d))+' km'; }
export function esc(t){ return String(t==null?'':t).replace(/[&<>"]/g, c=>({ '&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c])); }
export const LOGO_SVG = `<svg width="30" height="30" viewBox="0 0 34 34" aria-hidden="true"><circle cx="17" cy="17" r="17" fill="#4F6E55"/><g fill="#FAF6F0"><ellipse cx="17" cy="21" rx="6" ry="5"/><circle cx="10.5" cy="14" r="2.4"/><circle cx="14.5" cy="10.5" r="2.4"/><circle cx="19.5" cy="10.5" r="2.4"/><circle cx="23.5" cy="14" r="2.4"/></g></svg>`;
