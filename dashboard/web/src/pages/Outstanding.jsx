import { Link } from "react-router-dom";
import { Bar, BarChart, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { compact, fdate, money } from "../api.js";
import { useDash } from "../App.jsx";
import { Card, Empty, ErrorBox, FirmTag, Kpi, Loading, PageHead, Table, useApi } from "../components/ui.jsx";

const TONE = { "0-30": "var(--age-1)", "31-60": "var(--age-2)", "61-90": "var(--age-3)", "90+": "var(--age-4)" };

export default function Outstanding() {
  const { firm, firmName, version } = useDash();
  const { data, loading, error } = useApi("/outstanding", { firm }, [version]);
  const qs = firm === "all" ? "" : `?firm=${firm}`;
  if (error) return <ErrorBox error={error} />;
  if (loading && !data) return <Loading />;
  const overdue = data.invoices.filter((r) => r.overdue_days > 0);
  const oldest = data.invoices.reduce((m, r) => Math.max(m, r.age_days), 0);
  const customers = new Set(data.invoices.map((r) => r.customer_id)).size;
  return (
    <>
      <PageHead title="Outstanding" sub={`${firmName} · unpaid balances as of ${fdate(data.today)}`} />
      <div className="kpis">
        <Kpi label="Total outstanding" value={money(data.total)} tone={data.total > 0 ? "due" : ""} hint={`${data.invoices.length} invoices · ${customers} customers`} />
        <Kpi label="Past due date" value={money(overdue.reduce((a, r) => a + r.outstanding, 0))} hint={`${overdue.length} invoices`} tone={overdue.length ? "due" : ""} />
        <Kpi label="Oldest unpaid" value={data.invoices.length ? `${oldest} days` : "—"} />
      </div>
      {data.invoices.length === 0 ? <Card><Empty title="Nothing outstanding">Every saved invoice is fully received.</Empty></Card> : (
        <div className="grid-2">
          <Card title="Ageing" sub="Outstanding by invoice age">
            <div className="chart">
              <ResponsiveContainer width="100%" height={200}>
                <BarChart data={data.buckets} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
                  <XAxis dataKey="bucket" tick={{ fill: "var(--muted)", fontSize: 12 }} axisLine={false} tickLine={false} tickFormatter={(b) => `${b} d`} />
                  <YAxis tickFormatter={compact} tick={{ fill: "var(--muted)", fontSize: 12 }} axisLine={false} tickLine={false} width={56} />
                  <Tooltip formatter={(v) => money(v, true)} cursor={{ fill: "var(--hover)" }} contentStyle={{ background: "var(--card)", border: "1px solid var(--line)", borderRadius: 8 }} />
                  <Bar dataKey="amount" radius={[6, 6, 0, 0]} isAnimationActive={false}>{data.buckets.map((b) => <Cell key={b.bucket} fill={TONE[b.bucket]} />)}</Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>
          </Card>
          <Card title="By customer" sub="Who owes the most">
            <ol className="rank">
              {Object.values(data.invoices.reduce((m, r) => {
                const k = r.customer_id;
                m[k] = m[k] || { id: k, name: r.customer_name, amount: 0, n: 0, oldest: 0 };
                m[k].amount += r.outstanding; m[k].n += 1; m[k].oldest = Math.max(m[k].oldest, r.age_days);
                return m;
              }, {})).sort((a, b) => b.amount - a.amount).map((c, _, arr) => (
                <li key={c.id}>
                  <div className="rank-row"><Link to={`/customers/${c.id}${qs}`} className="rank-name">{c.name}</Link><span className="num due">{money(c.amount)}</span></div>
                  <div className="bar due"><span style={{ width: `${(100 * c.amount) / arr[0].amount}%` }} /></div>
                  <div className="rank-sub">{c.n} invoice{c.n === 1 ? "" : "s"} · oldest {c.oldest} days</div>
                </li>
              ))}
            </ol>
          </Card>
          <Card title="Unpaid invoices" className="span-2">
            <Table rows={data.invoices.map((r) => ({ ...r, __key: r.sale_id }))} initialSort={{ key: "age_days", dir: "desc" }} columns={[
              { key: "customer_name", label: "Customer", render: (r) => <Link to={`/customers/${r.customer_id}${qs}`}>{r.customer_name}</Link> },
              ...(firm === "all" ? [{ key: "firm_name", label: "Firm", render: (r) => <FirmTag name={r.firm_name} /> }] : []),
              { key: "invoice_no", label: "Invoice", render: (r) => <span className="mono">{r.invoice_no}</span> },
              { key: "invoice_date", label: "Invoice date", render: (r) => fdate(r.invoice_date) },
              { key: "total", label: "Total", align: "right", render: (r) => money(r.total, true) },
              { key: "received", label: "Received", align: "right", render: (r) => money(r.received, true) },
              { key: "outstanding", label: "Outstanding", align: "right", render: (r) => <b className="due">{money(r.outstanding, true)}</b> },
              { key: "age_days", label: "Age", align: "right", render: (r) => (
                <span className="age" style={{ "--tone": TONE[r.bucket] }}>{r.age_days} d{r.overdue_days > 0 ? <em> · {r.overdue_days} d past due</em> : ""}</span>) },
            ]} />
          </Card>
        </div>
      )}
    </>
  );
}
