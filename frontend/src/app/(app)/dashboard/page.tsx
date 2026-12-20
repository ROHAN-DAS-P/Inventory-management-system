"use client";

// /dashboard - headline numbers and recent movements (GET /reports/dashboard/).
// Visible to every role; the low-stock card links to the report only for Manager+.

import Link from "next/link";
import { MovementTable } from "@/components/MovementTable";
import { DataState, PageHeader, StatCard } from "@/components/ui";
import { useAuth } from "@/lib/auth";
import { fmtMoney } from "@/lib/format";
import { useFetch } from "@/lib/hooks";
import type { Movement } from "@/lib/types";

interface Dashboard {
  total_skus: number;
  total_stock_value: string;
  low_stock_count: number;
  warehouse_count: number;
  recent_movements: Movement[];
}

export default function DashboardPage() {
  const { user, can } = useAuth();
  const { data, error, loading, reload } = useFetch<Dashboard>("/reports/dashboard/");

  return (
    <>
      <PageHeader title="Dashboard" subtitle={`Welcome back${user?.first_name ? `, ${user.first_name}` : ""}.`} />
      <DataState data={data} error={error} loading={loading} isEmpty={() => false} onRetry={reload}>
        {(d) => (
          <div className="space-y-6">
            <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
              <StatCard label="Active SKUs" value={d.total_skus} />
              <StatCard label="Total stock value" value={fmtMoney(d.total_stock_value)} />
              <StatCard
                label="Low-stock products"
                value={
                  can("MANAGER") ? (
                    <Link href="/reports" className="hover:underline">
                      {d.low_stock_count}
                    </Link>
                  ) : (
                    d.low_stock_count
                  )
                }
                tone={d.low_stock_count > 0 ? "warn" : "default"}
              />
              <StatCard label="Warehouses" value={d.warehouse_count} />
            </div>
            <div className="card">
              <div className="flex items-center justify-between border-b border-gray-100 px-4 py-3">
                <h2 className="font-semibold">Recent movements</h2>
                <Link href="/movements" className="text-sm text-indigo-700 hover:underline">
                  View all
                </Link>
              </div>
              {d.recent_movements.length === 0 ? (
                <p className="p-6 text-center text-sm text-gray-500">
                  No stock movements yet. Record a purchase to get started.
                </p>
              ) : (
                <MovementTable rows={d.recent_movements} compact />
              )}
            </div>
          </div>
        )}
      </DataState>
    </>
  );
}
