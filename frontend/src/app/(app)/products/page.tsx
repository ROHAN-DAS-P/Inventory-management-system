"use client";

// /products - the product catalogue.
//
// Everyone can browse, search and filter; Manager+ can create, edit, (de)activate
// products and manage categories. Quantities shown are totals across all warehouses,
// computed by the API (they cannot be edited here: stock changes only via movements).

import { useState } from "react";
import {
  Alert,
  Badge,
  Button,
  DataState,
  Field,
  Modal,
  PageHeader,
  Pagination,
} from "@/components/ui";
import { api, ApiError, errorMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { fmtMoney, fmtQty, UNITS } from "@/lib/format";
import { useDebounced, useFetch } from "@/lib/hooks";
import type { Category, Paginated, Product } from "@/lib/types";

const PAGE_SIZE = 20;

export default function ProductsPage() {
  const { can } = useAuth();
  // Hide write actions for Staff (the API would refuse them with 403 anyway).
  const canEdit = can("MANAGER");
  const [search, setSearch] = useState("");
  const [category, setCategory] = useState("");
  const [active, setActive] = useState("true");
  const [lowOnly, setLowOnly] = useState(false);
  const [ordering, setOrdering] = useState("name");
  const [page, setPage] = useState(1);
  const [editing, setEditing] = useState<Product | "new" | null>(null);
  const [showCategories, setShowCategories] = useState(false);
  // Wait until typing pauses before searching, instead of one request per key.
  const q = useDebounced(search);

  // Categories feed the filter dropdown and the product form (not paginated).
  const categories = useFetch<Category[]>("/categories/");
  const { data, error, loading, reload } = useFetch<Paginated<Product>>("/products/", {
    search: q,
    category,
    is_active: active,
    low_stock: lowOnly ? "true" : undefined,
    ordering,
    page,
    page_size: PAGE_SIZE,
  });

  // Wraps a filter setter so changing any filter also jumps back to page 1.
  const resetPage = <T,>(fn: (v: T) => void) => (v: T) => {
    fn(v);
    setPage(1);
  };

  return (
    <>
      <PageHeader
        title="Products"
        subtitle="Catalogue with live stock totals across all warehouses."
        actions={
          canEdit && (
            <>
              <Button variant="secondary" onClick={() => setShowCategories(true)}>
                Categories
              </Button>
              <Button onClick={() => setEditing("new")}>New product</Button>
            </>
          )
        }
      />

      <div className="card mb-4 grid gap-3 p-3 sm:grid-cols-2 lg:grid-cols-5">
        <input
          className="input lg:col-span-2"
          placeholder="Search SKU, name, barcode…"
          value={search}
          onChange={(e) => resetPage(setSearch)(e.target.value)}
        />
        <select className="input" value={category} onChange={(e) => resetPage(setCategory)(e.target.value)}>
          <option value="">All categories</option>
          {categories.data?.map((c) => (
            <option key={c.id} value={c.id}>
              {c.name}
            </option>
          ))}
        </select>
        <select className="input" value={active} onChange={(e) => resetPage(setActive)(e.target.value)}>
          <option value="true">Active</option>
          <option value="false">Inactive</option>
          <option value="">All</option>
        </select>
        <div className="flex items-center gap-3">
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={lowOnly} onChange={(e) => resetPage(setLowOnly)(e.target.checked)} />
            Low stock only
          </label>
          <select
            className="input"
            aria-label="Sort"
            value={ordering}
            onChange={(e) => setOrdering(e.target.value)}
          >
            <option value="name">Name</option>
            <option value="sku">SKU</option>
            <option value="total_quantity">Stock ↑</option>
            <option value="-total_quantity">Stock ↓</option>
            <option value="-created_at">Newest</option>
          </select>
        </div>
      </div>

      <div className="card">
        <DataState
          data={data}
          error={error}
          loading={loading}
          onRetry={reload}
          isEmpty={(d) => d.results.length === 0}
          emptyTitle="No products found"
          emptyHint={canEdit ? "Try a different filter or create a product." : "Try a different filter."}
        >
          {(d) => (
            <>
              <div className="overflow-x-auto">
                <table className="table">
                  <thead>
                    <tr>
                      <th>SKU</th>
                      <th>Name</th>
                      <th>Category</th>
                      <th className="text-right">In stock</th>
                      <th className="text-right">Reorder at</th>
                      <th className="text-right">Cost</th>
                      <th className="text-right">Price</th>
                      <th>Status</th>
                      {canEdit && <th />}
                    </tr>
                  </thead>
                  <tbody>
                    {d.results.map((p) => (
                      <tr key={p.id}>
                        <td className="font-mono text-xs">{p.sku}</td>
                        <td>{p.name}</td>
                        <td className="text-gray-600">{p.category_name ?? "—"}</td>
                        <td className="text-right tabular-nums">
                          {fmtQty(p.total_quantity)} <span className="text-xs text-gray-400">{p.unit}</span>
                        </td>
                        <td className="text-right tabular-nums text-gray-600">{fmtQty(p.reorder_level)}</td>
                        <td className="text-right tabular-nums">{fmtMoney(p.cost_price)}</td>
                        <td className="text-right tabular-nums">{fmtMoney(p.selling_price)}</td>
                        <td className="space-x-1">
                          {!p.is_active && <Badge className="bg-gray-200 text-gray-700">Inactive</Badge>}
                          {p.is_active && p.is_low_stock && (
                            <Badge className="bg-amber-100 text-amber-800">Low stock</Badge>
                          )}
                          {p.is_active && !p.is_low_stock && (
                            <Badge className="bg-emerald-100 text-emerald-800">OK</Badge>
                          )}
                        </td>
                        {canEdit && (
                          <td className="text-right">
                            <Button variant="ghost" onClick={() => setEditing(p)}>
                              Edit
                            </Button>
                          </td>
                        )}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <Pagination page={page} count={d.count} pageSize={PAGE_SIZE} onPage={setPage} />
            </>
          )}
        </DataState>
      </div>

      {editing && (
        <ProductForm
          product={editing === "new" ? null : editing}
          categories={categories.data ?? []}
          onClose={() => setEditing(null)}
          onSaved={() => {
            setEditing(null);
            reload();
          }}
        />
      )}
      {showCategories && (
        <CategoryManager
          categories={categories.data ?? []}
          onClose={() => setShowCategories(false)}
          onChanged={categories.reload}
        />
      )}
    </>
  );
}

// Create / edit form in a modal. `product` undefined = create, otherwise edit.
function ProductForm({
  product,
  categories,
  onClose,
  onSaved,
}: {
  product: Product | null;
  categories: Category[];
  onClose: () => void;
  onSaved: () => void;
}) {
  const [form, setForm] = useState({
    sku: product?.sku ?? "",
    name: product?.name ?? "",
    category: product?.category ? String(product.category) : "",
    unit: product?.unit ?? "PCS",
    cost_price: product?.cost_price ?? "0",
    selling_price: product?.selling_price ?? "0",
    reorder_level: product?.reorder_level ?? "0",
    barcode: product?.barcode ?? "",
    is_active: product?.is_active ?? true,
  });
  const [error, setError] = useState<ApiError | string | null>(null);
  const [busy, setBusy] = useState(false);
  const set = (k: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) =>
    setForm({ ...form, [k]: e.target.value });
  const fe = (k: string) => (error instanceof ApiError ? error.field(k) : undefined);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    // The API expects a category id number, or null for "no category".
    const body = { ...form, category: form.category ? Number(form.category) : null };
    try {
      // PATCH sends only an update to an existing product; POST creates a new one.
      if (product) await api.patch(`/products/${product.id}/`, body);
      else await api.post("/products/", body);
      onSaved();
    } catch (err) {
      setError(err instanceof ApiError ? err : errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal title={product ? `Edit ${product.sku}` : "New product"} open onClose={onClose} wide>
      <form onSubmit={submit} className="space-y-4">
        {error && <Alert>{typeof error === "string" ? error : error.message}</Alert>}
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="SKU" error={fe("sku")}>
            <input className="input" required value={form.sku} onChange={set("sku")} />
          </Field>
          <Field label="Name" error={fe("name")}>
            <input className="input" required value={form.name} onChange={set("name")} />
          </Field>
          <Field label="Category" error={fe("category")}>
            <select className="input" value={form.category} onChange={set("category")}>
              <option value="">— None —</option>
              {categories.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </select>
          </Field>
          <Field label="Unit of measure" error={fe("unit")}>
            <select className="input" value={form.unit} onChange={set("unit")}>
              {UNITS.map((u) => (
                <option key={u}>{u}</option>
              ))}
            </select>
          </Field>
          <Field label="Cost price" error={fe("cost_price")}>
            <input className="input" type="number" step="0.01" min="0" value={form.cost_price} onChange={set("cost_price")} />
          </Field>
          <Field label="Selling price" error={fe("selling_price")}>
            <input className="input" type="number" step="0.01" min="0" value={form.selling_price} onChange={set("selling_price")} />
          </Field>
          <Field label="Reorder level" error={fe("reorder_level")} hint="Low stock when total ≤ this value.">
            <input className="input" type="number" step="any" min="0" value={form.reorder_level} onChange={set("reorder_level")} />
          </Field>
          <Field label="Barcode (optional)" error={fe("barcode")}>
            <input className="input" value={form.barcode} onChange={set("barcode")} />
          </Field>
        </div>
        <label className="flex items-center gap-2 text-sm">
          <input
            type="checkbox"
            checked={form.is_active}
            onChange={(e) => setForm({ ...form, is_active: e.target.checked })}
          />
          Active
        </label>
        <div className="flex justify-end gap-2">
          <Button type="button" variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" loading={busy}>
            Save
          </Button>
        </div>
      </form>
    </Modal>
  );
}

// Small modal to add and delete categories (Manager+).
function CategoryManager({
  categories,
  onClose,
  onChanged,
}: {
  categories: Category[];
  onClose: () => void;
  onChanged: () => void;
}) {
  const [name, setName] = useState("");
  const [error, setError] = useState<string | null>(null);

  async function add(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      await api.post("/categories/", { name });
      setName("");
      onChanged();
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  async function remove(c: Category) {
    setError(null);
    try {
      await api.del(`/categories/${c.id}/`);
      onChanged();
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  return (
    <Modal title="Categories" open onClose={onClose}>
      {error && <div className="mb-3"><Alert>{error}</Alert></div>}
      <form onSubmit={add} className="mb-4 flex gap-2">
        <input className="input" placeholder="New category" required value={name} onChange={(e) => setName(e.target.value)} />
        <Button type="submit">Add</Button>
      </form>
      {categories.length === 0 ? (
        <p className="text-sm text-gray-500">No categories yet.</p>
      ) : (
        <ul className="divide-y divide-gray-100">
          {categories.map((c) => (
            <li key={c.id} className="flex items-center justify-between py-2 text-sm">
              {c.name}
              <Button variant="ghost" onClick={() => remove(c)}>
                Delete
              </Button>
            </li>
          ))}
        </ul>
      )}
    </Modal>
  );
}
