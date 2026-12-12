// All calls go through Vite's dev proxy (/api -> :2801), so no hard-coded
// base URL is needed in dev or prod.

async function req(method, path, body) {
  const opts = { method, headers: { 'Content-Type': 'application/json' } };
  if (body !== undefined) opts.body = JSON.stringify(body);
  const r = await fetch(path, opts);
  if (!r.ok) {
    const err = await r.json().catch(() => ({ detail: r.statusText }));
    throw new Error(err.detail || r.statusText);
  }
  return r.json();
}

export const api = {
  suite: () => req('GET', '/api/suite'),
  considerations: () => req('GET', '/api/considerations'),
  refresh: () => req('POST', '/api/refresh'),
  settle: (repo, clump) => req('POST', '/api/ledger/settle', { repo, clump }),
  leafOrder: (slugs) => req('POST', '/api/ledger/leaf-order', { slugs }),
  assign: (leaf, qid) => req('POST', '/api/semantics/assign', { leaf, qid }),
};
