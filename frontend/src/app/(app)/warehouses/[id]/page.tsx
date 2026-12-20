"use client";

// /warehouses/{id} - stock held in one warehouse: quantity, average cost and value
// per product, searchable (GET /warehouses/{id}/stock/?search=). [id] in the folder
// name is a dynamic URL segment, read with useParams().

import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";
import { Badge, DataState, ErrorState, Loading, PageHeader, Pagination } from "@/components/ui";
import { fmtMoney, fmtQty } from "@/lib/format";
import { useDebounced, useFetch } from "@/lib/hooks";
import type { Paginated, StockLevel, Warehouse } from "@/lib/types";

const PAGE_SIZE = 25;

export default function WarehouseStockPage() {
  const { id } = useParams<{ id: string }>();
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const q = useDebounced(search);
  // Two requests: the warehouse itself (for the title) and its paginated stock.
  const wh = useFetch<Warehouse>(`/warehouses/${id}/`);
  const stock = useFetch<Paginated<StockLevel>>(`/warehouses/${id}/stock/`, {
    search: q,
    page,
    page_size: PAGE_SIZE,
  });

  if (wh.error) return <ErrorState message={wh.error} onRetry={wh.reload} />;
  if (!wh.data) return <Loading />;

  return (
    <>
      <Link href="/warehouses" className="text-sm text-indigo-700 hover:underline">
        ← All warehouses
      </Link>
      <PageHeader
        title={`${wh.data.name} (${wh.data.code})`}
        subtitle={wh.data.address || "Stock currently held at this location."}
      />
      <div className="card mb-4 p-3">
        <input
          className="input max-w-md"
          placeholder="Search product SKU or name…"
          value={search}
          onChange={(e) => {
            setSearch(e.target.value);
            setPage(1);
          }}
        />
      </div>
      <div className="card">
        <DataState
          data={stock.data}
          error={stock.error}
          loading={stock.loading}
          onRetry={stock.reload}
          isEmpty={(d) => d.results.length === 0}
          emptyTitle="No stock in this warehouse"
          emptyHint="Record a purchase or transfer into this warehouse."
        >
          {(d) => (
            <>
              <div className="overflow-x-auto">
                <table className="table">
                  <thead>
                    <tr>
                      <th>SKU</th>
                      <th>Product</th>
                      <th className="text-right">Quantity</th>
                      <th className="text-right">Avg cost</th>
                      <th className="text-right">Value</th>
                      <th />
                    </tr>
                  </thead>
                  <tbody>
                    {d.results.map((s) => (
                      <tr key={s.id}>
                        <td className="font-mono text-xs">{s.product_sku}</td>
                        <td>{s.product_name}</td>
                        <td className="text-right tabular-nums">
                          {fmtQty(s.quantity)} <span className="text-xs text-gray-400">{s.product_unit}</span>
                        </td>
                        <td className="text-right tabular-nums">{fmtMoney(s.avg_cost)}</td>
                        <td className="text-right tabular-nums">{fmtMoney(s.value)}</td>
                        <td>
                          {Number(s.quantity) < 0 && <Badge className="bg-red-100 text-red-800">Negative</Badge>}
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
    </>
  );
}
