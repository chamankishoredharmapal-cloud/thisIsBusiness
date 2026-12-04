import { useEffect, useMemo, useState } from "react";
import { get } from "../api.js";

const PATHS = {
  grid: "M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4zM13 13h7v7h-7z",
  receipt: "M6 3h12v18l-3-2-3 2-3-2-3 2zM9 8h6M9 12h6M9 16h4",
  users: "M16 19v-1a4 4 0 0 0-4-4H7a4 4 0 0 0-4 4v1M9.5 10a3 3 0 1 0 0-6 3 3 0 0 0 0 6M21 19v-1a4 4 0 0 0-3-3.9M16 4.1a3 3 0 0 1 0 5.8",
  box: "M21 8l-9-5-9 5 9 5zM3 8v8l9 5 9-5V8M12 13v8",
  clock: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18M12 7v5l3 2",
  building: "M4 21V5l8-2v18M12 7h8v14M7 9h2M7 13h2M7 17h2M15 11h2M15 15h2M2 21h20",
  lock: "M6 11h12v10H6zM8 11V8a4 4 0 0 1 8 0v3",
  refresh: "M20 12a8 8 0 1 1-2.3-5.7M20 4v5h-5",
  menu: "M4 6h16M4 12h16M4 18h16",
  bars: "M6 20V12M12 20V5M18 20v-6",
  search: "M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14M20 20l-4-4",
  back: "M15 18l-6-6 6-6",
  up: "M7 14l5-5 5 5",
  down: "M7 10l5 5 5-5",
  mic: "M12 3a3 3 0 0 0-3 3v6a3 3 0 0 0 6 0V6a3 3 0 0 0-3-3M5 11a7 7 0 0 0 14 0M12 18v3",
};

export function Icon({ name, className = "" }) {
  return (
    <svg className={`icon ${className}`} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8"
      strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={PATHS[name] || ""} /></svg>
  );
}

export function useApi(path, params, deps = []) {
  const [state, setState] = useState({ loading: true, data: null, error: null });
  const key = JSON.stringify([path, params]);
  useEffect(() => {
    let live = true;
    setState((s) => ({ ...s, loading: true, error: null }));
    get(path, params).then((data) => live && setState({ loading: false, data, error: null }))
      .catch((error) => live && setState({ loading: false, data: null, error }));
    return () => { live = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, ...deps]);
  return state;
}

export function Card({ title, sub, right, children, className = "" }) {
  return (
    <section className={`card ${className}`}>
      {(title || right) && (
        <div className="card-head">
          <div><h3>{title}</h3>{sub && <p className="sub">{sub}</p>}</div>
          {right}
        </div>
      )}
      {children}
    </section>
  );
}

export function Kpi({ label, value, hint, tone }) {
  return (
    <div className={`kpi ${tone || ""}`}>
      <div className="kpi-label">{label}</div>
      <div className="kpi-value">{value}</div>
      {hint && <div className="kpi-hint">{hint}</div>}
    </div>
  );
}

export function Empty({ title = "Nothing here yet", children }) {
  return <div className="empty"><h4>{title}</h4>{children && <p>{children}</p>}</div>;
}

export function Loading() {
  return <div className="loading"><span /><span /><span /></div>;
}

export function ErrorBox({ error }) {
  return <div className="empty err"><h4>Could not load</h4><p>{error.code ? `${error.code}: ` : ""}{error.message}</p></div>;
}

export function PageHead({ title, sub, children }) {
  return (
    <div className="page-head">
      <div><h1>{title}</h1>{sub && <p>{sub}</p>}</div>
      {children && <div className="page-tools">{children}</div>}
    </div>
  );
}

/** Sortable table. columns: [{key, label, render?, align?, sort? (value fn)}] */
export function Table({ columns, rows, onRow, initialSort, empty = "No records", footer }) {
  const [sort, setSort] = useState(initialSort || null);
  const sorted = useMemo(() => {
    if (!sort) return rows;
    const col = columns.find((c) => c.key === sort.key);
    const val = col?.sort || ((r) => r[sort.key]);
    return [...rows].sort((a, b) => {
      const x = val(a), y = val(b);
      if (x === y) return 0;
      if (x === null || x === undefined) return 1;
      if (y === null || y === undefined) return -1;
      return (x > y ? 1 : -1) * (sort.dir === "asc" ? 1 : -1);
    });
  }, [rows, sort, columns]);
  if (!rows.length) return <Empty title={empty} />;
  return (
    <div className="table-wrap">
      <table className="tbl">
        <thead>
          <tr>
            {columns.map((c) => (
              <th key={c.key} className={c.align === "right" ? "r" : ""}
                onClick={() => setSort((s) => ({ key: c.key, dir: s?.key === c.key && s.dir === "desc" ? "asc" : "desc" }))}>
                {c.label}
                {sort?.key === c.key && <Icon name={sort.dir === "asc" ? "up" : "down"} className="sort" />}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {sorted.map((r, i) => (
            <tr key={r.__key ?? i} onClick={onRow ? () => onRow(r) : undefined} className={onRow ? "click" : ""}>
              {columns.map((c) => (
                <td key={c.key} className={c.align === "right" ? "r num" : ""} data-label={c.label}>
                  {c.render ? c.render(r) : r[c.key] ?? "—"}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
        {footer && <tfoot><tr>{columns.map((c) => <td key={c.key} className={c.align === "right" ? "r num" : ""}>{footer[c.key] ?? ""}</td>)}</tr></tfoot>}
      </table>
    </div>
  );
}

export function FirmTag({ name }) {
  return <span className="firm-tag">{name}</span>;
}

export function Due({ amount, children }) {
  return <span className={amount > 0.005 ? "due" : "paid"}>{children}</span>;
}
