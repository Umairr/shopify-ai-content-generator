import { useCallback, useEffect, useMemo, useState } from "react";
import { api } from "./api.js";

const STATUS = {
  none: { label: "Not generated", tone: "muted" },
  needs_review: { label: "Needs review", tone: "warn" },
  approved: { label: "Approved", tone: "info" },
  published: { label: "Published", tone: "ok" },
  rejected: { label: "Rejected", tone: "muted" },
  failed: { label: "Failed", tone: "bad" },
};
const FILTERS = ["all", "none", "needs_review", "approved", "published", "failed"];
const LIMITS = { title: 70, seo_title: 60, seo_description: 160, image_alt: 125 };

const statusOf = (row) => row.draft?.status || "none";
const textOf = (html) => {
  const el = document.createElement("div");
  el.innerHTML = html || "";
  return el.textContent || "";
};
const wordCount = (html) => textOf(html).split(/\s+/).filter(Boolean).length;
const shortId = (id) => id.split("/").pop();

function Pill({ status }) {
  const s = STATUS[status];
  return <span className={`pill ${s.tone}`}>{s.label}</span>;
}

function Thumb({ product }) {
  if (product.image_url) return <img className="thumb" src={product.image_url} alt={product.image_alt || ""} />;
  const hue = [...product.title].reduce((a, c) => a + c.charCodeAt(0), 0) % 360;
  return (
    <div className="thumb letter" style={{ background: `hsl(${hue} 45% 92%)`, color: `hsl(${hue} 45% 30%)` }}>
      {product.title[0]}
    </div>
  );
}

function Counter({ value, max }) {
  const n = (value || "").length;
  return <span className={`counter ${n > max ? "over" : ""}`}>{n}/{max}</span>;
}

function Field({ label, name, value, onChange, max, multiline, hint }) {
  return (
    <label className="field">
      <span className="field-label">
        {label} {max && <Counter value={value} max={max} />}
      </span>
      {multiline ? (
        <textarea value={value} onChange={(e) => onChange(name, e.target.value)} rows={multiline} />
      ) : (
        <input value={value} onChange={(e) => onChange(name, e.target.value)} />
      )}
      {hint && <span className="hint">{hint}</span>}
    </label>
  );
}

