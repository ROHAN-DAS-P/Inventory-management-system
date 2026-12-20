"use client";

// /reports - Manager+ only. Four tabs, each its own component and API call:
// Low stock, Valuation, Stock summary (per warehouse) and Movement history.

import { useState } from "react";
import { MovementTable } from "@/components/MovementTable";
import { Badge, DataState, PageHeader, Pagination, StatCard } from "@/components/ui";
import { fmtMoney, fmtQty, MOVEMENT_LABELS } from "@/lib/format";
import { useFetch } from "@/lib/hooks";
import type { Movement, MovementType, Paginated, Warehouse } from "@/lib/types";

type Tab = "low" | "valuation" | "summary" | "history";

const TABS: { id: Tab; label: string }[] = [
  { id: "low", label: "Low stock" },
  { id: "valuation", label: "Valuation" },
  { id: "summary", label: "Stock by warehouse" },
  { id: "history", label: "Movement history" },
];

export default function ReportsPage() {
  const [tab, setTab] = useState<Tab>("low");
  return (
    <>
      <PageHeader title="Reports" subtitle="Weighted-average-cost valuation and stock health." />
      <div className="mb-4 flex flex-wrap gap-1 border-b border-gray-200">
        {TABS.map((t) => (
          <button
            key={t.id}
            onClick={() => setTab(t.id)}
            className={`-mb-px border-b-2 px-4 py-2 text-sm font-medium ${
              tab === t.id ? "border-indigo-600 text-indigo-700" : "border-transparent text-gray-500 hover:text-gray-800"
            }`}
          >
            {t.label}
          </button>
        ))}
      </div>
      {tab === "low" && <LowStock />}
      {tab === "valuation" && <Valuation />}
      {tab === "summary" && <StockSummary />}
      {tab === "history" && <History />}
    </>
  );
}

interface LowRow {
  id: number;
  sku: string;
  name: string;
  category: string | null;
  unit: string;
  total_quantity: string;
  reorder_level: string;
  shortfall: string;
}

