"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { Suspense, useEffect, useMemo, useState } from "react";
import { DataTable, TableAction, TableColumn } from "@/components/data-table";
import { updateEmployeePosAccess } from "@/lib/employees";
import { ProductCatalogInput, ProductCatalogRow, saveProductCatalog } from "@/lib/products";
import styles from "./workspace.module.css";

type Section = "sales" | "inventory" | "products" | "employees" | "reports";

type ApiError = {
  detail?: string;
};

type Sale = {
  id: string;
  receipt_number: string;
  sold_at: string;
  branch_id: string;
  total: string;
};

type Branch = {
  id: string;
  name: string;
};

type InventoryBalance = {
  sku: string;
  product_name: string;
  on_hand: string;
  base_unit: string;
};

type Product = ProductCatalogRow & {
  stock_on_hand?: string;
};

type Employee = {
  id: string;
  employee_number: string;
  full_name: string;
  role: string;
  is_active: boolean;
  branch_ids: string[];
  profile_status: string;
  profile_completion: number;
  employment_status: string;
};

type DataState =
  | { status: "loading"; data: null }
  | { status: "error"; data: null; message: string }
  | { status: "ready"; data: unknown[] };

const sectionLabels: Record<Section, string> = {
  sales: "Sales",
  inventory: "Inventory",
  products: "Products",
  employees: "Employees",
  reports: "Reports",
};

function isSection(value: string): value is Section {
  return value in sectionLabels;
}

async function apiGet<T>(path: string): Promise<T> {
  const response = await fetch(path, {
    credentials: "include",
    cache: "no-store",
  });

  if (!response.ok) {
    if (response.status === 401) {
      sessionStorage.setItem(
        "post-login-path",
        window.location.pathname + window.location.search,
      );
      window.location.replace("/login");
      throw new Error("Sign-in required.");
    }

    let message = "Unable to load database data.";
    try {
      const payload = (await response.json()) as ApiError;
      message = payload.detail ?? message;
    } catch {
      // Keep the stable fallback for non-JSON API errors.
    }
    throw new Error(message);
  }

  return (await response.json()) as T;
}

async function loadSection(section: Section): Promise<unknown[]> {
  if (section === "inventory") {
    const branches = await apiGet<Branch[]>("/api/v1/branches");
    if (!branches.length) {
      return [];
    }
    return apiGet<InventoryBalance[]>(
      `/api/v1/inventory/balances?branch_id=${branches[0].id}`,
    );
  }

  if (section === "products") {
    const [products, branches] = await Promise.all([
      apiGet<Product[]>("/api/v1/products?offset=0&limit=500"),
      apiGet<Branch[]>("/api/v1/branches"),
    ]);
    if (!branches.length) return products.map((product) => ({ ...product, stock_on_hand: "0" }));
    const balances = await apiGet<InventoryBalance[]>(
      `/api/v1/inventory/balances?branch_id=${branches[0].id}`,
    );
    const quantities = new Map(balances.map((balance) => [balance.sku, balance.on_hand]));
    return products.map((product) => ({ ...product, stock_on_hand: quantities.get(product.sku) ?? "0" }));
  }

  if (section === "employees") {
    return apiGet<Employee[]>("/api/v1/employees");
  }

  return apiGet<Sale[]>("/api/v1/sales");
}

function formatMoney(value: string) {
  return new Intl.NumberFormat("en-PH", {
    style: "currency",
    currency: "PHP",
  }).format(Number(value));
}

function displayValue(value: string | number | null | undefined) {
  return value === null || value === undefined || value === "" ? "—" : String(value);
}

function displayMoney(value: string | number | null | undefined) {
  return value === null || value === undefined || value === "" ? "—" : formatMoney(String(value));
}

function stockAvailability(quantityValue: string | undefined) {
  const quantity = Math.max(0, Number(quantityValue) || 0);
  if (quantity <= 0) return { label: "Out of stock", tone: "out" };
  if (quantity <= 5) return { label: "Nearly out of stock", tone: "low" };
  return { label: "Available", tone: "available" };
}

