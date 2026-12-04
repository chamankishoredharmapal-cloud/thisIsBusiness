import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { NavLink, Route, Routes, useLocation, useSearchParams } from "react-router-dom";
import { ago, get, syncNow } from "./api.js";
import Overview from "./pages/Overview.jsx";
import Sales from "./pages/Sales.jsx";
import Customers, { CustomerDetail } from "./pages/Customers.jsx";
import Items, { ItemDetail } from "./pages/Items.jsx";
import Outstanding from "./pages/Outstanding.jsx";
import Firms from "./pages/Firms.jsx";
import Voice from "./pages/Voice.jsx";
import { Icon } from "./components/ui.jsx";

const Ctx = createContext(null);
export const useDash = () => useContext(Ctx);

const NAV = [
  ["/", "Overview", "grid"],
  ["/sales", "Sales", "receipt"],
  ["/customers", "Customers", "users"],
  ["/items", "Items", "box"],
  ["/outstanding", "Outstanding", "clock"],
  ["/firms", "Firms", "building"],
  ["/voice", "Voice", "mic"],
];

function useTheme() {
  const [theme, setTheme] = useState(() => {
    try { return localStorage.getItem("theme") || "auto"; } catch { return "auto"; }
  });
  useEffect(() => {
    if (theme === "auto") document.documentElement.removeAttribute("data-theme");
    else document.documentElement.setAttribute("data-theme", theme);
    try { localStorage.setItem("theme", theme); } catch { /* per-viewer convenience only */ }
  }, [theme]);
  return [theme, setTheme];
}

