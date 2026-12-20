// TypeScript shapes of the API's JSON responses (mirrors the backend serializers).
//
// Decimal fields are typed as string because the API sends them as strings to avoid
// floating-point rounding.

export type Role = "ADMIN" | "MANAGER" | "STAFF";

export interface Company {
  id: number;
  name: string;
  slug: string;
  allow_negative_stock: boolean;
  created_at: string;
}

export interface User {
  id: number;
  email: string;
  first_name: string;
  last_name: string;
  full_name: string;
  role: Role;
  is_active: boolean;
  date_joined: string;
  last_login: string | null;
}

// GET /auth/me/: the logged-in user plus their company.
export interface Me extends User {
  company: Company;
}

// Envelope of every paginated list endpoint.
export interface Paginated<T> {
  count: number;
  next: string | null;
  previous: string | null;
  results: T[];
}

export interface Category {
  id: number;
  name: string;
}

export interface Product {
  id: number;
  sku: string;
  name: string;
  category: number | null;
  category_name: string | null;
  unit: string;
  cost_price: string;
  selling_price: string;
  reorder_level: string;
  barcode: string;
  is_active: boolean;
  total_quantity: string | null;
  is_low_stock: boolean | null;
}

export interface Warehouse {
  id: number;
  name: string;
  code: string;
  address: string;
  is_active: boolean;
}

export interface Supplier {
  id: number;
  name: string;
  email: string;
  phone: string;
  address: string;
}

export interface StockLevel {
  id: number;
  product: number;
  product_sku: string;
  product_name: string;
  product_unit: string;
  reorder_level: string;
  warehouse: number;
  warehouse_code: string;
  warehouse_name: string;
  quantity: string;
  avg_cost: string;
  value: string;
}

export type MovementType = "PURCHASE_IN" | "SALE_OUT" | "TRANSFER" | "ADJUSTMENT" | "RETURN";

export interface Movement {
  id: number;
  movement_type: MovementType;
  product: number;
  product_sku: string;
  product_name: string;
  from_warehouse: number | null;
  from_warehouse_code: string | null;
  to_warehouse: number | null;
  to_warehouse_code: string | null;
  quantity: string;
  unit_cost: string;
  total_cost: string;
  supplier: number | null;
  supplier_name: string | null;
  reference: string;
  note: string;
  created_by_email: string;
  created_at: string;
}

export interface Invitation {
  id: number;
  email: string;
  role: Role;
  status: "PENDING" | "ACCEPTED" | "EXPIRED";
  expires_at: string;
  accepted_at: string | null;
  created_at: string;
  invited_by_email: string | null;
  accept_url: string | null;
}

export interface AuditLog {
  id: number;
  actor_email: string | null;
  action: string;
  entity_type: string;
  entity_id: string;
  changes: Record<string, unknown>;
  created_at: string;
}
