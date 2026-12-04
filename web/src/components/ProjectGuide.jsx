import { useState } from 'react';
import { get } from '@legacy/api.js';
import { go } from '../router.js';
import { Badge, Card, ErrorBox, Skeleton, useAsync } from './ui.jsx';

// "Understand this project": what it is, where it starts, how it runs and what every part is responsible for.
export default function ProjectGuide({ id }) {
  const q = useAsync(() => get(`/api/v1/analyses/${id}/project-guide`), [id]);
  const [open, setOpen] = useState(null); const [all, setAll] = useState(false);
  if (q.loading) return <Skeleton h={260} />;
  if (q.error) return <ErrorBox error={q.error} retry={q.reload} />;
  const g = q.data;
  const file = (p, line) => go(`/a/${id}/files`, line ? { path: p, line: String(line) } : { path: p });
  return (
    <div className="stack-lg pg">
      <Card className="stack"><h2>What this project is</h2>
        {g.about ? <><p className="pg-about">{g.about}</p><p className="small muted">From <button type="button" className="linklike mono" onClick={() => file(g.about_from)}>{g.about_from}</button></p></> : <p className="muted">The repository has no readme text Raven could use. The parts below are worked out from the code.</p>}
        {g.technology.length ? <div className="pg-tech">{g.technology.map((t) => <span key={t.name} title={t.what}><b>{t.name}</b> {t.what}</span>)}</div> : null}</Card>

      <Card className="stack"><h2>Start here</h2>
        {!g.entry_points.length ? <p className="small muted">Raven found no obvious starting file (no launcher, application object or start command).</p> : g.entry_points.slice(0, 3).map((e, i) => (
          <div key={e.path} className={'pg-entry' + (i === 0 ? ' main' : '')}>
            <div className="row">{i === 0 ? <Badge kind="ok">main entry point</Badge> : null}<button type="button" className="linklike mono" onClick={() => file(e.path)}>{e.path}</button></div>
            <p>{e.summary}</p><p className="small muted">Why: {e.why}.</p>
            {e.run.map((r) => <code key={r} className="fg-cmd">{r}</code>)}
            {i === 0 && e.steps.length ? <ol className="fg-steps">{e.steps.map((s) => <li key={s.line + s.text}>{s.text} <button type="button" className="linklike small" onClick={() => file(e.path, s.line)}>line {s.line}</button></li>)}</ol> : null}
          </div>))}
        {g.commands.length ? <details><summary className="small">Start commands declared in the repository ({g.commands.length})</summary><ul className="list-reset">{g.commands.map((c) => <li key={c.command + c.from}><code className="fg-cmd">{c.command}</code><span className="small muted"> from {c.from}</span></li>)}</ul></details> : null}</Card>

      <Card className="stack"><h2>The parts, and what every file is for</h2><p className="small muted">Open a part to read a line about each file. Select a file for the full explanation.</p>
        {g.parts.map((p) => (
          <div key={p.area} className={'pg-part area-' + p.area}>
            <button type="button" className="pg-part-head" aria-expanded={open === p.area} onClick={() => { setOpen(open === p.area ? null : p.area); setAll(false); }}><span><b>{p.label}</b><span className="small muted">{p.blurb}</span></span><span className="small mono">{p.count} file{p.count === 1 ? '' : 's'} {open === p.area ? '▾' : '▸'}</span></button>
            {open === p.area ? <ul className="list-reset">{(all ? p.files : p.files.slice(0, 12)).map((f) => <li key={f.path}><button type="button" className="linklike mono" onClick={() => file(f.path)}>{f.path}</button><span>{f.summary}</span></li>)}
              {p.files.length > 12 ? <li><button type="button" className="btn sm" onClick={() => setAll(!all)}>{all ? 'Show fewer' : `Show all ${p.files.length}`}</button></li> : null}</ul> : null}
          </div>))}</Card>

      {g.endpoints.length ? <Card className="stack"><h2>What the backend can be asked to do ({g.endpoints.length})</h2>
        <details open={g.endpoints.length <= 12}><summary className="small">Show endpoints</summary><ul className="list-reset pg-eps">{g.endpoints.map((e) => <li key={e.route + e.path + e.line}><button type="button" className="linklike mono" onClick={() => file(e.path, e.line)}>{e.route}</button><span className="small">{e.summary}</span><span className="small muted mono">{e.path}</span></li>)}</ul></details></Card> : null}
    </div>
  );
}
