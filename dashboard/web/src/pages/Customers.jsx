import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { fdate, money, qty } from "../api.js";
import { useDash } from "../App.jsx";
import { Card, Due, ErrorBox, FirmTag, Icon, Kpi, Loading, PageHead, Table, useApi } from "../components/ui.jsx";
import { salesColumns } from "./Sales.jsx";

export default function Customers() {
  const { firm, firmName, version } = useDash();
  const [q, setQ] = useState("");
  const [onlyActive, setOnlyActive] = useState(false);
  const nav = useNavigate();
  const { data, loading, error } = useApi("/customers", { firm }, [version]);
  if (error) return <ErrorBox error={error} />;
  if (loading && !data) return <Loading />;
  const rows = data.customers.filter((c) => (!q || c.name.toLowerCase().includes(q.toLowerCase())) && (!onlyActive || c.invoices > 0));
  return (
    <>
      <PageHead title="Customers" sub={`${firmName} · ${data.customers.length} parties`} />
      <Card>
        <div className="filters">
          <label className="grow">Search<span className="search"><Icon name="search" /><input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Customer name" /></span></label>
          <label className="check"><input type="checkbox" checked={onlyActive} onChange={(e) => setOnlyActive(e.target.checked)} /> Only with sales</label>
        </div>
        <Table rows={rows.map((c) => ({ ...c, __key: c.customer_id }))} onRow={(r) => nav(`/customers/${r.customer_id}${firm === "all" ? "" : `?firm=${firm}`}`)}
          columns={[
            { key: "name", label: "Customer", render: (r) => <b>{r.name}</b> },
            { key: "total_sales", label: "Total sales", align: "right", render: (r) => money(r.total_sales, true) },
            { key: "invoices", label: "Invoices", align: "right" },
            { key: "received", label: "Received", align: "right", render: (r) => money(r.received, true) },
            { key: "outstanding", label: "Outstanding", align: "right", render: (r) => <Due amount={r.outstanding}>{money(r.outstanding, true)}</Due> },
            { key: "last_purchase", label: "Last purchase", render: (r) => fdate(r.last_purchase), sort: (r) => r.last_purchase || "" },
          ]} empty="No customers match" />
      </Card>
    </>
  );
}

export function CustomerDetail() {
  const { id } = useParams();
  const { firm, firmName, version } = useDash();
  const { data, loading, error } = useApi(`/customers/${id}`, { firm }, [version]);
  const qs = firm === "all" ? "" : `?firm=${firm}`;
  if (error) return <ErrorBox error={error} />;
  if (loading && !data) return <Loading />;
  const tot = data.sales.reduce((a, s) => ({ total: a.total + s.total, received: a.received + s.received, out: a.out + s.outstanding }), { total: 0, received: 0, out: 0 });
  return (
    <>
      <Link className="back" to={`/customers${qs}`}><Icon name="back" /> Customers</Link>
      <PageHead title={data.name} sub={`${firmName} · customer since ${fdate(data.created_at)}${data.has_gstin ? " · GST registered" : ""}`} />
      <div className="kpis">
        <Kpi label="Total sales" value={money(tot.total)} hint={`${data.sales.length} invoices`} />
        <Kpi label="Received" value={money(tot.received)} tone="good" />
        <Kpi label="Outstanding" value={money(tot.out)} tone={tot.out > 0 ? "due" : ""} />
        <Kpi label="Last purchase" value={data.sales[0] ? fdate(data.sales[0].invoice_date) : "—"} />
      </div>
      {data.by_firm.length > 1 && (
        <Card title="By firm"><div className="firm-split">{data.by_firm.map((f) => (
          <div className="firm-mini" key={f.firm_id}><div className="firm-mini-name">{f.name}</div><div className="num">{money(f.total_sales)}</div>
            <div className="muted small">{f.invoices} invoices · {money(f.outstanding)} due</div></div>))}</div></Card>
      )}
      <div className="grid-2">
        <Card title="Sales history" className="span-2">
          <Table rows={data.sales.map((s) => ({ ...s, __key: s.sale_id }))} columns={salesColumns({ showFirm: true, showCustomer: false })} empty="No invoices for this customer" />
        </Card>
        <Card title="Items bought" className="span-2">
          <Table rows={data.items.map((i) => ({ ...i, __key: i.item_id }))} columns={[
            { key: "name", label: "Item", render: (r) => <Link to={`/items/${r.item_id}${qs}`}>{r.name}</Link> },
            { key: "qty", label: "Quantity", align: "right", render: (r) => qty(r.qty) },
            { key: "value", label: "Value", align: "right", render: (r) => money(r.value, true) },
          ]} empty="No items yet" />
        </Card>
      </div>
      <p className="muted small">Vyapar's own party balance for {data.name}: {money(data.vyapar_party_balance, true)} (includes opening balance and payments recorded in Vyapar).</p>
    </>
  );
}

export { FirmTag };
