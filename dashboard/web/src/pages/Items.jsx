import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { fdate, money, qty } from "../api.js";
import { useDash } from "../App.jsx";
import { Card, ErrorBox, FirmTag, Icon, Kpi, Loading, PageHead, Table, useApi } from "../components/ui.jsx";

export default function Items() {
  const { firm, firmName, version } = useDash();
  const [q, setQ] = useState("");
  const nav = useNavigate();
  const { data, loading, error } = useApi("/items", { firm }, [version]);
  if (error) return <ErrorBox error={error} />;
  if (loading && !data) return <Loading />;
  const rows = data.items.filter((i) => !q || i.name.toLowerCase().includes(q.toLowerCase()));
  return (
    <>
      <PageHead title="Items" sub={`${firmName} · ${data.items.length} items`} />
      <Card>
        <div className="filters"><label className="grow">Search<span className="search"><Icon name="search" /><input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Item name" /></span></label></div>
        <Table rows={rows.map((i) => ({ ...i, __key: i.item_id }))} onRow={(r) => nav(`/items/${r.item_id}${firm === "all" ? "" : `?firm=${firm}`}`)}
          columns={[
            { key: "name", label: "Item", render: (r) => <b>{r.name}</b> },
            { key: "qty_sold", label: "Qty sold", align: "right", render: (r) => `${qty(r.qty_sold)}${r.unit ? ` ${r.unit}` : ""}` },
            { key: "sales_value", label: "Sales value", align: "right", render: (r) => money(r.sales_value, true) },
            { key: "avg_rate", label: "Avg rate", align: "right", render: (r) => (r.avg_rate ? money(r.avg_rate, true) : "—") },
            { key: "invoices", label: "Invoices", align: "right" },
            { key: "default_price", label: "List price", align: "right", render: (r) => money(r.default_price, true) },
          ]} empty="No items match" />
      </Card>
    </>
  );
}

export function ItemDetail() {
  const { id } = useParams();
  const { firm, firmName, version } = useDash();
  const { data, loading, error } = useApi(`/items/${id}`, { firm }, [version]);
  const qs = firm === "all" ? "" : `?firm=${firm}`;
  if (error) return <ErrorBox error={error} />;
  if (loading && !data) return <Loading />;
  const q = data.lines.reduce((a, l) => a + l.qty, 0);
  const v = data.lines.reduce((a, l) => a + l.amount, 0);
  const wr = data.lines.reduce((a, l) => a + l.qty * l.rate, 0);
  return (
    <>
      <Link className="back" to={`/items${qs}`}><Icon name="back" /> Items</Link>
      <PageHead title={data.name} sub={`${firmName}${data.hsn ? ` · HSN ${data.hsn}` : ""}${data.tax_rate !== null ? ` · item GST ${data.tax_rate}%` : ""}`} />
      <div className="kpis">
        <Kpi label="Quantity sold" value={`${qty(q)}${data.unit ? ` ${data.unit}` : ""}`} />
        <Kpi label="Sales value" value={money(v)} />
        <Kpi label="Average rate" value={q ? money(wr / q, true) : "—"} hint={`list price ${money(data.default_price, true)}`} />
        <Kpi label="Invoices" value={new Set(data.lines.map((l) => l.sale_id)).size} />
      </div>
      <Card title="Sales history">
        <Table rows={data.lines.map((l) => ({ ...l, __key: l.line_id }))} columns={[
          { key: "invoice_date", label: "Date", render: (r) => fdate(r.invoice_date) },
          { key: "firm_name", label: "Firm", render: (r) => <FirmTag name={r.firm_name} /> },
          { key: "invoice_no", label: "Invoice", render: (r) => <span className="mono">{r.invoice_no}</span> },
          { key: "customer_name", label: "Customer", render: (r) => <Link to={`/customers/${r.customer_id}${qs}`}>{r.customer_name}</Link> },
          { key: "qty", label: "Qty", align: "right", render: (r) => qty(r.qty) },
          { key: "rate", label: "Rate", align: "right", render: (r) => money(r.rate, true) },
          { key: "amount", label: "Amount", align: "right", render: (r) => money(r.amount, true) },
        ]} empty="This item has not been sold yet" />
      </Card>
    </>
  );
}