function LoadingSkeleton({ section, title }: { section: string; title: string }) {
  const columnCount = section === "products" ? 18 : section === "inventory" ? 5 : section === "employees" ? 5 : 4;
  const columns = Array.from({ length: columnCount }, (_, index) => index);
  return <div className={styles.loadingContent} role="status" aria-label={`Loading ${title.toLowerCase()} records`}>
    {section === "reports" && <div className={styles.skeletonMetrics}>
      {Array.from({ length: 3 }, (_, index) => <div className={styles.skeletonMetric} key={index}><span className={styles.skeletonBlock} /><span className={`${styles.skeletonBlock} ${styles.skeletonMetricValue}`} /></div>)}
    </div>}
    <section className={`${styles.tableCard} ${styles.skeletonCard}`} aria-hidden="true">
      <div className={styles.skeletonHeading}>
        <span className={`${styles.skeletonBlock} ${styles.skeletonTitle}`} />
        <span className={`${styles.skeletonBlock} ${styles.skeletonSearch}`} />
        <span className={`${styles.skeletonBlock} ${styles.skeletonCount}`} />
      </div>
      <div className={styles.skeletonTable}>
        <div className={styles.skeletonRow} style={{ gridTemplateColumns: `repeat(${columnCount}, minmax(70px, 1fr))` }}>{columns.map((column) => <span className={styles.skeletonBlock} key={column} />)}</div>
        {Array.from({ length: 7 }, (_, row) => <div className={styles.skeletonRow} key={row} style={{ gridTemplateColumns: `repeat(${columnCount}, minmax(70px, 1fr))` }}>{columns.map((column) => <span className={styles.skeletonBlock} key={column} />)}</div>)}
      </div>
    </section>
    <span className={styles.visuallyHidden}>Loading {title.toLowerCase()}…</span>
  </div>;
}

