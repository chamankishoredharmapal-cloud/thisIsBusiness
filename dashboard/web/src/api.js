// Read-only client for the local dashboard API. Non-GET calls: POST /api/sync (re-read Vyapar) and POST /api/estop
// (emergency stop - it can only stop; approving and resuming happen only in the Vyapar Commands window).
const token = () => document.querySelector('meta[name="dashboard-token"]')?.getAttribute("content") || "";
const authHeaders = () => ({ Accept: "application/json", "X-Dashboard-Token": token() });

export async function get(path, params = {}) {
  const q = new URLSearchParams(Object.entries(params).filter(([, v]) => v !== undefined && v !== null && v !== ""));
  const res = await fetch(`/api${path}${q.toString() ? `?${q}` : ""}`, { headers: authHeaders() });
  const body = await res.json().catch(() => ({ error: "BAD_RESPONSE", detail: `HTTP ${res.status}` }));
  if (!res.ok) {
    const e = new Error(body.detail || body.error || `HTTP ${res.status}`);
    e.code = body.error;
    e.status = res.status;
    throw e;
  }
  return body;
}

export async function syncNow() {
  const res = await fetch("/api/sync", {
    method: "POST",
    headers: { ...authHeaders(), "Content-Type": "application/json" },
    body: "{}",
  });
  return res.json();
}

export async function emergencyStop() {
  const res = await fetch("/api/estop", {
    method: "POST",
    headers: { ...authHeaders(), "Content-Type": "application/json" },
    body: JSON.stringify({ confirm: "STOP" }),
  });
  return res.json();
}

const inr0 = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 });
const inr2 = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", minimumFractionDigits: 2, maximumFractionDigits: 2 });
const num = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 2 });

export const money = (v, exact = false) => (v === null || v === undefined ? "—" : (exact ? inr2 : inr0).format(v));
export const qty = (v) => (v === null || v === undefined ? "—" : num.format(v));
export const compact = (v) => {
  if (!v) return "₹0";
  if (Math.abs(v) >= 1e7) return `₹${num.format(v / 1e7)}Cr`;
  if (Math.abs(v) >= 1e5) return `₹${num.format(v / 1e5)}L`;
  if (Math.abs(v) >= 1e3) return `₹${num.format(v / 1e3)}k`;
  return `₹${num.format(v)}`;
};
export function fdate(iso) {
  if (!iso) return "—";
  const d = new Date(`${iso.slice(0, 10)}T00:00:00`);
  return d.toLocaleDateString("en-IN", { day: "2-digit", month: "short", year: "numeric" });
}
export function ago(iso) {
  if (!iso) return "never";
  const s = (Date.now() - new Date(iso).getTime()) / 1000;
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.round(s / 60)} min ago`;
  if (s < 86400) return `${Math.round(s / 3600)} h ago`;
  return `${Math.round(s / 86400)} d ago`;
}
