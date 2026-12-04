import { useState } from 'react';
import { get, post } from '@legacy/api.js';
import { go } from '../router.js';
import { Card, Eyebrow, ErrorBox, Badge } from '../components/ui.jsx';

function PasswordCard() {
  const [cur, setCur] = useState(''); const [next, setNext] = useState(''); const [again, setAgain] = useState(''); const [msg, setMsg] = useState(null); const [error, setError] = useState(null); const [busy, setBusy] = useState(false);
  const mismatch = again.length > 0 && next !== again;
  const save = async (e) => { e.preventDefault(); setError(null); setMsg(null); if (next !== again) return; setBusy(true);
    try { await post('/api/v1/auth/change-password', { current_password: cur, new_password: next }); setCur(''); setNext(''); setAgain(''); setMsg('Password changed. Every other signed-in device was signed out.'); } catch (x) { setError(x); } setBusy(false); };
  return (
    <Card className="stack"><h2>Change password</h2>
      <form className="stack" onSubmit={save}>
        <div className="field"><label htmlFor="cp-cur">Current password</label><input id="cp-cur" type="password" autoComplete="current-password" value={cur} onChange={(e) => setCur(e.target.value)} required /></div>
        <div className="field"><label htmlFor="cp-new">New password</label><input id="cp-new" type="password" autoComplete="new-password" value={next} onChange={(e) => setNext(e.target.value)} required minLength={10} /><p className="hint">At least 10 characters.</p></div>
        <div className="field"><label htmlFor="cp-again">New password again</label><input id="cp-again" type="password" autoComplete="new-password" value={again} onChange={(e) => setAgain(e.target.value)} required aria-invalid={mismatch} />{mismatch ? <p className="hint bad-text">The two passwords do not match.</p> : null}</div>
        {error ? <ErrorBox error={error} /> : null}{msg ? <div className="banner ok" role="status">{msg}</div> : null}
        <div><button className="btn primary" type="submit" disabled={busy || !cur || next.length < 10 || next !== again}>Change password</button></div>
      </form></Card>
  );
}

function DeleteCard({ setUser }) {
  const [open, setOpen] = useState(false); const [pw, setPw] = useState(''); const [word, setWord] = useState(''); const [error, setError] = useState(null); const [busy, setBusy] = useState(false);
  const remove = async (e) => { e.preventDefault(); setBusy(true); setError(null); try { await post('/api/v1/auth/delete-account', { password: pw, confirm: word }); go('/'); setUser(null); } catch (x) { setError(x); setBusy(false); } };
  return (
    <Card className="stack"><h2>Delete account</h2><p className="small muted">Removes your account with every analysis, question and pull-request review. This cannot be undone.</p>
      {!open ? <div><button className="btn danger" type="button" onClick={() => setOpen(true)}>Delete my account…</button></div> : (
        <form className="stack" onSubmit={remove}>
          <div className="field"><label htmlFor="del-pw">Your password</label><input id="del-pw" type="password" autoComplete="current-password" value={pw} onChange={(e) => setPw(e.target.value)} required /></div>
          <div className="field"><label htmlFor="del-word">Type DELETE to confirm</label><input id="del-word" value={word} onChange={(e) => setWord(e.target.value)} autoComplete="off" required /></div>
          {error ? <ErrorBox error={error} /> : null}
          <div className="row"><button className="btn danger" type="submit" disabled={busy || !pw || word !== 'DELETE'}>Delete everything</button><button className="btn" type="button" onClick={() => { setOpen(false); setPw(''); setWord(''); setError(null); }}>Cancel</button></div>
        </form>)}
    </Card>
  );
}

export default function Security({ user, setUser }) {
  const [setup, setSetup] = useState(null); const [codes, setCodes] = useState(null); const [code, setCode] = useState(''); const [pw, setPw] = useState('');
  const [error, setError] = useState(null); const [busy, setBusy] = useState(false);
  const refresh = async () => setUser((await get('/api/v1/me')).user);
  const act = (fn) => async (e) => { e?.preventDefault(); setBusy(true); setError(null); try { await fn(); } catch (x) { setError(x); } finally { setBusy(false); } };
  const start = act(async () => { setSetup(await post('/api/v1/auth/2fa/setup', { password: pw })); setPw(''); });
  const enable = act(async () => { setCodes((await post('/api/v1/auth/2fa/enable', { code })).recovery_codes); setSetup(null); setCode(''); await refresh(); });
  const disable = act(async () => { await post('/api/v1/auth/2fa/disable', { password: pw, code }); setPw(''); setCode(''); setCodes(null); await refresh(); });
  return (
    <div className="page stack-lg">
      <div><Eyebrow>Account</Eyebrow><h1>Account &amp; security</h1></div>
      <Card className="stack">
        <div className="row spread"><h2>Account</h2>{user.email_verified ? <Badge kind="ok">email verified</Badge> : <Badge kind="warn">email not verified</Badge>}</div>
        <p className="small muted mono">{user.email}</p>
      </Card>
      <Card className="stack">
        <div className="row spread"><h2>Two-factor authentication</h2>{user.totp_enabled ? <Badge kind="ok">on</Badge> : <Badge>off</Badge>}</div>
        <p className="small muted">Use an authenticator app (1Password, Authy, Google Authenticator…). You will enter a 6-digit code after your password.</p>
        {error ? <ErrorBox error={error} /> : null}
        {codes ? (
          <div className="banner warn"><div><strong>Save these recovery codes now.</strong> Each works once if you lose your device, and they are not shown again.
            <pre className="codes">{codes.join('\n')}</pre><button className="btn sm" type="button" onClick={() => navigator.clipboard?.writeText(codes.join('\n'))}>Copy</button> <button className="btn sm" type="button" onClick={() => setCodes(null)}>I saved them</button></div></div>
        ) : null}
        {!user.totp_enabled && !setup ? (
          <form className="stack" onSubmit={start}>
            <div className="field"><label htmlFor="mfa-pw">Your password</label><input id="mfa-pw" type="password" value={pw} onChange={(e) => setPw(e.target.value)} autoComplete="current-password" required /></div>
            <div><button className="btn primary" type="submit" disabled={busy || !pw}>Set up two-factor</button></div>
          </form>) : null}
        {setup ? (
          <form className="stack" onSubmit={enable}>
            <p className="small">Add this key to your authenticator app (choose “enter a setup key”, time-based):</p>
            <pre className="codes" data-testid="totp-secret">{setup.secret}</pre>
            <p className="small muted">Or open <a href={setup.uri}>the otpauth link</a> on a device with an authenticator.</p>
            <div className="field"><label htmlFor="c">Code from the app</label><input id="c" value={code} onChange={(e) => setCode(e.target.value)} inputMode="numeric" autoComplete="one-time-code" maxLength={10} required /></div>
            <div><button className="btn primary" type="submit" disabled={busy}>Turn on</button></div>
          </form>
        ) : null}
        {user.totp_enabled ? (
          <form className="stack" onSubmit={disable}>
            <div className="field"><label htmlFor="p">Password</label><input id="p" type="password" value={pw} onChange={(e) => setPw(e.target.value)} autoComplete="current-password" required /></div>
            <div className="field"><label htmlFor="c2">Current code or recovery code</label><input id="c2" value={code} onChange={(e) => setCode(e.target.value)} autoComplete="one-time-code" required /></div>
            <div><button className="btn" type="submit" disabled={busy}>Turn off</button></div>
          </form>
        ) : null}
      </Card>
      <PasswordCard />
      <DeleteCard setUser={setUser} />
    </div>
  );
}