function Review({ row, onAction, busy }) {
  const { product, draft } = row;
  const [form, setForm] = useState(null);
  const [preview, setPreview] = useState(true);

  useEffect(() => {
    setForm(draft?.content ? { ...draft.content, tags: draft.content.tags.join(", ") } : null);
  }, [draft]);

  const original = draft?.original || product;
  const dirty = form && draft?.content && JSON.stringify({ ...form, tags: undefined }) !==
    JSON.stringify({ ...draft.content, tags: undefined }) || (form && draft?.content && form.tags !== draft.content.tags.join(", "));
  const set = (k, v) => setForm((f) => ({ ...f, [k]: v }));
  const payload = () => ({ ...form, tags: form.tags.split(",").map((t) => t.trim()).filter(Boolean) });
  const errors = draft?.issues?.filter((i) => i.severity === "error") || [];
  const warnings = draft?.issues?.filter((i) => i.severity === "warning") || [];
  const status = statusOf(row);

  return (
    <section className="review">
      <header className="review-head">
        <div>
          <div className="eyebrow">{product.product_type || "Product"} · {product.vendor} · #{shortId(product.id)}</div>
          <h2>{product.title}</h2>
        </div>
        <Pill status={status} />
      </header>

      {!draft && (
        <div className="empty">
          <p>No AI copy yet for this product.</p>
          <button className="primary" disabled={busy} onClick={() => onAction("generate", [product.id])}>Generate copy</button>
        </div>
      )}

      {draft?.status === "failed" && (
        <div className="banner bad">
          Generation failed after retries: <code>{draft.error}</code>
          <button disabled={busy} onClick={() => onAction("generate", [product.id])}>Try again</button>
        </div>
      )}

      {form && (
        <>
          {(errors.length > 0 || warnings.length > 0) && (
            <ul className="issues">
              {errors.map((i, n) => <li key={`e${n}`} className="bad">● {i.message}</li>)}
              {warnings.map((i, n) => <li key={`w${n}`} className="warn">● {i.message}</li>)}
            </ul>
          )}
          {draft.issues?.length === 0 && <div className="banner ok">All quality checks passed.</div>}

          <div className="compare">
            <div className="col before">
              <h3>{status === "published" ? "Original (before publish)" : "Current in store"}</h3>
              <dl>
                <dt>Title</dt><dd>{original.title}</dd>
                <dt>SEO title</dt><dd>{original.seo_title || <em>empty</em>}</dd>
                <dt>Meta description</dt><dd>{original.seo_description || <em>empty</em>}</dd>
                <dt>Tags</dt><dd>{original.tags?.length ? original.tags.join(", ") : <em>none</em>}</dd>
                <dt>Description · {wordCount(original.description_html)} words</dt>
                <dd className="html" dangerouslySetInnerHTML={{ __html: original.description_html || "<em>empty</em>" }} />
              </dl>
            </div>

            <div className="col after">
              <h3>AI draft <span className="sub">edit anything before approving</span></h3>
              <Field label="Title" name="title" value={form.title} onChange={set} max={LIMITS.title} />
              <Field label="SEO title" name="seo_title" value={form.seo_title} onChange={set} max={LIMITS.seo_title} />
              <Field label="Meta description" name="seo_description" value={form.seo_description} onChange={set}
                     max={LIMITS.seo_description} multiline={2} />
              <Field label="Tags" name="tags" value={form.tags} onChange={set} hint="Comma separated" />
              <Field label="Image alt text" name="image_alt" value={form.image_alt} onChange={set} max={LIMITS.image_alt} />
              <div className="field">
                <span className="field-label">
                  Description · {wordCount(form.description_html)} words
                  <button className="link" onClick={() => setPreview((p) => !p)}>{preview ? "Edit HTML" : "Preview"}</button>
                </span>
                {preview ? (
                  <div className="html box" dangerouslySetInnerHTML={{ __html: form.description_html }} />
                ) : (
                  <textarea rows={10} className="mono" value={form.description_html}
                            onChange={(e) => set("description_html", e.target.value)} />
                )}
              </div>
              <div className="serp">
                <div className="serp-url">yourstore.com › products › {product.handle}</div>
                <div className="serp-title">{form.seo_title}</div>
                <div className="serp-desc">{form.seo_description}</div>
              </div>
            </div>
          </div>

          <footer className="actions">
            <button disabled={busy} onClick={() => onAction("generate", [product.id])}>Regenerate</button>
            {status === "published" && (
              <button disabled={busy} onClick={() => onAction("rollback", product.id)}>Roll back to original</button>
            )}
            <span className="spacer" />
            {dirty && <button disabled={busy} onClick={() => onAction("edit", product.id, payload())}>Save edits</button>}
            <button disabled={busy || status === "rejected"} onClick={() => onAction("reject", [product.id])}>Reject</button>
            <button className="primary" disabled={busy || dirty || errors.length > 0 || status === "approved" || status === "published"}
                    title={errors.length ? "Fix the errors first" : dirty ? "Save your edits first" : ""}
                    onClick={() => onAction("approve", [product.id])}>
              {status === "published" ? "Published" : status === "approved" ? "Approved" : "Approve"}
            </button>
            {status === "approved" && (
              <button className="publish" disabled={busy} onClick={() => onAction("publish", [product.id])}>Publish to store</button>
            )}
          </footer>
        </>
      )}
    </section>
  );
}

