"use client";

// /suppliers - supplier directory (writes need Manager+). Deleting a supplier that
// purchases reference is refused by the API with 409, shown as an alert.

import { useState } from "react";
import { Alert, Button, DataState, Field, Modal, PageHeader, Pagination } from "@/components/ui";
import { api, ApiError, errorMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useDebounced, useFetch } from "@/lib/hooks";
import type { Paginated, Supplier } from "@/lib/types";

const PAGE_SIZE = 20;

export default function SuppliersPage() {
  const { can } = useAuth();
  const canEdit = can("MANAGER");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const [editing, setEditing] = useState<Supplier | "new" | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const q = useDebounced(search);
  const { data, error, loading, reload } = useFetch<Paginated<Supplier>>("/suppliers/", {
    search: q,
    page,
    page_size: PAGE_SIZE,
  });

  // Ask first, then DELETE; the API error message is shown if it is refused.
  async function remove(s: Supplier) {
    if (!confirm(`Delete supplier "${s.name}"?`)) return;
    setActionError(null);
    try {
      await api.del(`/suppliers/${s.id}/`);
      reload();
    } catch (e) {
      setActionError(errorMessage(e));
    }
  }

  return (
    <>
      <PageHeader
        title="Suppliers"
        subtitle="Linked to purchase movements."
        actions={canEdit && <Button onClick={() => setEditing("new")}>New supplier</Button>}
      />
      {actionError && <div className="mb-4"><Alert>{actionError}</Alert></div>}
      <div className="card mb-4 p-3">
        <input
          className="input max-w-md"
          placeholder="Search suppliers…"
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
          emptyTitle="No suppliers"
        >
          {(d) => (
            <>
              <div className="overflow-x-auto">
                <table className="table">
                  <thead>
                    <tr>
                      <th>Name</th>
                      <th>Email</th>
                      <th>Phone</th>
                      <th>Address</th>
                      {canEdit && <th />}
                    </tr>
                  </thead>
                  <tbody>
                    {d.results.map((s) => (
                      <tr key={s.id}>
                        <td className="font-medium">{s.name}</td>
                        <td className="text-gray-600">{s.email || "—"}</td>
                        <td className="text-gray-600">{s.phone || "—"}</td>
                        <td className="text-gray-600">{s.address || "—"}</td>
                        {canEdit && (
                          <td className="whitespace-nowrap text-right">
                            <Button variant="ghost" onClick={() => setEditing(s)}>
                              Edit
                            </Button>
                            <Button variant="ghost" onClick={() => remove(s)}>
                              Delete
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
        <SupplierForm
          supplier={editing === "new" ? null : editing}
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

// Create / edit form. `supplier` undefined = create, otherwise edit.
function SupplierForm({
  supplier,
  onClose,
  onSaved,
}: {
  supplier: Supplier | null;
  onClose: () => void;
  onSaved: () => void;
}) {
  const [form, setForm] = useState({
    name: supplier?.name ?? "",
    email: supplier?.email ?? "",
    phone: supplier?.phone ?? "",
    address: supplier?.address ?? "",
  });
  const [error, setError] = useState<ApiError | string | null>(null);
  const [busy, setBusy] = useState(false);
  const fe = (k: string) => (error instanceof ApiError ? error.field(k) : undefined);
  const set = (k: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) =>
    setForm({ ...form, [k]: e.target.value });

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      if (supplier) await api.patch(`/suppliers/${supplier.id}/`, form);
      else await api.post("/suppliers/", form);
      onSaved();
    } catch (err) {
      setError(err instanceof ApiError ? err : errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal title={supplier ? "Edit supplier" : "New supplier"} open onClose={onClose}>
      <form onSubmit={submit} className="space-y-4">
        {error && <Alert>{typeof error === "string" ? error : error.message}</Alert>}
        <Field label="Name" error={fe("name")}>
          <input className="input" required value={form.name} onChange={set("name")} />
        </Field>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Email" error={fe("email")}>
            <input className="input" type="email" value={form.email} onChange={set("email")} />
          </Field>
          <Field label="Phone" error={fe("phone")}>
            <input className="input" value={form.phone} onChange={set("phone")} />
          </Field>
        </div>
        <Field label="Address" error={fe("address")}>
          <textarea className="input" rows={2} value={form.address} onChange={set("address")} />
        </Field>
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
