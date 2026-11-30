import { Link } from "react-router-dom";
import { fdate, money, qty } from "../api.js";
import { useDash } from "../App.jsx";
import { Card, Empty, ErrorBox, Loading, PageHead, useApi } from "../components/ui.jsx";

export default function Firms() {
  const { version, setFirm } = useDash();
  const { data, loading, error } = useApi("/firms", {}, [version]);
  if (error) return <ErrorBox error={error} />;
  if (loading && !data) return <Loading />;
  return (
    <>
      <PageHead title="Firms" sub="Each Vyapar firm on its own — never combined" />
      <div className="firm-cards">
        {data.firms.map((f) => (
          <Card key={f.firm_id} title={f.name} sub={`${f.state || "state not set"} · firm id ${f.firm_id}`}
            right={<button className="btn ghost" onClick={() => setFirm(String(f.firm_id))}>View this firm</button>}>
            {f.invoice_count === 0 ? <Empty title="No sales recorded for this firm" /> : (
              <>
                <div className="firm-stats">
                  <div><span>Sales</span><b>{money(f.total_sales)}</b></div>
                  <div><span>Invoices</span><b>{qty(f.invoice_count)}</b></div>
                  <div><span>Received</span><b className="good">{money(f.received)}</b></div>
                  <div><span>Outstanding</span><b className={f.outstanding > 0 ? "due" : ""}>{money(f.outstanding)}</b></div>
                  <div><span>Tax</span><b>{money(f.tax)}</b></div>
                  <div><span>Customers</span><b>{f.customers}</b></div>
                </div>
                <p className="muted small">Sales from {fdate(f.first_sale)} to {fdate(f.last_sale)}</p>
                <div className="firm-lists">
                  <div><h4>Top customers</h4><ol>{f.top_customers.map((c) => <li key={c.customer_id}><Link to={`/customers/${c.customer_id}?firm=${f.firm_id}`}>{c.name}</Link><span className="num">{money(c.total)}</span></li>)}</ol></div>
                  <div><h4>Top items</h4><ol>{f.top_items.map((i) => <li key={i.item_id}><Link to={`/items/${i.item_id}?firm=${f.firm_id}`}>{i.name}</Link><span className="num">{money(i.value)}</span></li>)}</ol></div>
                </div>
              </>
            )}
          </Card>
        ))}
      </div>
    </>
  );
}