export default function App() {
  const [params, setParams] = useSearchParams();
  const firm = params.get("firm") || "all";
  const [firms, setFirms] = useState([]);
  const [status, setStatus] = useState(null);
  const [syncing, setSyncing] = useState(false);
  const [syncMsg, setSyncMsg] = useState(null);
  const [version, setVersion] = useState(0);         // bumps after a successful sync -> pages refetch
  const [theme, setTheme] = useTheme();
  const [navOpen, setNavOpen] = useState(false);
  const voicePage = useLocation().pathname.startsWith("/voice");   // the voice panel needs no sales snapshot

  const loadStatus = useCallback(() => get("/sync/status").then(setStatus).catch(() => setStatus(null)), []);
  useEffect(() => { loadStatus(); }, [loadStatus, version]);
  useEffect(() => { get("/firms").then((r) => setFirms(r.firms)).catch(() => setFirms([])); }, [version]);

  const setFirm = (f) => {
    const p = new URLSearchParams(params);
    if (f === "all") p.delete("firm"); else p.set("firm", f);
    setParams(p);
  };

  async function onSync() {
    setSyncing(true);
    setSyncMsg(null);
    try {
      const r = await syncNow();
      if (r.ok) {
        setSyncMsg({ ok: true, text: `Synced ${r.counts.sales} sales, ${r.counts.parties} customers, ${r.counts.items} items` });
        setVersion((v) => v + 1);
      } else {
        setSyncMsg({ ok: false, text: `Sync failed (${r.error_code}): ${r.error}. Showing the previous snapshot.` });
        loadStatus();
      }
    } catch (e) {
      setSyncMsg({ ok: false, text: `Sync failed: ${e.message}` });
    } finally {
      setSyncing(false);
    }
  }

  const snap = status?.snapshot;
  const fixture = status?.source_kind === "fixture" || snap?.source_kind === "fixture";
  const firmName = firm === "all" ? "All firms" : firms.find((f) => String(f.firm_id) === firm)?.name || `Firm ${firm}`;

  return (
    <Ctx.Provider value={{ firm, firms, firmName, version, setFirm }}>
      <div className={`shell ${navOpen ? "nav-open" : ""}`}>
        <aside className="side">
          <div className="brand">
            <span className="logo"><Icon name="bars" /></span>
            <div>
              <div className="brand-name">yes pani-leedu</div>
              <div className="brand-sub">Read-only · from Vyapar</div>
            </div>
          </div>
          <nav>
            {NAV.map(([to, label, icon]) => (
              <NavLink key={to} to={{ pathname: to, search: firm === "all" ? "" : `?firm=${firm}` }} end={to === "/"}
                className={({ isActive }) => `nav-link ${isActive ? "active" : ""}`} onClick={() => setNavOpen(false)}>
                <Icon name={icon} /> {label}
              </NavLink>
            ))}
          </nav>
          <div className="side-foot">
            <div className="ro-note"><Icon name="lock" /> Nothing here can change Vyapar. Invoices and payments are edited in Vyapar only.</div>
            <div className="theme-switch" role="group" aria-label="Theme">
              {["auto", "light", "dark"].map((t) => (
                <button key={t} className={theme === t ? "on" : ""} onClick={() => setTheme(t)}>{t}</button>
              ))}
            </div>
          </div>
        </aside>

        <div className="main">
          <header className="top">
            <button className="icon-btn menu" onClick={() => setNavOpen(!navOpen)} aria-label="Menu"><Icon name="menu" /></button>
            <div className="firm-pick">
              <label htmlFor="firm">Firm</label>
              <select id="firm" value={firm} onChange={(e) => setFirm(e.target.value)}>
                <option value="all">All firms</option>
                {firms.map((f) => <option key={f.firm_id} value={String(f.firm_id)}>{f.name}</option>)}
              </select>
            </div>
            <div className="sync">
              <span className={`dot ${status?.stale ? "warn" : snap ? "ok" : "off"}`} />
              <span className="sync-text">
                {snap ? <>Synced {ago(snap.synced_at)}</> : "Not synced yet"}
                {status?.stale && <b className="stale"> · last sync failed</b>}
              </span>
              <button className="btn" onClick={onSync} disabled={syncing}>
                <Icon name="refresh" className={syncing ? "spin" : ""} /> {syncing ? "Syncing…" : "Sync now"}
              </button>
            </div>
          </header>

          {fixture && <div className="banner fixture"><b>TEST FIXTURE DATA</b> — not from Vyapar. Start without <code>--fixture</code> for real data.</div>}
          {status?.stale && (
            <div className="banner warn">
              Last sync failed ({status.last_attempt.error_code}: {status.last_attempt.error}). Numbers below are from the
              snapshot of {new Date(snap.synced_at).toLocaleString("en-IN")}.
            </div>
          )}
          {syncMsg && <div className={`banner ${syncMsg.ok ? "ok" : "warn"}`} onClick={() => setSyncMsg(null)}>{syncMsg.text}</div>}
          {snap?.warnings?.length > 0 && (
            <details className="banner note"><summary>{snap.warnings.length} data check note(s) from the last sync</summary>
              <ul>{snap.warnings.map((w, i) => <li key={i}>{w}</li>)}</ul></details>
          )}

          <main className="content">
            {status && !status.has_snapshot && !voicePage ? (
              <div className="empty big">
                <Icon name="refresh" />
                <h2>No data yet</h2>
                <p>Press <b>Sync now</b> to read Vyapar (read-only) and build the local snapshot.</p>
                {status.last_attempt && !status.last_attempt.ok && <p className="err">Last attempt: {status.last_attempt.error_code} — {status.last_attempt.error}</p>}
              </div>
            ) : (
              <Routes>
                <Route path="/" element={<Overview />} />
                <Route path="/sales" element={<Sales />} />
                <Route path="/customers" element={<Customers />} />
                <Route path="/customers/:id" element={<CustomerDetail />} />
                <Route path="/items" element={<Items />} />
                <Route path="/items/:id" element={<ItemDetail />} />
                <Route path="/outstanding" element={<Outstanding />} />
                <Route path="/firms" element={<Firms />} />
                <Route path="/voice" element={<Voice />} />
              </Routes>
            )}
          </main>
          <footer className="foot">
            {snap && <>Source: {snap.source_kind === "fixture" ? "test fixture" : "Vyapar company file (read-only copy)"} · snapshot {new Date(snap.synced_at).toLocaleString("en-IN")} · {snap.source_counts.sales} sales · {snap.source_counts.parties} customers · {snap.source_counts.items} items</>}
          </footer>
        </div>
      </div>
    </Ctx.Provider>
  );
}