function formatDate(value: string) {
  return new Intl.DateTimeFormat("en-US", {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(new Date(value));
}

function reportSummary(sales: Sale[]) {
  const total = sales.reduce((sum, sale) => sum + Number(sale.total), 0);
  return {
    count: sales.length,
    total,
    average: sales.length ? total / sales.length : 0,
  };
}

function WorkspaceContent() {
  const router = useRouter();
  const params = useParams<{ section: string }>();
  const section = params.section;
  const [state, setState] = useState<DataState>(() =>
    isSection(section)
      ? { status: "loading", data: null }
      : {
          status: "error",
          data: null,
          message: "Unknown workspace section.",
        },
  );

  useEffect(() => {
    if (!isSection(section)) {
      return;
    }

    let active = true;

    loadSection(section)
      .then((data) => {
        if (active) {
          setState({ status: "ready", data });
        }
      })
      .catch((error: unknown) => {
        if (active) {
          if (
            error instanceof Error &&
            error.message === "Sign-in required."
          ) {
            return;
          }

          setState({
            status: "error",
            data: null,
            message:
              error instanceof Error
                ? error.message
                : "Unable to load database data.",
          });
        }
      });

    return () => {
      active = false;
    };
  }, [section]);

  const title = isSection(section) ? sectionLabels[section] : "Workspace";
  const report = useMemo(
    () =>
      section === "reports" && state.status === "ready"
        ? reportSummary(state.data as Sale[])
        : null,
    [section, state],
  );
  const tableColumns = useMemo<TableColumn<unknown>[]>(() => {
    if (section === "sales" || section === "reports") return [
      { key: "receipt", label: "Receipt", render: (row) => (row as Sale).receipt_number },
      { key: "sold-at", label: "Sold at", render: (row) => formatDate((row as Sale).sold_at) },
      { key: "total", label: "Total", align: "right", render: (row) => formatMoney((row as Sale).total) },
    ];
    if (section === "inventory") return [
      { key: "sku", label: "SKU", render: (row) => (row as InventoryBalance).sku, value: (row) => (row as InventoryBalance).sku, sortable: true, filterable: true, sticky: true, width: 130 },
      { key: "product", label: "Product", render: (row) => (row as InventoryBalance).product_name, value: (row) => (row as InventoryBalance).product_name, sortable: true, filterable: true, sticky: true, width: 270 },
      { key: "on-hand", label: "On hand", render: (row) => { const item = row as InventoryBalance; return `${item.on_hand} ${item.base_unit}`; } },
      { key: "stock-level", label: "Stock level", render: (row) => {
        const item = row as InventoryBalance;
        const quantity = Math.max(0, Number(item.on_hand) || 0);
        const tone = quantity <= 0 ? "out" : quantity <= 5 ? "low" : "available";
        const status = quantity <= 0 ? "Out of stock" : quantity <= 5 ? "Nearly out" : "Available";
        const amount = Math.min(100, Math.max(quantity === 0 ? 4 : 8, quantity / 20 * 100));
        return <div className={styles.stockMeter}>
          <span className={styles.stockStatus}>{status}</span>
          <span aria-label={`${status}: ${item.on_hand} ${item.base_unit}`} aria-valuemax={20} aria-valuemin={0} aria-valuenow={Math.min(quantity, 20)} className={`${styles.stockTrack} ${styles[tone]}`} role="meter">
            <span className={styles.stockFill} style={{ width: `${amount}%` }} />
          </span>
        </div>;
      } },
    ];
    if (section === "products") return [
      { key: "sku", label: "SKU", render: (row) => (row as Product).sku, value: (row) => (row as Product).sku, sortable: true, filterable: true, sticky: true, width: 130 },
      { key: "product", label: "Name", render: (row) => (row as Product).name, value: (row) => (row as Product).name, sortable: true, filterable: true, sticky: true, width: 270 },
      { key: "name-fil", label: "Name (Filipino)", render: (row) => displayValue((row as Product).name_fil) },
      { key: "category", label: "Category", render: (row) => displayValue((row as Product).category) },
      { key: "unit", label: "Base unit", render: (row) => (row as Product).base_unit },
      { key: "barcode", label: "Barcode", render: (row) => displayValue((row as Product).barcode) },
      { key: "cost", label: "Cost", align: "right", render: (row) => displayMoney((row as Product).cost) },
      { key: "retail-price", label: "Retail price", align: "right", render: (row) => displayMoney((row as Product).retail_price) },
      { key: "wholesale-min-qty", label: "Wholesale min qty", align: "right", render: (row) => displayValue((row as Product).wholesale_min_qty) },
      { key: "wholesale-price", label: "Wholesale price", align: "right", render: (row) => displayMoney((row as Product).wholesale_price) },
      { key: "case-name", label: "Case name", render: (row) => displayValue((row as Product).case_name) },
      { key: "case-factor", label: "Case factor", align: "right", render: (row) => displayValue((row as Product).case_factor) },
      { key: "case-retail-price", label: "Case retail price", align: "right", render: (row) => displayMoney((row as Product).case_retail_price) },
      { key: "discount-type", label: "Discount type", render: (row) => displayValue((row as Product).discount_type) },
      { key: "vat-status", label: "VAT status", render: (row) => displayValue((row as Product).vat_status) },
      { key: "catalog-status", label: "Catalog status", render: (row) => ((row as Product).is_active ? "Active" : "Inactive"), value: (row) => (row as Product).is_active ? "Active" : "Inactive", sortable: true, filterable: true },
      { key: "status", label: "Status", render: (row) => {
        const availability = stockAvailability((row as Product).stock_on_hand);
        return <span aria-label={availability.label} className={`${styles.availabilityDot} ${styles[availability.tone]}`} role="img" title={`${availability.label} (${(row as Product).stock_on_hand ?? 0} ${(row as Product).base_unit})`} />;
      }, value: (row) => stockAvailability((row as Product).stock_on_hand).label, sortable: true, filterable: true },
    ];
    return [
      { key: "employee", label: "Employee ID", render: (row) => (row as Employee).employee_number, value: (row) => (row as Employee).employee_number, sortable: true, filterable: true, sticky: true, width: 150 },
      { key: "name", label: "Name", render: (row) => (row as Employee).full_name, value: (row) => (row as Employee).full_name, sortable: true, filterable: true, sticky: true, width: 230 },
      { key: "role", label: "POS role", render: (row) => (row as Employee).role, value: (row) => (row as Employee).role, sortable: true, filterable: true },
      { key: "profile", label: "201 file", render: (row) => `${(row as Employee).profile_completion}% · ${(row as Employee).profile_status.replaceAll("_", " ")}`, value: (row) => (row as Employee).profile_status, sortable: true, filterable: true },
      { key: "status", label: "Employment", render: (row) => (row as Employee).employment_status.replaceAll("_", " "), value: (row) => (row as Employee).employment_status, sortable: true, filterable: true },
    ];
  }, [section]);
  const rowActions = (row: unknown): TableAction[] => {
    if (section === "products") {
      const product = row as Product;
      const input: ProductCatalogInput = {
        sku: product.sku,
        name: product.name,
        name_fil: product.name_fil,
        category_id: product.category_id,
        base_unit: product.base_unit,
        sold_by_weight: product.sold_by_weight,
        vat_status: product.vat_status as ProductCatalogInput["vat_status"],
        discount_type: product.discount_type as ProductCatalogInput["discount_type"],
        is_active: product.is_active,
        barcode: product.barcode,
        cost: product.cost === null ? null : String(product.cost),
        retail_price: product.retail_price === null ? null : String(product.retail_price),
        wholesale_min_qty: product.wholesale_min_qty === null ? null : String(product.wholesale_min_qty),
        wholesale_price: product.wholesale_price === null ? null : String(product.wholesale_price),
        case_name: product.case_name,
        case_factor: product.case_factor === null ? null : String(product.case_factor),
        case_retail_price: product.case_retail_price === null ? null : String(product.case_retail_price),
      };
      return [
        { label: "View", icon: "view", onClick: () => router.push(`/workspace/products/${product.id}`) },
        { label: "Edit", icon: "edit", onClick: () => router.push(`/workspace/products/${product.id}/edit`) },
        { label: "Duplicate", icon: "copy", onClick: () => router.push(`/workspace/products/${product.id}/duplicate`) },
        { label: product.is_active ? "Deactivate" : "Activate", icon: "toggle", onClick: () => { void saveProductCatalog({ ...input, is_active: !product.is_active }, product.id).then((updated) => setState((current): DataState => { if (current.status !== "ready") return current; return { status: "ready", data: current.data.map((item) => (item as Product).id === product.id ? { ...product, ...updated, stock_on_hand: product.stock_on_hand } : item) }; })).catch((updateError: unknown) => setState({ status: "error", data: null, message: updateError instanceof Error ? updateError.message : "Unable to update product status." })); } },
      ];
    }
    if (section === "employees") {
      const employee = row as Employee;
      return [
        { label: "View", icon: "view", onClick: () => router.push(`/workspace/employees/${employee.id}`) },
        { label: "Edit", icon: "edit", onClick: () => router.push(`/workspace/employees/${employee.id}/edit`) },
        { label: "Duplicate", icon: "copy", onClick: () => router.push("/workspace/employees/new") },
        { label: employee.is_active ? "Disable POS access" : "Enable POS access", icon: "toggle", onClick: () => { void updateEmployeePosAccess(employee.id, { role: employee.role as "owner" | "hr" | "manager" | "cashier" | "stock_clerk", branch_ids: employee.branch_ids, enabled: !employee.is_active }).then((updated) => setState((current): DataState => { if (current.status !== "ready") return current; return { status: "ready", data: current.data.map((item) => (item as Employee).id === employee.id ? { ...(item as Employee), is_active: updated.is_active } : item) }; })).catch((error: unknown) => setState({ status: "error", data: null, message: error instanceof Error ? error.message : "Unable to update POS access." })); } },
      ];
    }
    return [
      { label: "View", icon: "view", onClick: () => {} },
      { label: "Edit", icon: "edit", onClick: () => {} },
      { label: "Duplicate", icon: "copy", onClick: () => {} },
      { label: "Toggle status", icon: "toggle", onClick: () => {} },
    ];
  };

  return (
    <section className={styles.page}>
      {state.status === "loading" && (
        <LoadingSkeleton section={section} title={title} />
      )}

      {state.status === "error" && (
        <div className={styles.error}>
          <strong>Unable to load {title.toLowerCase()}</strong>
          <span>{state.message}</span>
        </div>
      )}

      {state.status === "ready" && state.data.length === 0 && (
        <div className={styles.state}>No {title.toLowerCase()} records found.{section === "products" && <div className={styles.emptyActions}><Link className={styles.onboardLink} href="/workspace/products/new">New product</Link></div>}</div>
      )}

      {state.status === "ready" && state.data.length > 0 && (
        <>
          {report && (
            <section className={styles.metrics}>
              <article>
                <span>Sales count</span>
                <strong>{report.count}</strong>
              </article>
              <article>
                <span>Total sales</span>
                <strong>{formatMoney(report.total.toString())}</strong>
              </article>
              <article>
                <span>Average sale</span>
                <strong>{formatMoney(report.average.toString())}</strong>
              </article>
            </section>
          )}

          <section className={styles.tableCard}>
            <DataTable
              title={`${title} records`}
              headerAction={<div className={styles.headerActions}>
                {section === "employees" && <Link className={styles.onboardLink} href="/workspace/employees/new">New employee</Link>}
                {section === "products" && <Link className={styles.onboardLink} href="/workspace/products/new">New product</Link>}
                <span className={styles.liveBadge} role="img" aria-label="Database connected" title="Connected to the live database"><span className={styles.statusDot} /></span>
              </div>}
              columns={tableColumns}
              rows={state.data}
              rowKey={(row) => {
                if (section === "sales" || section === "reports") return (row as Sale).id;
                if (section === "inventory") return (row as InventoryBalance).sku;
                if (section === "products") return (row as Product).id;
                return (row as Employee).id;
              }}
              actions={rowActions}
              pageSize={10}
            />
          </section>
        </>
      )}
    </section>
  );
}

export default function WorkspacePage() {
  return (
    <Suspense fallback={<section className={styles.page}>Loading workspace…</section>}>
      <WorkspaceContent />
    </Suspense>
  );
}
