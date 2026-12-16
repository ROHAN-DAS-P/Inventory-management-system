"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { useAuth } from "@/lib/auth";
import type { Role } from "@/lib/types";
import { Loading } from "./ui";

const NAV: { href: string; label: string; min: Role }[] = [
  { href: "/dashboard", label: "Dashboard", min: "STAFF" },
  { href: "/products", label: "Products", min: "STAFF" },
  { href: "/warehouses", label: "Warehouses", min: "STAFF" },
  { href: "/movements", label: "Stock movements", min: "STAFF" },
  { href: "/suppliers", label: "Suppliers", min: "STAFF" },
  { href: "/reports", label: "Reports", min: "MANAGER" },
  { href: "/users", label: "Users", min: "ADMIN" },
  { href: "/settings", label: "Settings & audit", min: "ADMIN" },
];

const ROLE_BADGE: Record<Role, string> = {
  ADMIN: "bg-indigo-100 text-indigo-800",
  MANAGER: "bg-emerald-100 text-emerald-800",
  STAFF: "bg-gray-200 text-gray-700",
};

export function AppShell({ children }: { children: React.ReactNode }) {
  const { user, loading, logout, can } = useAuth();
  const router = useRouter();
  const pathname = usePathname();
  const [open, setOpen] = useState(false);

  useEffect(() => {
    if (!loading && !user) router.replace(`/login?next=${encodeURIComponent(pathname)}`);
  }, [loading, user, router, pathname]);

  useEffect(() => setOpen(false), [pathname]);

  if (loading || !user) return <Loading label="Checking your session…" />;

  const items = NAV.filter((n) => can(n.min));
  const current = NAV.find((n) => pathname.startsWith(n.href));
  const forbidden = current && !can(current.min);

  return (
    <div className="min-h-screen lg:flex">
      <aside
        className={`${open ? "block" : "hidden"} border-b border-gray-200 bg-white lg:block lg:min-h-screen lg:w-60 lg:shrink-0 lg:border-b-0 lg:border-r`}
      >
        <div className="hidden px-5 py-5 lg:block">
          <p className="text-lg font-bold text-indigo-700">StockPilot</p>
          <p className="truncate text-xs text-gray-500">{user.company.name}</p>
        </div>
        <nav className="flex flex-col gap-0.5 px-3 pb-4 lg:pb-0">
          {items.map((n) => {
            const active = pathname.startsWith(n.href);
            return (
              <Link
                key={n.href}
                href={n.href}
                className={`rounded-md px-3 py-2 text-sm font-medium ${
                  active ? "bg-indigo-50 text-indigo-700" : "text-gray-700 hover:bg-gray-100"
                }`}
              >
                {n.label}
              </Link>
            );
          })}
        </nav>
      </aside>

      <div className="min-w-0 flex-1">
        <header className="flex items-center justify-between gap-3 border-b border-gray-200 bg-white px-4 py-3 sm:px-6">
          <div className="flex items-center gap-3">
            <button
              className="rounded-md border border-gray-300 px-2 py-1 text-sm lg:hidden"
              onClick={() => setOpen((o) => !o)}
              aria-label="Toggle navigation"
            >
              ☰
            </button>
            <span className="font-semibold text-indigo-700 lg:hidden">StockPilot</span>
          </div>
          <div className="flex items-center gap-3 text-sm">
            <span className="hidden text-gray-700 sm:inline">{user.full_name || user.email}</span>
            <span className={`rounded-full px-2 py-0.5 text-xs font-semibold ${ROLE_BADGE[user.role]}`}>
              {user.role}
            </span>
            <button
              onClick={() => {
                logout();
                router.replace("/login");
              }}
              className="text-gray-500 hover:text-gray-900"
            >
              Log out
            </button>
          </div>
        </header>
        <main className="mx-auto max-w-7xl p-4 sm:p-6">
          {forbidden ? (
            <div className="card p-8 text-center text-gray-600">
              You don’t have permission to view this page.
            </div>
          ) : (
            children
          )}
        </main>
      </div>
    </div>
  );
}
