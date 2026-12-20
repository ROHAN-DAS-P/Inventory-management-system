"use client";

// /warehouses - list, create and edit warehouses (writes need Manager+).
// Each row links to /warehouses/{id} for the stock held there.

import Link from "next/link";
import { useState } from "react";
import { Alert, Badge, Button, DataState, Field, Modal, PageHeader, Pagination } from "@/components/ui";
import { api, ApiError, errorMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useDebounced, useFetch } from "@/lib/hooks";
import type { Paginated, Warehouse } from "@/lib/types";

const PAGE_SIZE = 20;

export default function WarehousesPage() {
  const { can } = useAuth();
  const canEdit = can("MANAGER");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const [editing, setEditing] = useState<Warehouse | "new" | null>(null);
  const q = useDebounced(search);
  const { data, error, loading, reload } = useFetch<Paginated<Warehouse>>("/warehouses/", {
    search: q,
    page,
    page_size: PAGE_SIZE,
  });

  return (
    <>
      <PageHeader
        title="Warehouses"
        subtitle="Locations where stock is held."
        actions={canEdit && <Button onClick={() => setEditing("new")}>New warehouse</Button>}
      />
      <div className="card mb-4 p-3">
        <input
          className="input max-w-md"
          placeholder="Search name, code, address…"
          value={search}
          onChange={(e) => {
            setSearch(e.target.value);
            setPage(1);
          }}
        />
      </div>
      <div className="card">
        <DataState
          data={data}
          error={error}
          loading={loading}
          onRetry={reload}
          isEmpty={(d) => d.results.length === 0}
          emptyTitle="No warehouses"
          emptyHint={canEdit ? "Create your first warehouse to start recording stock." : undefined}
        >
          {(d) => (
            <>
              <div className="overflow-x-auto">
                <table className="table">
                  <thead>
                    <tr>
                      <th>Code</th>
                      <th>Name</th>
                      <th>Address</th>
                      <th>Status</th>
                      <th />
                    </tr>
                  </thead>
                  <tbody>
                    {d.results.map((w) => (
                      <tr key={w.id}>
                        <td className="font-mono text-xs">{w.code}</td>
                        <td>{w.name}</td>
                        <td className="text-gray-600">{w.address || "—"}</td>
                        <td>
                          {w.is_active ? (
                            <Badge className="bg-emerald-100 text-emerald-800">Active</Badge>
                          ) : (
                            <Badge className="bg-gray-200 text-gray-700">Inactive</Badge>
                          )}
                        </td>
                        <td className="whitespace-nowrap text-right">
                          <Link href={`/warehouses/${w.id}`} className="px-3 text-sm font-medium text-indigo-700 hover:underline">
                            View stock
                          </Link>
                          {canEdit && (
                            <Button variant="ghost" onClick={() => setEditing(w)}>
                              Edit
                            </Button>
                          )}
                        </td>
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
        <WarehouseForm
          warehouse={editing === "new" ? null : editing}
          onClose={() => setEditing(null)}
          onSaved={() => {
            setEditing(null);
            reload();
          }}
        />
      )}
    </>
  );
}

// Create / edit form. `warehouse` undefined = create, otherwise edit.
function WarehouseForm({
  warehouse,
  onClose,
  onSaved,
}: {
  warehouse: Warehouse | null;
  onClose: () => void;
  onSaved: () => void;
}) {
  const [form, setForm] = useState({
    name: warehouse?.name ?? "",
    code: warehouse?.code ?? "",
    address: warehouse?.address ?? "",
    is_active: warehouse?.is_active ?? true,
  });
  const [error, setError] = useState<ApiError | string | null>(null);
  const [busy, setBusy] = useState(false);
  const fe = (k: string) => (error instanceof ApiError ? error.field(k) : undefined);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      if (warehouse) await api.patch(`/warehouses/${warehouse.id}/`, form);
      else await api.post("/warehouses/", form);
      onSaved();
    } catch (err) {
      setError(err instanceof ApiError ? err : errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal title={warehouse ? `Edit ${warehouse.code}` : "New warehouse"} open onClose={onClose}>
      <form onSubmit={submit} className="space-y-4">
        {error && <Alert>{typeof error === "string" ? error : error.message}</Alert>}
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Name" error={fe("name")}>
            <input className="input" required value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
          </Field>
          <Field label="Code" error={fe("code")}>
            <input className="input" required value={form.code} onChange={(e) => setForm({ ...form, code: e.target.value })} />
          </Field>
        </div>
        <Field label="Address" error={fe("address")}>
          <textarea className="input" rows={2} value={form.address} onChange={(e) => setForm({ ...form, address: e.target.value })} />
        </Field>
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={form.is_active} onChange={(e) => setForm({ ...form, is_active: e.target.checked })} />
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
