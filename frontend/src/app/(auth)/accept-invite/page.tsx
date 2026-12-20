"use client";

// /accept-invite?token=... - the link an Admin sends. The new user picks a name and
// password; company and role come from the invitation on the server.

import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { Alert, Button, Field } from "@/components/ui";
import { ApiError, errorMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth";

function AcceptInviteForm() {
  const { acceptInvite, user } = useAuth();
  const router = useRouter();
  // The single-use invite token from the link.
  const token = useSearchParams().get("token") || "";
  const [form, setForm] = useState({ first_name: "", last_name: "", password: "" });
  const [error, setError] = useState<ApiError | string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (user) router.replace("/dashboard");
  }, [user, router]);

  const set = (k: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement>) =>
    setForm({ ...form, [k]: e.target.value });

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await acceptInvite({ token, ...form });
    } catch (err) {
      setError(err instanceof ApiError ? err : errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  if (!token) return <Alert>This invite link is missing its token.</Alert>;

  return (
    <form onSubmit={submit} className="space-y-4">
      <h1 className="text-lg font-semibold">Join your team</h1>
      <p className="text-sm text-gray-500">Set a password to activate your account.</p>
      {error && <Alert>{typeof error === "string" ? error : error.message}</Alert>}
      <div className="grid grid-cols-2 gap-3">
        <Field label="First name">
          <input className="input" value={form.first_name} onChange={set("first_name")} />
        </Field>
        <Field label="Last name">
          <input className="input" value={form.last_name} onChange={set("last_name")} />
        </Field>
      </div>
      <Field
        label="Password"
        error={error instanceof ApiError ? error.field("password") : undefined}
      >
        <input
          className="input"
          type="password"
          required
          autoComplete="new-password"
          value={form.password}
          onChange={set("password")}
        />
      </Field>
      <Button type="submit" loading={busy} className="w-full">
        Accept invitation
      </Button>
    </form>
  );
}

export default function AcceptInvitePage() {
  return (
    <Suspense>
      <AcceptInviteForm />
    </Suspense>
  );
}
