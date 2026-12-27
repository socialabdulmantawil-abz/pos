import * as Crypto from "expo-crypto";

export type Branch = {
  id: string;
  code: string;
  name: string;
  is_main: boolean;
  is_active: boolean;
};

export type Category = { id: string; name: string };

export type ProductRow = {
  id: string;
  sku: string;
  name: string;
  name_fil: string;
  category: string;
  category_id: string;
  base_unit: string;
  barcode: string;
  sold_by_weight: boolean;
  is_active: boolean;
};

export type CatalogUnit = {
  id: string;
  name: string;
  factor: string;
  is_base: boolean;
};

export type CatalogProduct = {
  id: string;
  sku: string;
  name: string;
  base_unit: string;
  units: CatalogUnit[];
};

export type CheckoutCatalog = { products: CatalogProduct[] };

export type QuoteLine = {
  product_unit_id: string;
  sku: string;
  product_name: string;
  unit_name: string;
  quantity: string;
  unit_price: string;
  line_total: string;
  price_tier: string;
};

export type Quote = {
  branch_id: string;
  lines: QuoteLine[];
  total: string;
};

export type PaymentMethod = "cash" | "gcash" | "maya" | "card";

type ApiError = { detail?: unknown };

const apiBaseUrl = (process.env.EXPO_PUBLIC_API_BASE_URL ?? "http://127.0.0.1:8000").replace(/\/$/, "");

function detailMessage(detail: unknown): string | null {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail.map((entry) => {
      if (typeof entry === "string") return entry;
      if (entry && typeof entry === "object" && "msg" in entry) return String(entry.msg);
      return "";
    }).filter(Boolean).join(" ");
  }
  return null;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${apiBaseUrl}/api/v1${path}`, {
      ...init,
      credentials: "include",
      headers: { Accept: "application/json", ...init?.headers },
    });
  } catch {
    throw new Error(`Cannot reach the POS server at ${apiBaseUrl}. Check the API address and network.`);
  }
  if (!response.ok) {
    let message = `Request failed (${response.status}).`;
    try {
      const body = await response.json() as ApiError;
      message = detailMessage(body.detail) ?? message;
    } catch {
      // Keep the status message when the server response is not JSON.
    }
    if (response.status === 401) throw new Error("Sign in again to continue.");
    throw new Error(message);
  }
  return response.json() as Promise<T>;
}

export async function csrfToken(): Promise<string> {
  const body = await request<{ csrf_token: string }>("/auth/csrf");
  return body.csrf_token;
}

export async function signIn(employeeNumber: string, pin: string) {
  const token = await csrfToken();
  return request<{ full_name: string; role: string; employee_number: string; must_change_pin: boolean }>("/auth/login", {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-CSRFToken": token },
    body: JSON.stringify({ employee_number: employeeNumber, pin }),
  });
}

export async function currentUser() {
  return request<{ full_name: string; role: string; employee_number: string; must_change_pin: boolean }>("/auth/me");
}

export async function changePin(currentPin: string, newPin: string) {
  const token = await csrfToken();
  return request<{ detail: string }>("/auth/change-pin", {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-CSRFToken": token },
    body: JSON.stringify({ current_pin: currentPin, new_pin: newPin }),
  });
}

export async function signOut() {
  const token = await csrfToken();
  return request<{ detail: string }>("/auth/logout", {
    method: "POST",
    headers: { "X-CSRFToken": token },
  });
}

export async function listBranches() {
  return request<Branch[]>("/branches");
}

export async function loadProducts() {
  return request<ProductRow[]>("/products?offset=0&limit=500");
}

export async function loadCategories() {
  return request<Category[]>("/categories");
}

export async function loadCheckoutCatalog(branchId: string) {
  return request<{ catalog: CheckoutCatalog }>(`/checkout/offline-catalog?branch_id=${encodeURIComponent(branchId)}`);
}

export async function lookupBarcode(code: string) {
  return request<{
    product_id: string;
    product_sku: string;
    product_name: string;
    unit_id: string;
    unit_name: string;
    factor: string;
  }>(`/barcodes/${encodeURIComponent(code)}`);
}

export async function quoteCart(branchId: string, items: { product_unit_id: string; quantity: string }[]) {
  const token = await csrfToken();
  return request<Quote>("/checkout/quote", {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-CSRFToken": token },
    body: JSON.stringify({ branch_id: branchId, items }),
  });
}

export async function completeSale(
  branchId: string,
  items: { product_unit_id: string; quantity: string }[],
  method: PaymentMethod,
  amount: string,
  reference: string,
) {
  const token = await csrfToken();
  return request<{ id: string; total: string; change_due: string; receipt_number: string }>("/sales/", {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-CSRFToken": token },
    body: JSON.stringify({
      branch_id: branchId,
      items,
      payments: [{ method, amount, reference }],
      request_id: Crypto.randomUUID(),
    }),
  });
}

export function apiUrl() {
  return apiBaseUrl;
}