function VoiceModal({ onClose, onSaved }) {
  const [v, setV] = useState(null);
  useEffect(() => { api.getVoice().then(setV); }, []);
  if (!v) return null;
  const set = (k, val) => setV({ ...v, [k]: val });
  return (
    <div className="modal-bg" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()}>
        <h2>Brand voice</h2>
        <p className="sub">Every draft follows these rules. Banned words are also checked after generation.</p>
        <Field label="Brand name" name="brand_name" value={v.brand_name} onChange={set} />
        <Field label="Tone" name="tone" value={v.tone} onChange={set} />
        <Field label="Audience" name="audience" value={v.audience} onChange={set} />
        <Field label="Language" name="language" value={v.language} onChange={set} />
        <Field label="Banned words" name="banned_words" value={v.banned_words.join(", ")}
               onChange={(k, val) => set(k, val.split(",").map((t) => t.trim()).filter(Boolean))} hint="Comma separated" />
        <Field label="Extra rules" name="extra_rules" value={v.extra_rules} onChange={set} multiline={3} />
        <div className="actions">
          <span className="spacer" />
          <button onClick={onClose}>Cancel</button>
          <button className="primary" onClick={async () => { await api.saveVoice(v); onSaved(); onClose(); }}>Save</button>
        </div>
      </div>
    </div>
  );
}

