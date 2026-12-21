import { csrfToken } from "./auth";

export type ProductCategory = { id: string; name: string };
export type ProductCatalogInput = {
  sku: string;
  name: string;
  name_fil: string;
  category_id: string;
  base_unit: string;
  sold_by_weight: boolean;
  vat_status: "vatable" | "exempt";
  discount_type: "none" | "bnpc_5" | "statutory_20";
  is_active: boolean;
  barcode: string;
  cost: string | null;
  retail_price: string | null;
  wholesale_min_qty: string | null;
  wholesale_price: string | null;
  case_name: string;
  case_factor: string | null;
  case_retail_price: string | null;
};
export type ProductCatalogRow = ProductCatalogInput & {
  id: string;
  category: string;
};
export type ProductBarcodeMatch = { product_id: string; product_sku: string; product_name: string; unit_name: string };

type ApiError = { detail?: unknown };

function messageFromDetail(detail: unknown) {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) return detail.map((item) => typeof item === "string" ? item : item && typeof item === "object" && "msg" in item ? String(item.msg) : "").filter(Boolean).join(" ");
  return null;
}

async function responseError(response: Response) {
  try {
    const body = await response.json() as ApiError;
    return messageFromDetail(body.detail) ?? `Request failed (${response.status}).`;
  } catch {
    return `Request failed (${response.status}).`;
  }
}

function redirectToLogin(): never {
  sessionStorage.setItem("post-login-path", window.location.pathname + window.location.search);
  window.location.replace("/login");
  throw new Error("Sign-in required.");
}

export async function listProductCategories(): Promise<ProductCategory[]> {
  const response = await fetch("/api/v1/categories", { credentials: "include", cache: "no-store" });
  if (response.status === 401) redirectToLogin();
  if (!response.ok) throw new Error(await responseError(response));
  return response.json() as Promise<ProductCategory[]>;
}

export async function listProductCatalog(): Promise<ProductCatalogRow[]> {
  const response = await fetch("/api/v1/products?offset=0&limit=500", { credentials: "include", cache: "no-store" });
  if (response.status === 401) redirectToLogin();
  if (!response.ok) throw new Error(await responseError(response));
  return response.json() as Promise<ProductCatalogRow[]>;
}

export async function searchProductCatalogByBarcode(barcode: string): Promise<ProductCatalogRow[]> {
  const query = new URLSearchParams({ barcode, offset: "0", limit: "20" });
  const response = await fetch(`/api/v1/products?${query.toString()}`, { credentials: "include", cache: "no-store" });
  if (response.status === 401) redirectToLogin();
  if (!response.ok) throw new Error(await responseError(response));
  return response.json() as Promise<ProductCatalogRow[]>;
}

export async function lookupProductBarcode(barcode: string): Promise<ProductBarcodeMatch | null> {
  const response = await fetch(`/api/v1/barcodes/${encodeURIComponent(barcode)}`, { credentials: "include", cache: "no-store" });
  if (response.status === 401) redirectToLogin();
  if (response.status === 404) return null;
  if (!response.ok) throw new Error(await responseError(response));
  return response.json() as Promise<ProductBarcodeMatch>;
}

export async function getNextProductSku(): Promise<string> {
  const response = await fetch("/api/v1/products/next-sku", { credentials: "include", cache: "no-store" });
  if (response.status === 401) redirectToLogin();
  if (!response.ok) throw new Error(await responseError(response));
  const result = await response.json() as { sku: string };
  return result.sku;
}

export async function saveProductCatalog(input: ProductCatalogInput, productId?: string): Promise<ProductCatalogRow> {
  const token = await csrfToken();
  const response = await fetch(productId ? `/api/v1/products/${productId}/catalog` : "/api/v1/products/catalog", {
    method: productId ? "PATCH" : "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json", "X-CSRFToken": token },
    body: JSON.stringify(input),
  });
  if (response.status === 401) redirectToLogin();
  if (!response.ok) throw new Error(await responseError(response));
  return response.json() as Promise<ProductCatalogRow>;
}
