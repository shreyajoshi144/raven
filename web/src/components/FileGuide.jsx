import { useState } from 'react';
import { api, get } from '@legacy/api.js';
import { go } from '../router.js';
import { Badge, ErrorBox, Skeleton, Spinner, useAsync } from './ui.jsx';

// "What does this file do?" Used by the Map side panel and the Files screen, so both always say the same thing.
const lines = (s, e) => (e && e !== s ? `${s}-${e}` : String(s));
const Source = ({ s }) => <span className="fg-src" title={s === 'author' ? 'Written by the authors (docstring or comment)' : 'Worked out by Raven from the code itself'}>{s === 'author' ? 'author’s words' : 'from the code'}</span>;

function Symbol({ f, jump }) {
  return (
    <li className="fg-sym">
      <div className="fg-sym-head"><button type="button" className="linklike mono" onClick={() => jump(f.line, f.end_line)} title="Show these lines">{f.name}</button>{f.route ? <Badge kind="info">{f.route}</Badge> : null}<span className="small muted">lines {lines(f.line, f.end_line)}</span></div>
      <p>{f.summary} {f.source ? <Source s={f.source} /> : null}</p>
      {f.detail?.length || f.does?.length ? <ul>{(f.detail || []).map((d) => <li key={d}>{d}</li>)}{f.does?.length ? <li>It {f.does.join(', ')}.</li> : null}</ul> : null}
      {f.takes?.length || f.returns ? <p className="small muted">{f.takes?.length ? <>Takes <span className="mono">{f.takes.join(', ')}</span></> : null}{f.returns ? <> · returns <span className="mono">{f.returns}</span></> : null}</p> : null}
    </li>
  );
}

function AiPanel({ id, path, g, jump }) {
  const [ai, setAi] = useState(g.ai); const [busy, setBusy] = useState(false); const [err, setErr] = useState(null);
  const run = async () => { setBusy(true); setErr(null); try { setAi(await api(`/api/v1/analyses/${id}/file-guide/ai?path=${encodeURIComponent(path)}`, { method: 'POST', body: {} })); } catch (e) { setErr(e); } setBusy(false); };
  if (!ai) {
    return (<div className="fg-ai-ask">{g.ai_available ? <button className="btn sm" type="button" disabled={busy} onClick={run}>Explain in more depth with AI</button> : <span className="small muted">An AI walk-through is available when an AI provider is configured.</span>}
      {busy ? <Spinner label="Reading the file…" /> : null}{err ? <ErrorBox error={err} /> : null}</div>);
  }
  return (<section className="fg-ai"><div className="row"><h3>AI walk-through</h3><Badge kind="warn" title="Written by a language model from this file only. Check the lines it points to.">AI, check the lines</Badge></div>
    <p>{ai.summary}</p>
    {ai.how_it_works?.length ? <ol>{ai.how_it_works.map((s, i) => <li key={i}>{s}</li>)}</ol> : null}
    {ai.parts?.length ? <ul className="list-reset">{ai.parts.map((p) => <li key={p.name + p.start_line} className="fg-sym"><button type="button" className="linklike mono" onClick={() => jump(p.start_line, p.end_line)}>{p.name}</button> <span className="small muted">lines {lines(p.start_line, p.end_line)}</span><p>{p.explanation}</p></li>)}</ul> : null}</section>);
}

export default function FileGuide({ id, path, onJump, onOpenFile }) {
  const q = useAsync(() => get(`/api/v1/analyses/${id}/file-guide?path=${encodeURIComponent(path)}`), [id, path]);
  if (q.loading) return <Skeleton h={160} />;
  if (q.error) return <ErrorBox error={q.error} retry={q.reload} />;
  const g = q.data;
  const jump = onJump || ((s, e) => go(`/a/${id}/files`, { path, line: lines(s, e) }));
  const open = onOpenFile || ((p) => go(`/a/${id}/files`, { path: p }));
  const publicFns = g.functions.filter((f) => !f.private), helpers = g.functions.filter((f) => f.private);
  const rel = (title, items, empty) => (<div><h3>{title}</h3>{items.length ? <div className="fg-links">{items.slice(0, 20).map((p) => <button key={p} type="button" className="linklike mono small" onClick={() => open(p)} title={p}>{p}</button>)}{items.length > 20 ? <span className="small muted">+{items.length - 20} more</span> : null}</div> : <p className="small muted">{empty}</p>}</div>);
  return (
    <div className="fg stack" key={path}>
      <section><div className="row"><Badge kind="info">{g.category}</Badge><Source s={g.purpose_source} /></div>
        <h3>What this file does</h3><p className="fg-purpose">{g.purpose}</p>{(g.purpose_more || []).map((p) => <p key={p} className="small">{p}</p>)}</section>
      {g.run?.length ? <section><h3>How to run it</h3>{g.run.map((r) => <code key={r} className="fg-cmd">{r}</code>)}{g.options?.length ? <ul className="small mono">{g.options.map((o) => <li key={o}>{o}</li>)}</ul> : null}</section> : null}
      {g.steps?.length && (g.run?.length || !g.functions.length) ? <section><h3>What happens, in order</h3><ol className="fg-steps">{g.steps.map((s) => <li key={s.line + s.text}><span>{s.text}</span> <button type="button" className="linklike small" onClick={() => jump(s.line, s.line)}>line {s.line}</button></li>)}</ol></section> : null}
      {g.endpoints?.length ? <section><h3>{path.endsWith('.py') ? 'Requests it answers' : 'Requests it sends'}</h3><ul className="list-reset">{g.endpoints.map((e) => <li key={e.route + e.line} className="fg-ep"><button type="button" className="linklike mono" onClick={() => jump(e.line, e.line)}>{e.route}</button><span className="small">{e.summary}</span></li>)}</ul></section> : null}
      {g.classes?.length ? <section><h3>Classes</h3><ul className="list-reset">{g.classes.map((c) => <li key={c.name} className="fg-sym"><div className="fg-sym-head"><button type="button" className="linklike mono" onClick={() => jump(c.line, c.end_line)}>{c.name}</button><span className="small muted">lines {lines(c.line, c.end_line)}</span></div><p>{c.summary} <Source s={c.source} /></p>
        {c.methods.length ? <details open={c.methods.length <= 3}><summary className="small">{c.methods.length} method(s)</summary><ul className="list-reset">{c.methods.map((m) => <Symbol key={m.name + m.line} f={m} jump={jump} />)}</ul></details> : null}</li>)}</ul></section> : null}
      {publicFns.length ? <section><h3>Functions</h3><ul className="list-reset">{publicFns.map((f) => <Symbol key={f.name + f.line} f={f} jump={jump} />)}</ul></section> : null}
      {helpers.length ? <details><summary className="small">{helpers.length} internal helper(s)</summary><ul className="list-reset">{helpers.map((f) => <Symbol key={f.name + f.line} f={f} jump={jump} />)}</ul></details> : null}
      {g.env?.length ? <section><h3>Settings it reads</h3><p className="small">{g.env.map((e) => <code key={e.name} className="fg-env">{e.name}</code>)}</p></section> : null}
      {g.uses?.length ? <section><h3>Libraries it uses</h3><ul className="small">{g.uses.map((u) => <li key={u.name}><span className="mono">{u.name}</span>: {u.what}</li>)}</ul></section> : null}
      <section className="fg-conn">{rel('Depends on', g.depends_on, 'No other project file.')}{rel('Used by', g.used_by, 'No project file imports this.')}</section>
      <AiPanel id={id} path={path} g={g} jump={jump} />
    </div>
  );
}
