// Table of stock movements, shared by the dashboard, movements page and reports.
// `compact` hides the cost and reference columns (dashboard widget).

import { fmtDate, fmtMoney, fmtQty, MOVEMENT_COLORS, MOVEMENT_LABELS } from "@/lib/format";
import type { Movement } from "@/lib/types";
import { Badge } from "./ui";

export function MovementTable({ rows, compact }: { rows: Movement[]; compact?: boolean }) {
  return (
    <div className="overflow-x-auto">
      <table className="table">
        <thead>
          <tr>
            <th>When</th>
            <th>Type</th>
            <th>Product</th>
            <th className="text-right">Qty</th>
            <th>From → To</th>
            {!compact && <th className="text-right">Unit cost</th>}
            {!compact && <th>Reference</th>}
            <th>By</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((m) => (
            <tr key={m.id}>
              <td className="whitespace-nowrap text-gray-600">{fmtDate(m.created_at)}</td>
              <td>
                <Badge className={MOVEMENT_COLORS[m.movement_type]}>
                  {MOVEMENT_LABELS[m.movement_type]}
                </Badge>
              </td>
              <td>
                <span className="font-mono text-xs text-gray-500">{m.product_sku}</span>{" "}
                {m.product_name}
              </td>
              <td className="text-right font-medium tabular-nums">{fmtQty(m.quantity)}</td>
              <td className="whitespace-nowrap text-gray-600">
                {m.from_warehouse_code ?? "—"} → {m.to_warehouse_code ?? "—"}
              </td>
              {!compact && <td className="text-right tabular-nums">{fmtMoney(m.unit_cost)}</td>}
              {!compact && (
                <td className="max-w-48 truncate text-gray-600" title={m.note}>
                  {m.reference || "—"}
                  {m.supplier_name && <span className="text-gray-400"> · {m.supplier_name}</span>}
                </td>
              )}
              <td className="whitespace-nowrap text-gray-500">{m.created_by_email}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
