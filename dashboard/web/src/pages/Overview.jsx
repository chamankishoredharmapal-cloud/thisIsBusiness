import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { compact, fdate, money, qty } from "../api.js";
import { useDash } from "../App.jsx";
import { Card, Empty, ErrorBox, Kpi, Loading, PageHead, useApi } from "../components/ui.jsx";

function TrendTip({ active, payload }) {
  if (!active || !payload?.length) return null;
  const p = payload[0].payload;
  return <div className="tip"><b>{fdate(p.date)}</b><div>{money(p.total)} · {p.invoices} invoice{p.invoices === 1 ? "" : "s"}</div></div>;
}

function RankList({ rows, valueKey, label, onClick, sub }) {
  const max = Math.max(...rows.map((r) => r[valueKey] || 0), 1);
  if (!rows.length) return <Empty title="No sales yet" />;
  return (
    <ol className="rank">
      {rows.map((r) => (
        <li key={r[label.id]} onClick={() => onClick(r)}>
          <div className="rank-row"><span className="rank-name">{r[label.name] || "—"}</span><span className="num">{money(r[valueKey])}</span></div>
          <div className="bar"><span style={{ width: `${(100 * (r[valueKey] || 0)) / max}%` }} /></div>
          {sub && <div className="rank-sub">{sub(r)}</div>}
        </li>
      ))}
    </ol>
  );
}

export default function Overview() {
  const { firm, firmName, version } = useDash();
  const [days, setDays] = useState(30);
  const nav = useNavigate();
  const { data, loading, error } = useApi("/overview", { firm, days }, [version]);
  const qs = firm === "all" ? "" : `?firm=${firm}`;
  if (error) return <ErrorBox error={error} />;
  if (loading && !data) return <Loading />;
  const k = data.kpis;
  const collected = k.total_sales ? Math.round((100 * k.received) / k.total_sales) : 0;
  const hasTrend = data.trend.some((d) => d.total > 0);
  return (
    <>
      <PageHead title="Overview" sub={`${firmName} · as of ${fdate(data.today)}`} />
      <div className="kpis">
        <Kpi label="Today's sales" value={money(k.today_sales)} hint={`${k.today_invoices} invoice${k.today_invoices === 1 ? "" : "s"} today`} />
        <Kpi label="This month" value={money(k.month_sales)} hint={`${k.month_invoices} invoices since ${fdate(data.month_start)}`} />
        <Kpi label="Invoices" value={qty(k.invoice_count)} hint={`${money(k.total_sales)} billed in total`} />
        <Kpi label="Received" value={money(k.received)} hint={`${collected}% of billed`} tone="good" />
        <Kpi label="Outstanding" value={money(k.outstanding)} hint={k.outstanding > 0 ? "to collect" : "nothing due"} tone={k.outstanding > 0 ? "due" : ""} />
        <Kpi label="Customers" value={qty(k.customer_count)} hint={`${k.active_customers} with sales`} />
        <Kpi label="Items" value={qty(k.item_count)} hint="in the item list" />
      </div>

      <div className="grid-2">
        <Card title="Sales trend" sub={`Daily invoice value, last ${days} days`} className="span-2"
          right={<div className="seg">{[7, 30, 90].map((d) => <button key={d} className={d === days ? "on" : ""} onClick={() => setDays(d)}>{d}d</button>)}</div>}>
          {hasTrend ? (
            <div className="chart">
              <ResponsiveContainer width="100%" height={240}>
                <BarChart data={data.trend} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
                  <CartesianGrid stroke="var(--grid)" vertical={false} />
                  <XAxis dataKey="date" tickFormatter={(d) => fdate(d).slice(0, 6)} tick={{ fill: "var(--muted)", fontSize: 12 }}
                    axisLine={false} tickLine={false} minTickGap={24} />
                  <YAxis tickFormatter={compact} tick={{ fill: "var(--muted)", fontSize: 12 }} axisLine={false} tickLine={false} width={56} />
                  <Tooltip content={<TrendTip />} cursor={{ fill: "var(--hover)" }} />
                  <Bar dataKey="total" fill="var(--accent)" radius={[4, 4, 0, 0]} maxBarSize={28} isAnimationActive={false} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          ) : <Empty title={`No sales in the last ${days} days`} />}
        </Card>

        <Card title="Top customers" sub="By invoice value">
          <RankList rows={data.top_customers} valueKey="total" label={{ id: "customer_id", name: "name" }}
            onClick={(r) => nav(`/customers/${r.customer_id}${qs}`)}
            sub={(r) => `${r.invoices} invoice${r.invoices === 1 ? "" : "s"}${r.outstanding > 0 ? ` · ${money(r.outstanding)} due` : ""}`} />
        </Card>
        <Card title="Top items" sub="By sales value">
          <RankList rows={data.top_items} valueKey="value" label={{ id: "item_id", name: "name" }}
            onClick={(r) => nav(`/items/${r.item_id}${qs}`)} sub={(r) => `${qty(r.qty)} sold`} />
        </Card>
      </div>

      {firm === "all" && data.by_firm.length > 1 && (
        <Card title="By firm" sub="Each firm separately">
          <div className="firm-split">
            {data.by_firm.map((f) => (
              <div key={f.firm_id} className="firm-mini">
                <div className="firm-mini-name">{f.name}</div>
                <div className="num">{money(f.total_sales)}</div>
                <div className="muted small">{f.invoices} invoices · <span className={f.outstanding > 0 ? "due" : ""}>{money(f.outstanding)} due</span></div>
              </div>
            ))}
          </div>
        </Card>
      )}
    </>
  );
}
