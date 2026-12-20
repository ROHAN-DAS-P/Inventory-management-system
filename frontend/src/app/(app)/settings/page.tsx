"use client";

// /settings - Admin only: company name, the negative-stock policy and the audit log.

import { useState } from "react";
import { Alert, Button, DataState, Field, PageHeader, Pagination } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { fmtDate } from "@/lib/format";
import { useFetch } from "@/lib/hooks";
import type { AuditLog, Company, Paginated } from "@/lib/types";

export default function SettingsPage() {
  const { user, reload: reloadMe } = useAuth();
  const [name, setName] = useState(user?.company.name ?? "");
  const [allowNegative, setAllowNegative] = useState(user?.company.allow_negative_stock ?? false);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ kind: "success" | "error"; text: string } | null>(null);
  const [page, setPage] = useState(1);
  // Audit log, newest first, 20 per page.
  const logs = useFetch<Paginated<AuditLog>>("/audit-logs/", { page, page_size: 20 });

  // PATCH /company/ then reload the session so the sidebar and other pages see the
  // new company name and policy.
  async function save(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setMsg(null);
    try {
      await api.patch<Company>("/company/", { name, allow_negative_stock: allowNegative });
      await reloadMe();
      logs.reload();
      setMsg({ kind: "success", text: "Settings saved." });
    } catch (err) {
      setMsg({ kind: "error", text: errorMessage(err) });
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <PageHeader title="Settings & audit log" />
      <form onSubmit={save} className="card mb-6 max-w-xl space-y-4 p-5">
        <h2 className="font-semibold">Company</h2>
        {msg && <Alert kind={msg.kind}>{msg.text}</Alert>}
        <Field label="Company name">
          <input className="input" required value={name} onChange={(e) => setName(e.target.value)} />
        </Field>
        <label className="flex items-start gap-2 text-sm">
          <input
            type="checkbox"
            className="mt-1"
            checked={allowNegative}
            onChange={(e) => setAllowNegative(e.target.checked)}
          />
          <span>
            <strong>Allow negative stock</strong>
            <span className="block text-gray-500">
              When off (recommended), sales, transfers and adjustments that would take a warehouse below zero are rejected.
            </span>
          </span>
        </label>
        <Button type="submit" loading={busy}>
          Save settings
        </Button>
      </form>

      <div className="card">
        <h2 className="border-b border-gray-100 px-4 py-3 font-semibold">Audit log</h2>
        <DataState
          data={logs.data}
          error={logs.error}
          loading={logs.loading}
          onRetry={logs.reload}
          isEmpty={(d) => d.results.length === 0}
          emptyTitle="No audit entries"
        >
          {(d) => (
            <>
              <div className="overflow-x-auto">
                <table className="table">
                  <thead>
                    <tr>
                      <th>When</th>
                      <th>Who</th>
                      <th>Action</th>
                      <th>Entity</th>
                      <th>Details</th>
                    </tr>
                  </thead>
                  <tbody>
                    {d.results.map((l) => (
                      <tr key={l.id}>
                        <td className="whitespace-nowrap text-gray-600">{fmtDate(l.created_at)}</td>
                        <td className="whitespace-nowrap">{l.actor_email ?? "system"}</td>
                        <td className="font-mono text-xs">{l.action}</td>
                        <td className="whitespace-nowrap text-gray-600">
                          {l.entity_type} #{l.entity_id}
                        </td>
                        <td className="max-w-md truncate font-mono text-xs text-gray-500" title={JSON.stringify(l.changes)}>
                          {Object.entries(l.changes)
                            .map(([k, v]) => `${k}: ${JSON.stringify(v)}`)
                            .join(", ")}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <Pagination page={page} count={d.count} pageSize={20} onPage={setPage} />
            </>
          )}
        </DataState>
      </div>
    </>
  );
}
