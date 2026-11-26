async function call(method, path, body) {
  const res = await fetch(`/api${path}`, {
    method,
    headers: body ? { "Content-Type": "application/json" } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.detail || `Request failed (${res.status})`);
  return data;
}

export const api = {
  health: () => call("GET", "/health"),
  products: () => call("GET", "/products"),
  sync: () => call("POST", "/sync"),
  generate: (ids) => call("POST", "/generate", { product_ids: ids }),
  edit: (id, content) => call("PUT", `/drafts/${id}`, content),
  approve: (ids) => call("POST", "/approve", { product_ids: ids }),
  reject: (ids) => call("POST", "/reject", { product_ids: ids }),
  publish: (ids) => call("POST", "/publish", { product_ids: ids }),
  rollback: (id) => call("POST", `/rollback/${id}`),
  getVoice: () => call("GET", "/brand-voice"),
  saveVoice: (v) => call("PUT", "/brand-voice", v),
};
