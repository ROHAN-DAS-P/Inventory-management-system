"use client";

// /movements - the stock ledger: filterable history plus the "Record movement" form.
//
// Movements are the only way stock changes. They cannot be edited or deleted; a
// mistake is corrected with a new movement (e.g. an adjustment).

import { useState } from "react";
import { MovementTable } from "@/components/MovementTable";
import { Alert, Button, DataState, Field, Modal, PageHeader, Pagination } from "@/components/ui";
import { api, ApiError, errorMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { fmtMoney, fmtQty, MOVEMENT_LABELS } from "@/lib/format";
import { useDebounced, useFetch } from "@/lib/hooks";
import type { Movement, MovementType, Paginated, Product, StockLevel, Supplier, Warehouse } from "@/lib/types";

const PAGE_SIZE = 20;
const ALL_TYPES: MovementType[] = ["PURCHASE_IN", "SALE_OUT", "TRANSFER", "ADJUSTMENT", "RETURN"];
// Types Staff may not record (mirrors MANAGER_ONLY_TYPES in the backend).
const MANAGER_TYPES: MovementType[] = ["TRANSFER", "ADJUSTMENT"];

export default function MovementsPage() {
  const [type, setType] = useState("");
  const [warehouse, setWarehouse] = useState("");
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const [recording, setRecording] = useState(false);
  const [flash, setFlash] = useState<string | null>(null);
  const q = useDebounced(search);

  // Warehouses for the filter dropdown (page_size 200 = all of them for an MVP).
  const warehouses = useFetch<Paginated<Warehouse>>("/warehouses/", { page_size: 200 });
  const { data, error, loading, reload } = useFetch<Paginated<Movement>>("/movements/", {
    movement_type: type,
    warehouse,
    start_date: startDate,
    end_date: endDate,
    search: q,
    page,
    page_size: PAGE_SIZE,
  });
  // Wrap a filter setter so changing a filter resets to page 1.
  const filter = <T,>(fn: (v: T) => void) => (v: T) => {
    fn(v);
    setPage(1);
  };

  return (
    <>
      <PageHeader
        title="Stock movements"
        subtitle="Immutable ledger — every stock change is recorded here and never edited."
        actions={<Button onClick={() => setRecording(true)}>Record movement</Button>}
      />
      {flash && (
        <div className="mb-4">
          <Alert kind="success">{flash}</Alert>
        </div>
      )}
      <div className="card mb-4 grid gap-3 p-3 sm:grid-cols-2 lg:grid-cols-5">
        <input className="input" placeholder="Search ref, note, SKU…" value={search} onChange={(e) => filter(setSearch)(e.target.value)} />
        <select className="input" value={type} onChange={(e) => filter(setType)(e.target.value)}>
          <option value="">All types</option>
          {ALL_TYPES.map((t) => (
            <option key={t} value={t}>
              {MOVEMENT_LABELS[t]}
            </option>
          ))}
        </select>
        <select className="input" value={warehouse} onChange={(e) => filter(setWarehouse)(e.target.value)}>
          <option value="">All warehouses</option>
          {warehouses.data?.results.map((w) => (
            <option key={w.id} value={w.id}>
              {w.code} — {w.name}
            </option>
          ))}
        </select>
        <input className="input" type="date" aria-label="From date" value={startDate} onChange={(e) => filter(setStartDate)(e.target.value)} />
        <input className="input" type="date" aria-label="To date" value={endDate} onChange={(e) => filter(setEndDate)(e.target.value)} />
      </div>
      <div className="card">
        <DataState
          data={data}
          error={error}
          loading={loading}
          onRetry={reload}
          isEmpty={(d) => d.results.length === 0}
          emptyTitle="No movements match"
        >
          {(d) => (
            <>
              <MovementTable rows={d.results} />
              <Pagination page={page} count={d.count} pageSize={PAGE_SIZE} onPage={setPage} />
            </>
          )}
        </DataState>
      </div>
      {recording && (
        <MovementForm
          warehouses={(warehouses.data?.results ?? []).filter((w) => w.is_active)}
          onClose={() => setRecording(false)}
          onSaved={(m) => {
            setRecording(false);
            setFlash(`${MOVEMENT_LABELS[m.movement_type]} of ${fmtQty(m.quantity)} × ${m.product_sku} recorded.`);
            reload();
          }}
        />
      )}
    </>
  );
}

// The "Record movement" modal. The fields shown depend on the movement type.
function MovementForm({
  warehouses,
  onClose,
  onSaved,
}: {
  warehouses: Warehouse[];
  onClose: () => void;
  onSaved: (m: Movement) => void;
}) {
  const { can } = useAuth();
  // Staff only see purchase, sale and return.
  const types = ALL_TYPES.filter((t) => can("MANAGER") || !MANAGER_TYPES.includes(t));
  const [type, setType] = useState<MovementType>("PURCHASE_IN");
  // Adjustments only: "in" adds stock (to_warehouse), "out" removes it (from_warehouse).
  const [direction, setDirection] = useState<"in" | "out">("in");
  const [form, setForm] = useState({
    product: "",
    from_warehouse: "",
    to_warehouse: "",
    quantity: "",
    unit_cost: "",
    supplier: "",
    reference: "",
    note: "",
  });
  const [error, setError] = useState<ApiError | string | null>(null);
  const [busy, setBusy] = useState(false);

  const products = useFetch<Paginated<Product>>("/products/", { is_active: "true", page_size: 200 });
  // Suppliers are only loaded for purchases (path null = do not fetch).
  const suppliers = useFetch<Paginated<Supplier>>(type === "PURCHASE_IN" ? "/suppliers/" : null, {
    page_size: 200,
  });

  // Which warehouse fields this type needs.
  // Which warehouse fields this type needs: same rules as WAREHOUSE_RULES in
  // backend/inventory/services.py. The server validates again.
  const needsFrom = type === "SALE_OUT" || type === "TRANSFER" || (type === "ADJUSTMENT" && direction === "out");
  const needsTo =
    type === "PURCHASE_IN" || type === "RETURN" || type === "TRANSFER" || (type === "ADJUSTMENT" && direction === "in");
  // Cost is entered for stock coming in; outbound stock leaves at its average cost.
  const showCost = type === "PURCHASE_IN" || type === "RETURN" || (type === "ADJUSTMENT" && direction === "in");

  // Live "Available: N" for the chosen product in the source warehouse.
  const source = useFetch<Paginated<StockLevel>>(
    needsFrom && form.product && form.from_warehouse ? "/stock-levels/" : null,
    { product: form.product, warehouse: form.from_warehouse },
  );
  const available = source.data?.results[0]?.quantity ?? (source.data ? "0" : null);

  const set = (k: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) =>
    setForm({ ...form, [k]: e.target.value });
  const fe = (k: string) => (error instanceof ApiError ? error.field(k) : undefined);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    // Empty inputs are sent as null ("not given"), not as 0.
    const num = (v: string) => (v ? Number(v) : null);
    const body = {
      movement_type: type,
      product: num(form.product),
      from_warehouse: needsFrom ? num(form.from_warehouse) : null,
      to_warehouse: needsTo ? num(form.to_warehouse) : null,
      quantity: form.quantity,
      unit_cost: showCost && form.unit_cost ? form.unit_cost : null,
      supplier: type === "PURCHASE_IN" ? num(form.supplier) : null,
      reference: form.reference,
      note: form.note,
    };
    try {
      // One POST does everything: the server checks stock, updates levels and audits.
      onSaved(await api.post<Movement>("/movements/", body));
    } catch (err) {
      setError(err instanceof ApiError ? err : errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  // Warehouse options; a transfer's destination excludes the chosen source.
  const whOptions = (exclude?: string) =>
    warehouses
      .filter((w) => String(w.id) !== exclude)
      .map((w) => (
        <option key={w.id} value={w.id}>
          {w.code} — {w.name}
        </option>
      ));

  return (
    <Modal title="Record stock movement" open onClose={onClose} wide>
      <form onSubmit={submit} className="space-y-4">
        {error && <Alert>{typeof error === "string" ? error : error.message}</Alert>}
        <div className="flex flex-wrap gap-2" role="radiogroup" aria-label="Movement type">
          {types.map((t) => (
            <button
              type="button"
              key={t}
              role="radio"
              aria-checked={type === t}
              onClick={() => setType(t)}
              className={`rounded-md border px-3 py-1.5 text-sm font-medium ${
                type === t ? "border-indigo-600 bg-indigo-600 text-white" : "border-gray-300 bg-white text-gray-700 hover:bg-gray-50"
              }`}
            >
              {MOVEMENT_LABELS[t]}
            </button>
          ))}
        </div>
        {!can("MANAGER") && (
          <p className="text-xs text-gray-500">Transfers and adjustments require a Manager or Admin.</p>
        )}

        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Product" error={fe("product")}>
            <select className="input" required value={form.product} onChange={set("product")}>
              <option value="">{products.loading ? "Loading…" : "Select product"}</option>
              {products.data?.results.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.sku} — {p.name}
                </option>
              ))}
            </select>
          </Field>
          <Field label="Quantity" error={fe("quantity")}>
            <input className="input" type="number" step="any" min="0" required value={form.quantity} onChange={set("quantity")} />
          </Field>

          {type === "ADJUSTMENT" && (
            <Field label="Direction">
              <select className="input" value={direction} onChange={(e) => setDirection(e.target.value as "in" | "out")}>
                <option value="in">Increase (found / count up)</option>
                <option value="out">Decrease (damaged / count down)</option>
              </select>
            </Field>
          )}

          {needsFrom && (
            <Field
              label={type === "TRANSFER" ? "From warehouse" : "Warehouse"}
              error={fe("from_warehouse")}
              hint={available !== null ? `Available: ${fmtQty(available)}` : undefined}
            >
              <select className="input" required value={form.from_warehouse} onChange={set("from_warehouse")}>
                <option value="">Select warehouse</option>
                {whOptions(type === "TRANSFER" ? form.to_warehouse : undefined)}
              </select>
            </Field>
          )}
          {needsTo && (
            <Field label={type === "TRANSFER" ? "To warehouse" : "Warehouse"} error={fe("to_warehouse")}>
              <select className="input" required value={form.to_warehouse} onChange={set("to_warehouse")}>
                <option value="">Select warehouse</option>
                {whOptions(type === "TRANSFER" ? form.from_warehouse : undefined)}
              </select>
            </Field>
          )}
          {showCost && (
            <Field
              label={type === "PURCHASE_IN" ? "Unit cost" : "Unit cost (optional)"}
              error={fe("unit_cost")}
              hint={type === "PURCHASE_IN" ? undefined : "Defaults to current average cost."}
            >
              <input
                className="input"
                type="number"
                step="0.0001"
                min="0"
                required={type === "PURCHASE_IN"}
                value={form.unit_cost}
                onChange={set("unit_cost")}
              />
            </Field>
          )}
          {type === "PURCHASE_IN" && (
            <Field label="Supplier (optional)" error={fe("supplier")}>
              <select className="input" value={form.supplier} onChange={set("supplier")}>
                <option value="">— None —</option>
                {suppliers.data?.results.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.name}
                  </option>
                ))}
              </select>
            </Field>
          )}
          <Field label="Reference" error={fe("reference")}>
            <input className="input" placeholder="PO / invoice / order no." value={form.reference} onChange={set("reference")} />
          </Field>
        </div>
        <Field label="Note" error={fe("note")}>
          <textarea className="input" rows={2} value={form.note} onChange={set("note")} />
        </Field>
        {showCost && form.quantity && form.unit_cost && (
          <p className="text-sm text-gray-600">
            Total: <strong>{fmtMoney(Number(form.quantity) * Number(form.unit_cost))}</strong>
          </p>
        )}
        <div className="flex justify-end gap-2">
          <Button type="button" variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" loading={busy}>
            Record {MOVEMENT_LABELS[type].toLowerCase()}
          </Button>
        </div>
      </form>
    </Modal>
  );
}
