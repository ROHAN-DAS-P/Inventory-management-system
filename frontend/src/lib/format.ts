// Display helpers: number/date formatting and labels for movement types.
//
// The API sends decimals as strings ("12.5000"); these format them for people, using
// the browser's locale. Missing values are shown as an em dash.

const money = new Intl.NumberFormat(undefined, {
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});
const qty = new Intl.NumberFormat(undefined, { maximumFractionDigits: 4 });

export const fmtMoney = (v: string | number | null | undefined) =>
  v === null || v === undefined || v === "" ? "—" : money.format(Number(v));

export const fmtQty = (v: string | number | null | undefined) =>
  v === null || v === undefined || v === "" ? "—" : qty.format(Number(v));

export const fmtDate = (v: string | null | undefined) =>
  v ? new Date(v).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" }) : "—";

// Human labels for the backend's MovementType codes.
export const MOVEMENT_LABELS: Record<string, string> = {
  PURCHASE_IN: "Purchase in",
  SALE_OUT: "Sale out",
  TRANSFER: "Transfer",
  ADJUSTMENT: "Adjustment",
  RETURN: "Return",
};

// Tailwind classes for the coloured type badges in tables.
export const MOVEMENT_COLORS: Record<string, string> = {
  PURCHASE_IN: "bg-emerald-100 text-emerald-800",
  SALE_OUT: "bg-sky-100 text-sky-800",
  TRANSFER: "bg-violet-100 text-violet-800",
  ADJUSTMENT: "bg-amber-100 text-amber-800",
  RETURN: "bg-teal-100 text-teal-800",
};

// Units of measure, matching Product.Unit in the backend.
export const UNITS = ["PCS", "BOX", "KG", "G", "L", "ML", "M"];
