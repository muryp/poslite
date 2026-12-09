// Thin client for the Go backend. The frontend never touches SQLite and never decides business rules;
// everything shown here comes from the API, and the backend validates every write.

export type Product = {
  id: string;
  name: string;
  ownership: "OWN" | "THIRD_PARTY";
  price: number | null; // null = price not set yet (never treated as 0)
  allows_toppings: boolean;
  tracks_stock: boolean;
  tracks_production: boolean;
  active: boolean;
  sort_order: number;
};

export type Topping = {
  id: string;
  name: string;
  additional_price: number;
  tracks_stock: boolean;
  active: boolean;
  sort_order: number;
};

export type PaymentMethod = { id: string; name: string; active: boolean; sort_order: number };
export type Device = { id: string; name: string; active: boolean };

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const res = await fetch(`/api${path}`, {
    method,
    headers: body === undefined ? undefined : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error((data as { error?: string }).error ?? `Request failed (${res.status})`);
  return data as T;
}

export const api = {
  health: () => request<{ status: string }>("GET", "/health"),
  products: () => request<Product[]>("GET", "/products"),
  toppings: () => request<Topping[]>("GET", "/toppings"),
  paymentMethods: () => request<PaymentMethod[]>("GET", "/payment-methods"),
  registerDevice: (id?: string) => request<Device>("POST", "/devices/register", id ? { id } : {}),
  renameDevice: (d: Device) => request<Device>("PUT", `/devices/${d.id}`, d),
};

const rupiah = new Intl.NumberFormat("id-ID", {
  style: "currency",
  currency: "IDR",
  maximumFractionDigits: 0,
});
export const formatRupiah = (n: number) => rupiah.format(n);
