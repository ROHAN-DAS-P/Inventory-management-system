"use client";

// /users - Admin only: team members and invitations.
//
// Admins change roles, deactivate users and invite new ones. There is no email
// sending in the MVP: the invite link is shown in the UI to copy and send.

import { useState } from "react";
import { Alert, Badge, Button, DataState, Field, Modal, PageHeader } from "@/components/ui";
import { api, ApiError, errorMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { fmtDate } from "@/lib/format";
import { useFetch } from "@/lib/hooks";
import type { Invitation, Paginated, Role, User } from "@/lib/types";

const ROLES: Role[] = ["ADMIN", "MANAGER", "STAFF"];

export default function UsersPage() {
  const { user: me } = useAuth();
  const users = useFetch<Paginated<User>>("/users/", { page_size: 200, ordering: "email" });
  const invites = useFetch<Paginated<Invitation>>("/invitations/", { page_size: 200 });
  const [inviting, setInviting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [newLink, setNewLink] = useState<string | null>(null);

  // PATCH a role or active flag; reload the list on success.
  async function update(u: User, body: Partial<Pick<User, "role" | "is_active">>) {
    setError(null);
    try {
      await api.patch(`/users/${u.id}/`, body);
      users.reload();
    } catch (e) {
      setError(errorMessage(e));
    }
  }

  // Revoke = DELETE a pending invitation, so its link stops working.
  async function revoke(i: Invitation) {
    setError(null);
    try {
      await api.del(`/invitations/${i.id}/`);
      invites.reload();
    } catch (e) {
      setError(errorMessage(e));
    }
  }

  return (
    <>
      <PageHeader
        title="Users"
        subtitle="Invite teammates, change roles and deactivate accounts."
        actions={<Button onClick={() => setInviting(true)}>Invite user</Button>}
      />
      <div className="space-y-4">
        {error && <Alert>{error}</Alert>}
        {newLink && (
          <Alert kind="success">
            Invitation created. Email delivery is not configured in this MVP — share this link (also
            written to the server log):
            <div className="mt-2 flex gap-2">
              <input className="input font-mono text-xs" readOnly value={newLink} onFocus={(e) => e.target.select()} />
              <Button variant="secondary" onClick={() => navigator.clipboard?.writeText(newLink)}>
                Copy
              </Button>
            </div>
          </Alert>
        )}

        <div className="card">
          <DataState
            data={users.data}
            error={users.error}
            loading={users.loading}
            onRetry={users.reload}
            isEmpty={(d) => d.results.length === 0}
          >
            {(d) => (
              <div className="overflow-x-auto">
                <table className="table">
                  <thead>
                    <tr>
                      <th>User</th>
                      <th>Role</th>
                      <th>Status</th>
                      <th>Last login</th>
                      <th />
                    </tr>
                  </thead>
                  <tbody>
                    {d.results.map((u) => {
                      const self = u.id === me?.id;
                      return (
                        <tr key={u.id} className={u.is_active ? "" : "text-gray-400"}>
                          <td>
                            <div className="font-medium">{u.full_name || u.email}</div>
                            <div className="text-xs text-gray-500">{u.email}</div>
                          </td>
                          <td>
                            <select
                              className="input w-36"
                              value={u.role}
                              disabled={self}
                              title={self ? "You cannot change your own role" : undefined}
                              onChange={(e) => update(u, { role: e.target.value as Role })}
                            >
                              {ROLES.map((r) => (
                                <option key={r}>{r}</option>
                              ))}
                            </select>
                          </td>
                          <td>
                            {u.is_active ? (
                              <Badge className="bg-emerald-100 text-emerald-800">Active</Badge>
                            ) : (
                              <Badge className="bg-gray-200 text-gray-700">Deactivated</Badge>
                            )}
                          </td>
                          <td className="whitespace-nowrap">{fmtDate(u.last_login)}</td>
                          <td className="text-right">
                            {!self && (
                              <Button variant="ghost" onClick={() => update(u, { is_active: !u.is_active })}>
                                {u.is_active ? "Deactivate" : "Reactivate"}
                              </Button>
                            )}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </DataState>
        </div>

        <div className="card">
          <h2 className="border-b border-gray-100 px-4 py-3 font-semibold">Invitations</h2>
          <DataState
            data={invites.data}
            error={invites.error}
            loading={invites.loading}
            onRetry={invites.reload}
            isEmpty={(d) => d.results.length === 0}
            emptyTitle="No invitations yet"
          >
            {(d) => (
              <div className="overflow-x-auto">
                <table className="table">
                  <thead>
                    <tr>
                      <th>Email</th>
                      <th>Role</th>
                      <th>Status</th>
                      <th>Expires</th>
                      <th />
                    </tr>
                  </thead>
                  <tbody>
                    {d.results.map((i) => (
                      <tr key={i.id}>
                        <td>{i.email}</td>
                        <td>{i.role}</td>
                        <td>
                          <Badge
                            className={
                              i.status === "PENDING"
                                ? "bg-sky-100 text-sky-800"
                                : i.status === "ACCEPTED"
                                  ? "bg-emerald-100 text-emerald-800"
                                  : "bg-gray-200 text-gray-700"
                            }
                          >
                            {i.status}
                          </Badge>
                        </td>
                        <td className="whitespace-nowrap">{fmtDate(i.expires_at)}</td>
                        <td className="whitespace-nowrap text-right">
                          {i.accept_url && (
                            <Button variant="ghost" onClick={() => navigator.clipboard?.writeText(i.accept_url!)}>
                              Copy link
                            </Button>
                          )}
                          {i.status !== "ACCEPTED" && (
                            <Button variant="ghost" onClick={() => revoke(i)}>
                              Revoke
                            </Button>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </DataState>
        </div>
      </div>

      {inviting && (
        <InviteForm
          onClose={() => setInviting(false)}
          onSaved={(inv) => {
            setInviting(false);
            setNewLink(inv.accept_url);
            invites.reload();
          }}
        />
      )}
    </>
  );
}

// Invite form: email + role. The response contains the accept link.
function InviteForm({ onClose, onSaved }: { onClose: () => void; onSaved: (i: Invitation) => void }) {
  const [email, setEmail] = useState("");
  const [role, setRole] = useState<Role>("STAFF");
  const [error, setError] = useState<ApiError | string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      onSaved(await api.post<Invitation>("/invitations/", { email, role }));
    } catch (err) {
      setError(err instanceof ApiError ? err : errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal title="Invite user" open onClose={onClose}>
      <form onSubmit={submit} className="space-y-4">
        {error && <Alert>{typeof error === "string" ? error : error.message}</Alert>}
        <Field label="Email" error={error instanceof ApiError ? error.field("email") : undefined}>
          <input className="input" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
        </Field>
        <Field label="Role">
          <select className="input" value={role} onChange={(e) => setRole(e.target.value as Role)}>
            {ROLES.map((r) => (
              <option key={r}>{r}</option>
            ))}
          </select>
        </Field>
        <div className="flex justify-end gap-2">
          <Button type="button" variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" loading={busy}>
            Send invite
          </Button>
        </div>
      </form>
    </Modal>
  );
}