export default function App() {
  const [health, setHealth] = useState(null);
  const [rows, setRows] = useState([]);
  const [selected, setSelected] = useState(new Set());
  const [activeId, setActiveId] = useState(null);
  const [filter, setFilter] = useState("all");
  const [busy, setBusy] = useState(false);
  const [toast, setToast] = useState(null);
  const [voiceOpen, setVoiceOpen] = useState(false);

  const load = useCallback(async () => {
    const data = await api.products();
    setRows(data);
    setActiveId((id) => id || data[0]?.product.id);
  }, []);

  useEffect(() => {
    api.health().then(setHealth).catch(() => setToast({ tone: "bad", text: "Backend not reachable on port 8000" }));
    load();
  }, [load]);

  const notify = (text, tone = "ok") => {
    setToast({ text, tone });
    setTimeout(() => setToast(null), 4000);
  };

  const counts = useMemo(() => {
    const c = Object.fromEntries(FILTERS.map((f) => [f, 0]));
    rows.forEach((r) => { c.all++; c[statusOf(r)] = (c[statusOf(r)] || 0) + 1; });
    return c;
  }, [rows]);
  const visible = rows.filter((r) => filter === "all" || statusOf(r) === filter);
  const active = rows.find((r) => r.product.id === activeId);
  const chosen = rows.filter((r) => selected.has(r.product.id));
  const approvedIds = rows.filter((r) => statusOf(r) === "approved").map((r) => r.product.id);

  const onAction = async (kind, arg, extra) => {
    setBusy(true);
    try {
      if (kind === "generate") {
        const drafts = await api.generate(arg);
        const failed = drafts.filter((d) => d.status === "failed").length;
        notify(`Generated ${drafts.length - failed} draft(s)${failed ? `, ${failed} failed` : ""}`, failed ? "warn" : "ok");
      } else if (kind === "approve") {
        const res = await api.approve(arg);
        const bad = res.filter((r) => r.result === "error");
        notify(bad.length ? `${res.length - bad.length} approved, ${bad.length} need fixes` : `${res.length} approved`, bad.length ? "warn" : "ok");
      } else if (kind === "reject") {
        await api.reject(arg);
        notify("Rejected");
      } else if (kind === "publish") {
        const res = await api.publish(arg);
        const done = res.filter((r) => r.result === "published").length;
        const errs = res.filter((r) => r.result === "error");
        notify(errs.length ? `${done} published, ${errs.length} failed: ${errs[0].reason}` : `${done} published to the store`, errs.length ? "bad" : "ok");
      } else if (kind === "rollback") {
        await api.rollback(arg);
        notify("Rolled back to the original copy");
      } else if (kind === "edit") {
        await api.edit(arg, extra);
        notify("Edits saved and re-checked");
      } else if (kind === "sync") {
        const r = await api.sync();
        notify(`Synced ${r.synced} products`);
      }
      await load();
    } catch (e) {
      notify(e.message, "bad");
    } finally {
      setBusy(false);
    }
  };

  const toggle = (id) => setSelected((s) => { const n = new Set(s); n.has(id) ? n.delete(id) : n.add(id); return n; });
  const allVisibleSelected = visible.length > 0 && visible.every((r) => selected.has(r.product.id));

  return (
    <div className="app">
      <header className="top">
        <div className="brand">
          <div className="logo">◆</div>
          <div>
            <div className="name">Content Studio</div>
            <div className="tag">AI product copy for Shopify, reviewed before it goes live</div>
          </div>
        </div>
        <div className="modes">
          {health && (
            <>
              <span className={`mode ${health.store}`}>Store: {health.store === "demo" ? "Demo catalogue" : "Shopify"}</span>
              <span className={`mode ${health.writer}`}>Writer: {health.writer === "demo" ? "Demo template (no AI)" : health.model}</span>
            </>
          )}
          <button onClick={() => setVoiceOpen(true)}>Brand voice</button>
        </div>
      </header>

      <div className="toolbar">
        <div className="filters">
          {FILTERS.map((f) => (
            <button key={f} className={`chip ${filter === f ? "on" : ""}`} onClick={() => setFilter(f)}>
              {f === "all" ? "All" : STATUS[f].label} <b>{counts[f] || 0}</b>
            </button>
          ))}
        </div>
        <div className="bulk">
          <button disabled={busy} onClick={() => onAction("sync")}>Sync store</button>
          <button disabled={busy || !chosen.length} onClick={() => onAction("generate", chosen.map((r) => r.product.id))}>
            Generate ({chosen.length})
          </button>
          <button disabled={busy || !chosen.length} onClick={() => onAction("approve", chosen.map((r) => r.product.id))}>
            Approve ({chosen.length})
          </button>
          <button className="publish" disabled={busy || !approvedIds.length} onClick={() => onAction("publish", approvedIds)}>
            Publish approved ({approvedIds.length})
          </button>
        </div>
      </div>

      <main className="layout">
        <aside className="list">
          <div className="list-head">
            <input type="checkbox" checked={allVisibleSelected}
                   onChange={() => setSelected(allVisibleSelected ? new Set() : new Set(visible.map((r) => r.product.id)))} />
            <span>{visible.length} products</span>
          </div>
          {visible.map((r) => {
            const errs = r.draft?.issues?.filter((i) => i.severity === "error").length || 0;
            const warns = r.draft?.issues?.filter((i) => i.severity === "warning").length || 0;
            return (
              <div key={r.product.id} className={`row ${activeId === r.product.id ? "active" : ""}`}
                   onClick={() => setActiveId(r.product.id)}>
                <input type="checkbox" checked={selected.has(r.product.id)} onClick={(e) => e.stopPropagation()}
                       onChange={() => toggle(r.product.id)} />
                <Thumb product={r.product} />
                <div className="row-main">
                  <div className="row-title">{r.product.title}</div>
                  <div className="row-meta">
                    <Pill status={statusOf(r)} />
                    {errs > 0 && <span className="count bad">{errs} error{errs > 1 ? "s" : ""}</span>}
                    {warns > 0 && <span className="count warn">{warns} warning{warns > 1 ? "s" : ""}</span>}
                  </div>
                </div>
              </div>
            );
          })}
          {busy && <div className="working">Working…</div>}
        </aside>
        {active ? <Review row={active} onAction={onAction} busy={busy} /> : <section className="review empty">Select a product</section>}
      </main>

      {toast && <div className={`toast ${toast.tone}`}>{toast.text}</div>}
      {voiceOpen && <VoiceModal onClose={() => setVoiceOpen(false)} onSaved={() => notify("Brand voice saved")} />}
    </div>
  );
}
