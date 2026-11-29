// Pelage — client Supabase partagé (tout passe par le schéma public : vues + fonctions)
import { createClient } from 'https://cdn.jsdelivr.net/npm/@supabase/supabase-js@2.45.4/+esm';
export const SUPA_URL = 'https://cncjihvrhkprqwbbyxst.supabase.co';
export const SUPA_KEY = 'sb_publishable_jzmmlSZU0-2JFxh299FJdw_VdzCAaJ3';
export const sb = createClient(SUPA_URL, SUPA_KEY, {
  auth: { persistSession: true, autoRefreshToken: true, detectSessionInUrl: true, flowType: 'pkce' }
});

export function toast(t) {
  const el = document.createElement('div'); el.className = 'toast'; el.textContent = t;
  document.body.appendChild(el);
  requestAnimationFrame(() => el.classList.add('show'));
  setTimeout(() => { el.classList.remove('show'); setTimeout(() => el.remove(), 300); }, 2200);
}
export function km(a, b) { const R = 6371, r = x => x * Math.PI / 180; const dLat = r(b.lat - a.lat), dLng = r(b.lng - a.lng); const h = Math.sin(dLat / 2) ** 2 + Math.cos(r(a.lat)) * Math.cos(r(b.lat)) * Math.sin(dLng / 2) ** 2; return 2 * R * Math.asin(Math.sqrt(h)); }
export function kmStr(d) { return d < 1 ? '< 1 km' : (d < 10 ? d.toFixed(1).replace('.', ',') : Math.round(d)) + ' km'; }
export function esc(t) { return String(t == null ? '' : t).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c])); }
export const euros = (cts) => ((cts || 0) / 100).toLocaleString('fr-FR', { maximumFractionDigits: 0 }) + ' €';

// Profil courant (ou null)
export async function moi() {
  const { data: { user } } = await sb.auth.getUser();
  if (!user) return null;
  const { data } = await sb.from('pelage_moi').select('*').maybeSingle();
  return data ? { ...data, email: user.email, avatar: user.user_metadata?.avatar_url } : { id: user.id, role: 'client', email: user.email };
}

// Remplit le bouton de compte dans le header
export async function headerCompte(elId = 'compte') {
  const el = document.getElementById(elId); if (!el) return null;
  const p = await moi();
  if (!p) { el.innerHTML = '<a class="btn ghost" href="connexion.html">Se connecter</a>'; return null; }
  const dest = p.role === 'admin' ? 'admin.html' : p.role === 'toiletteur' ? 'pro.html' : 'compte.html';
  const nom = p.prenom || (p.email || '').split('@')[0];
  el.style.display = 'inline-flex'; el.style.gap = '14px'; el.style.alignItems = 'center';
  el.innerHTML = `<a class="msg-link" href="messages.html">Messages<span class="badge-n" hidden></span></a><a class="user-chip" href="${dest}"><span class="av">${esc((nom[0] || '?').toUpperCase())}</span>${esc(nom)}</a>`;
  const upd = async () => {
    const { data } = await sb.rpc('pelage_non_lus');
    const b = el.querySelector('.badge-n'); if (!b) return;
    b.hidden = !data; b.textContent = data > 9 ? '9+' : data;
  };
  upd(); setInterval(() => { if (!document.hidden) upd(); }, 30000);
  return p;
}
export async function logout() { await sb.auth.signOut(); location.href = 'index.html'; }
