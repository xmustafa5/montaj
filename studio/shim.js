/* Gives the studio page the four things it asked claude.ai for (rows, previews, messages, suggestions), from this computer. */
(() => {
  const post = async (path, body) => {
    const r = await fetch('/api/' + path, {method: 'POST', headers: {'X-Studio': '1', 'Content-Type': 'application/json'}, body: JSON.stringify(body)});
    const j = await r.json().catch(() => ({}));
    if (!r.ok) throw Object.assign(new Error(j.error || r.statusText), {code: j.code || 'server', say: j.say});
    return j;
  };
  const subs = [];
  let data = null, v = '', down = false, pulling = null;
  const emit = s => {
    const rows = data[s.kind] || {}, key = JSON.stringify(rows);
    if (key === s.key) return;
    s.key = key;
    s.ok({docs: Object.entries(rows).map(([id, d]) => ({id, data: () => structuredClone(d)})), metadata: {fromCache: false}});
  };
  const read = async () => {
    try {
      const r = await fetch('/api/db?v=' + v);
      if (r.status === 200) { const j = await r.json(); v = j.v; data = j.db; }
      else if (r.status !== 204) throw new Error(r.status);
      if (down) { down = false; subs.forEach(s => s.key = null); }
      if (data) subs.forEach(emit);
    } catch (e) {
      if (!down) { down = true; subs.forEach(s => s.bad?.(e)); }
    }
  };
  /* a read asked for after a write must start after it */
  const pull = () => pulling = (pulling || Promise.resolve()).then(read);
  const loop = async () => { await pull(); setTimeout(loop, document.hidden ? 4000 : 1000); };
  const write = async (op, path, d) => { await post('write', {op, path, data: d}); await pull(); };
  const doc = path => ({id: path.split('/')[1], set: d => write('set', path, d), update: d => write('update', path, d), delete: () => write('delete', path)});
  const db = {
    doc,
    collection: kind => ({
      doc: () => doc(kind + '/' + Array.from(crypto.getRandomValues(new Uint8Array(10)), x => x.toString(16).padStart(2, '0')).join('')),
      onSnapshot: (ok, bad) => { const s = {kind, ok, bad, key: null}; subs.push(s); if (data) emit(s); }
    })
  };
  const status = () => fetch('/api/status').then(r => r.json());
  const parts = {
    db: async () => db,
    assets: async () => ({delete: id => post('drop', {id})}),
    comments: async () => ({canSendToClaude: async () => 'available', anchorFor: async () => null, sendToClaude: async ({text}) => { await post('tell', {text}); return {threadId: 'local'}; }}),
    sample: async () => (await status()).sample ? {json: prompt => post('sample', {prompt})} : null
  };
  window.claude = {use: async name => parts[name] ? parts[name]() : null};
  window.studio = {post, pull, status};
  loop();
})();
