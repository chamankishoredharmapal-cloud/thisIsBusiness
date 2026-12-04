import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { fdate, money, qty } from "../api.js";
import { useDash } from "../App.jsx";
import { Card, Due, ErrorBox, FirmTag, Icon, Loading, PageHead, Table, useApi } from "../components/ui.jsx";

export function SaleLines({ sale }) {
  return (
    <div className="lines">
      <div className="lines-head">
        <b>Invoice {sale.invoice_no}</b> · {fdate(sale.invoice_date)} · <FirmTag name={sale.firm_name} />
        {sale.due_date && <span className="muted"> · due {fdate(sale.due_date)}</span>}
      </div>
      <Table rows={sale.lines.map((l) => ({ ...l, __key: l.line_id }))} columns={[
        { key: "item_name", label: "Item" },
        { key: "qty", label: "Qty", align: "right", render: (r) => qty(r.qty) },
        { key: "rate", label: "Rate", align: "right", render: (r) => money(r.rate, true) },
        { key: "tax_amount", label: "Tax", align: "right", render: (r) => `${money(r.tax_amount, true)}${r.tax_rate ? ` (${r.tax_rate}%)` : ""}` },
        { key: "amount", label: "Amount", align: "right", render: (r) => money(r.amount, true) },
      ]} />
      <div className="lines-sum">
        <span>Subtotal {money(sale.subtotal, true)}</span>
        {sale.discount > 0 && <span>Discount −{money(sale.discount, true)}</span>}
        <span>Tax {money(sale.tax, true)}</span>
        {sale.round_off !== 0 && <span>Round off {money(sale.round_off, true)}</span>}
        <b>Total {money(sale.total, true)}</b>
      </div>
    </div>
  );
}

function SaleDetail({ id }) {
  const { data, error } = useApi(`/sales/${id}`, {});
  if (error) return <ErrorBox error={error} />;
  if (!data) return <Loading />;
  return <SaleLines sale={data} />;
}

export function salesColumns({ showFirm = true, showCustomer = true } = {}) {
  return [
    { key: "invoice_date", label: "Date", render: (r) => fdate(r.invoice_date) },
    ...(showFirm ? [{ key: "firm_name", label: "Firm", render: (r) => <FirmTag name={r.firm_name} /> }] : []),
    { key: "invoice_no", label: "Invoice", render: (r) => <span className="mono">{r.invoice_no}</span> },
    ...(showCustomer ? [{ key: "customer_name", label: "Customer" }] : []),
    { key: "total", label: "Total", align: "right", render: (r) => money(r.total, true) },
    { key: "received", label: "Received", align: "right", render: (r) => money(r.received, true) },
    { key: "outstanding", label: "Outstanding", align: "right", render: (r) => <Due amount={r.outstanding}>{money(r.outstanding, true)}</Due> },
    { key: "tax", label: "Tax", align: "right", render: (r) => money(r.tax, true) },
  ];
}

export default function Sales() {
  const { firm, firmName, version } = useDash();
  const [f, setF] = useState({ from: "", to: "", customer: "", q: "" });
  const [open, setOpen] = useState(null);
  const custs = useApi("/customers", { firm }, [version]);
  const { data, loading, error } = useApi("/sales", { firm, ...f }, [version]);
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  const nav = useNavigate();
  return (
    <>
      <PageHead title="Sales" sub={`${firmName} · every saved sale invoice`} />
      <Card>
        <div className="filters">
          <label>From<input type="date" value={f.from} onChange={set("from")} /></label>
          <label>To<input type="date" value={f.to} onChange={set("to")} /></label>
          <label>Customer
            <select value={f.customer} onChange={set("customer")}>
              <option value="">All customers</option>
              {(custs.data?.customers || []).map((c) => <option key={c.customer_id} value={c.customer_id}>{c.name}</option>)}
            </select>
          </label>
          <label className="grow">Search
            <span className="search"><Icon name="search" /><input placeholder="Invoice, customer or item" value={f.q} onChange={set("q")} /></span>
          </label>
          {(f.from || f.to || f.customer || f.q) && <button className="btn ghost" onClick={() => setF({ from: "", to: "", customer: "", q: "" })}>Clear</button>}
        </div>
        {error ? <ErrorBox error={error} /> : loading && !data ? <Loading /> : (
          <>
            <div className="summary-line">
              <span>{data.count} invoice{data.count === 1 ? "" : "s"}</span>
              <span>Total <b>{money(data.totals.total, true)}</b></span>
              <span>Received <b>{money(data.totals.received, true)}</b></span>
              <span>Outstanding <b className={data.totals.outstanding > 0 ? "due" : ""}>{money(data.totals.outstanding, true)}</b></span>
            </div>
            <Table rows={data.sales.map((s) => ({ ...s, __key: s.sale_id }))} columns={salesColumns({ showFirm: firm === "all" })}
              onRow={(r) => setOpen(open === r.sale_id ? null : r.sale_id)} empty="No invoices match these filters" />
            {open && <div className="drawer"><SaleDetail id={open} />
              <button className="btn ghost" onClick={() => { const s = data.sales.find((x) => x.sale_id === open); nav(`/customers/${s.customer_id}${firm === "all" ? "" : `?firm=${firm}`}`); }}>Customer history</button></div>}
          </>
        )}
      </Card>
    </>
  );
}
