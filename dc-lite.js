// Mini moteur de rendu pour les pages issues du design (x-dc) : {{valeurs}}, <sc-for>, <sc-if>, onClick.
export class DCLogic {
  constructor(props = {}) { this.props = props; this.state = {}; }
  setState(patch) { this.state = Object.assign({}, this.state, patch); this._render && this._render(); }
}

const RX = /\{\{\s*([^}]+?)\s*\}\}/g;
function get(scope, expr) {
  expr = expr.trim();
  if (expr === 'true') return true;
  if (expr === 'false') return false;
  if (/^-?\d+(\.\d+)?$/.test(expr)) return +expr;
  return expr.split('.').reduce((o, k) => (o == null ? undefined : o[k]), scope);
}
function interp(str, scope) {
  const whole = str.match(/^\s*\{\{\s*([^}]+?)\s*\}\}\s*$/);
  if (whole) return get(scope, whole[1]);
  return str.replace(RX, (_, e) => { const v = get(scope, e); return v == null ? '' : v; });
}

function build(node, scope, out) {
  if (node.nodeType === 3) {
    out.appendChild(document.createTextNode(node.nodeValue.includes('{{') ? String(interp(node.nodeValue, scope) ?? '') : node.nodeValue));
    return;
  }
  if (node.nodeType !== 1) return;
  const tag = node.localName;
  if (tag === 'sc-for') {
    const list = get(scope, (node.getAttribute('list') || '').replace(/[{}]/g, '')) || [];
    const as = node.getAttribute('as') || 'item';
    list.forEach((item, i) => {
      const s = Object.assign(Object.create(scope), { [as]: item, $index: i });
      node.childNodes.forEach(c => build(c, s, out));
    });
    return;
  }
  if (tag === 'sc-if') {
    if (get(scope, (node.getAttribute('value') || '').replace(/[{}]/g, ''))) node.childNodes.forEach(c => build(c, scope, out));
    return;
  }
  const el = node.namespaceURI === 'http://www.w3.org/2000/svg' ? document.createElementNS(node.namespaceURI, tag) : document.createElement(tag);
  for (const a of node.attributes) {
    if (a.name.startsWith('hint-')) continue;
    if (!a.value.includes('{{')) { el.setAttribute(a.name, a.value); continue; }
    const v = interp(a.value, scope);
    if (/^on[a-z]+$/i.test(a.name)) { if (typeof v === 'function') el.addEventListener(a.name.slice(2).toLowerCase(), v); continue; }
    if (v === true) el.setAttribute(a.name, '');
    else if (v === false || v == null) continue;
    else el.setAttribute(a.name, v);
  }
  if (tag === 'video') { el.muted = el.hasAttribute('muted'); el.playsInline = true; }
  const target = tag === 'template' ? el.content : el;
  node.childNodes.forEach(c => build(c, scope, target));
  out.appendChild(el);
}

export function mount(root, templateHtml, Component, props = {}) {
  const tpl = document.createElement('template');
  tpl.innerHTML = templateHtml;
  const comp = new Component(props);
  comp._render = () => {
    const frag = document.createDocumentFragment();
    tpl.content.childNodes.forEach(c => build(c, comp.renderVals(), frag));
    root.replaceChildren(frag);
    root.dispatchEvent(new CustomEvent('dc:render'));
  };
  comp._render();
  return comp;
}
