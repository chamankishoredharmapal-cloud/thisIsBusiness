import { useEffect, useState } from "react";
import { emergencyStop, get } from "../api.js";
import { Card, Empty, PageHead } from "../components/ui.jsx";

// Display only. Approving, typing the password and resuming after a stop happen ONLY in the Vyapar Commands window.
const FIELDS = [["name", "Operation"], ["security", "Security"], ["status", "Status"]];

function Row({ label, children }) {
  if (children === null || children === undefined || children === "") return null;
  return <div className="vrow"><span>{label}</span><div>{children}</div></div>;
}

function Obj({ value }) {
  if (!value || typeof value !== "object") return null;
  const entries = Object.entries(value).filter(([k, v]) => k !== "operation" && v !== null && v !== "");
  if (!entries.length) return null;
  return <dl className="vobj">{entries.map(([k, v]) => <div key={k}><dt>{k.replaceAll("_", " ")}</dt><dd>{typeof v === "object" ? JSON.stringify(v) : String(v)}</dd></div>)}</dl>;
}

export default function Voice() {
  const [s, setS] = useState(null);
  const [err, setErr] = useState(null);
  const [stopMsg, setStopMsg] = useState(null);
  const [stopping, setStopping] = useState(false);

  useEffect(() => {
    let live = true;
    const load = () => get("/voice").then((r) => { if (live) { setS(r); setErr(null); } }).catch((e) => live && setErr(e));
    load();
    const t = setInterval(load, 2000);
    return () => { live = false; clearInterval(t); };
  }, []);

  async function onStop() {
    setStopping(true);
    try {
      const r = await emergencyStop();
      setStopMsg(r.stopped ? r.detail : (r.detail || "The stop was not accepted."));
    } catch (e) {
      setStopMsg(`Stop failed: ${e.message}. Press the Pause key or click STOP in the command window.`);
    } finally {
      setStopping(false);
    }
  }

  const op = s?.operation;
  const pend = s?.pending;
  const stop = s?.emergency_stop || (s?.stop_file ? { stop_file: true } : null);

  return (
    <>
      <PageHead title="Voice" sub="What the Vyapar Commands window is doing — display only">
        <button className="btn stop" onClick={onStop} disabled={stopping} aria-label="Emergency stop">■ Emergency stop</button>
      </PageHead>
      {stopMsg && <div className="banner warn">{stopMsg}</div>}
      {err && <div className="banner warn">The voice status can't be read: {err.message}</div>}
      {s && !s.available && <Empty title="The command window is not running">{s.detail}</Empty>}
      {s?.available && (
        <div className="voice-grid">
          {s.stale && <div className="banner warn wide">No update for {s.age_seconds ?? "?"} s — the command window may be closed or busy.</div>}
          {stop && <div className="banner bad wide"><b>EMERGENCY STOP</b> — {stop.reason || "STOP requested"}. No automated input. A person must click RESUME in the command window.</div>}
          {s.unresolved?.length > 0 && (
            <div className="banner bad wide"><b>UNCERTAIN RESULT — writes are blocked.</b>
              <ul>{s.unresolved.map((u) => <li key={u.op_id}>{u.operation} ({u.op_id}){u.detail ? `: ${u.detail}` : ""}</li>)}</ul>
              Check Vyapar, then reconcile it in the command window.</div>
          )}
          <Card title="Heard" sub={`State: ${s.state || "—"}`}>
            <p className="heard">{s.heard ? `“${s.heard}”` : <span className="muted">— (hidden while a password is asked for)</span>}</p>
            <Row label="Reply">{s.reply}</Row>
            <Row label="Company">{s.company}</Row>
            <Row label="Firm">{s.firm}</Row>
          </Card>
          <Card title="Understood" sub="The strict command the executor received">
            {!op ? <Empty title="No operation yet" /> : (
              <>
                {FIELDS.map(([k, l]) => <Row key={k} label={l}>{op[k]}</Row>)}
                <Row label="Command"><Obj value={op.command} /></Row>
                <Row label="Bill / record"><Obj value={op.target} /></Row>
                <Row label="Result">{op.say}</Row>
                <Row label="Verified">{op.verification}</Row>
              </>
            )}
          </Card>
          <Card title="Waiting for a person" sub="Approve and passwords: only in the command window">
            {!pend ? <Empty title="Nothing is waiting" /> : (
              <>
                <Row label="Stage">{pend.stage}</Row>
                <Row label="Operation">{pend.operation}</Row>
                <Row label="Question">{pend.question}</Row>
                <Row label="Preview">{pend.approval_summary}</Row>
                {pend.auth_required && <p className="muted">A password is needed: type it by hand in the command window's password box.</p>}
              </>
            )}
          </Card>
          <Card title="Switched off" sub="Registered but not allowed to run here">
            {!s.disabled?.length ? <Empty title="None" /> : (
              <ul className="disabled-list">{s.disabled.map((d) => <li key={d.operation}><b>{d.operation}</b><span>{d.reason}</span></li>)}</ul>
            )}
          </Card>
        </div>
      )}
    </>
  );
}