// GET /reports/low-stock/: products at or below their reorder level.
function LowStock() {
  const { data, error, loading, reload } = useFetch<{ count: number; results: LowRow[] }>("/reports/low-stock/");
  return (
    <div className="card">
      <DataState
        data={data}
        error={error}
        loading={loading}
        onRetry={reload}
        isEmpty={(d) => d.count === 0}
        emptyTitle="All stocked up"
        emptyHint="No active product is at or below its reorder level."
      >
        {(d) => (
          <div className="overflow-x-auto">
            <table className="table">
              <thead>
                <tr>
                  <th>SKU</th>
                  <th>Product</th>
                  <th>Category</th>
                  <th className="text-right">On hand (all warehouses)</th>
                  <th className="text-right">Reorder level</th>
                  <th className="text-right">Shortfall</th>
                </tr>
              </thead>
              <tbody>
                {d.results.map((r) => (
                  <tr key={r.id}>
                    <td className="font-mono text-xs">{r.sku}</td>
                    <td>{r.name}</td>
                    <td className="text-gray-600">{r.category ?? "—"}</td>
                    <td className="text-right tabular-nums">
                      {fmtQty(r.total_quantity)} <span className="text-xs text-gray-400">{r.unit}</span>
                    </td>
                    <td className="text-right tabular-nums">{fmtQty(r.reorder_level)}</td>
                    <td className="text-right">
                      <Badge className="bg-amber-100 text-amber-800">{fmtQty(r.shortfall)}</Badge>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </DataState>
    </div>
  );
}

interface ValuationRow {
  product: number;
  sku: string;
  name: string;
  unit: string;
  quantity: string;
  avg_cost: string;
  value: string;
}

// GET /reports/valuation/: stock value at weighted average cost, optionally for
// one warehouse.
function Valuation() {
  const [warehouse, setWarehouse] = useState("");
  const warehouses = useFetch<Paginated<Warehouse>>("/warehouses/", { page_size: 200 });
  const { data, error, loading, reload } = useFetch<{ results: ValuationRow[]; total_value: string }>(
    "/reports/valuation/",
    { warehouse },
  );
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end gap-4">
        <div className="w-64">
          <select className="input" value={warehouse} onChange={(e) => setWarehouse(e.target.value)}>
            <option value="">All warehouses</option>
            {warehouses.data?.results.map((w) => (
              <option key={w.id} value={w.id}>
                {w.code} — {w.name}
              </option>
            ))}
          </select>
        </div>
        {data && <StatCard label="Total inventory value" value={fmtMoney(data.total_value)} />}
      </div>
      <div className="card">
        <DataState
          data={data}
          error={error}
          loading={loading}
          onRetry={reload}
          isEmpty={(d) => d.results.length === 0}
          emptyTitle="No stock to value"
        >
          {(d) => (
            <div className="overflow-x-auto">
              <table className="table">
                <thead>
                  <tr>
                    <th>SKU</th>
                    <th>Product</th>
                    <th className="text-right">Quantity</th>
                    <th className="text-right">Weighted avg cost</th>
                    <th className="text-right">Value</th>
                  </tr>
                </thead>
                <tbody>
                  {d.results.map((r) => (
                    <tr key={r.product}>
                      <td className="font-mono text-xs">{r.sku}</td>
                      <td>{r.name}</td>
                      <td className="text-right tabular-nums">
                        {fmtQty(r.quantity)} <span className="text-xs text-gray-400">{r.unit}</span>
                      </td>
                      <td className="text-right tabular-nums">{fmtMoney(r.avg_cost)}</td>
                      <td className="text-right font-medium tabular-nums">{fmtMoney(r.value)}</td>
                    </tr>
                  ))}
                </tbody>
                <tfoot>
                  <tr>
                    <td colSpan={4} className="text-right font-semibold">
                      Total
                    </td>
                    <td className="text-right font-semibold tabular-nums">{fmtMoney(d.total_value)}</td>
                  </tr>
                </tfoot>
              </table>
            </div>
          )}
        </DataState>
      </div>
    </div>
  );
}

interface SummaryRow {
  warehouse: number;
  code: string;
  name: string;
  is_active: boolean;
  product_count: number;
  total_quantity: string;
  total_value: string;
}

// GET /reports/stock-summary/: products, units and value per warehouse.
function StockSummary() {
  const { data, error, loading, reload } = useFetch<{ results: SummaryRow[]; grand_total_value: string }>(
    "/reports/stock-summary/",
  );
  return (
    <div className="card">
      <DataState
        data={data}
        error={error}
        loading={loading}
        onRetry={reload}
        isEmpty={(d) => d.results.length === 0}
        emptyTitle="No warehouses"
      >
        {(d) => (
          <div className="overflow-x-auto">
            <table className="table">
              <thead>
                <tr>
                  <th>Warehouse</th>
                  <th className="text-right">Products in stock</th>
                  <th className="text-right">Total units</th>
                  <th className="text-right">Value</th>
                </tr>
              </thead>
              <tbody>
                {d.results.map((r) => (
                  <tr key={r.warehouse}>
                    <td>
                      <span className="font-mono text-xs text-gray-500">{r.code}</span> {r.name}
                      {!r.is_active && <span className="ml-2 text-xs text-gray-400">(inactive)</span>}
                    </td>
                    <td className="text-right tabular-nums">{r.product_count}</td>
                    <td className="text-right tabular-nums">{fmtQty(r.total_quantity)}</td>
                    <td className="text-right tabular-nums">{fmtMoney(r.total_value)}</td>
                  </tr>
                ))}
              </tbody>
              <tfoot>
                <tr>
                  <td colSpan={3} className="text-right font-semibold">
                    Total
                  </td>
                  <td className="text-right font-semibold tabular-nums">{fmtMoney(d.grand_total_value)}</td>
                </tr>
              </tfoot>
            </table>
          </div>
        )}
      </DataState>
    </div>
  );
}

const TYPES: MovementType[] = ["PURCHASE_IN", "SALE_OUT", "TRANSFER", "ADJUSTMENT", "RETURN"];

// GET /reports/movements/: date range + type filters, with totals per type for the
// whole range (not just the visible page). Defaults to the last 30 days.
function History() {
  const today = new Date().toISOString().slice(0, 10);
  const monthAgo = new Date(Date.now() - 30 * 864e5).toISOString().slice(0, 10);
  const [start, setStart] = useState(monthAgo);
  const [end, setEnd] = useState(today);
  const [types, setTypes] = useState<MovementType[]>([]);
  const [page, setPage] = useState(1);
  const { data, error, loading, reload } = useFetch<
    Paginated<Movement> & { totals_by_type: Record<string, { count: number; quantity: string; value: string }> }
  >("/reports/movements/", { start_date: start, end_date: end, movement_type: types, page, page_size: 25 });

  // Type filter chips: click to add or remove a type (none selected = all types).
  const toggle = (t: MovementType) => {
    setTypes((cur) => (cur.includes(t) ? cur.filter((x) => x !== t) : [...cur, t]));
    setPage(1);
  };

  return (
    <div className="space-y-4">
      <div className="card flex flex-wrap items-end gap-3 p-3">
        <label>
          <span className="label">From</span>
          <input className="input" type="date" value={start} onChange={(e) => { setStart(e.target.value); setPage(1); }} />
        </label>
        <label>
          <span className="label">To</span>
          <input className="input" type="date" value={end} onChange={(e) => { setEnd(e.target.value); setPage(1); }} />
        </label>
        <div className="flex flex-wrap gap-3">
          {TYPES.map((t) => (
            <label key={t} className="flex items-center gap-1 text-sm">
              <input type="checkbox" checked={types.includes(t)} onChange={() => toggle(t)} />
              {MOVEMENT_LABELS[t]}
            </label>
          ))}
        </div>
      </div>
      {data && Object.keys(data.totals_by_type).length > 0 && (
        <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
          {Object.entries(data.totals_by_type).map(([t, v]) => (
            <div key={t} className="card p-3 text-sm">
              <p className="text-xs font-medium uppercase text-gray-500">{MOVEMENT_LABELS[t]}</p>
              <p className="mt-1 font-semibold">{v.count} movements</p>
              <p className="text-gray-600">
                {fmtQty(v.quantity)} units · {fmtMoney(v.value)}
              </p>
            </div>
          ))}
        </div>
      )}
      <div className="card">
        <DataState
          data={data}
          error={error}
          loading={loading}
          onRetry={reload}
          isEmpty={(d) => d.results.length === 0}
          emptyTitle="No movements in this range"
        >
          {(d) => (
            <>
              <MovementTable rows={d.results} />
              <Pagination page={page} count={d.count} pageSize={25} onPage={setPage} />
            </>
          )}
        </DataState>
      </div>
    </div>
  );
}
