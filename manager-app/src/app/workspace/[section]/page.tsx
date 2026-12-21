"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { Suspense, useEffect, useMemo, useState } from "react";
import { DataTable, TableAction, TableColumn } from "@/components/data-table";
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

type Product = {
  sku: string;
  name: string;
  name_fil?: string;
  category?: string;
  base_unit: string;
  barcode?: string;
  cost?: string | number | null;
  retail_price?: string | number | null;
  wholesale_min_qty?: string | number | null;
  wholesale_price?: string | number | null;
  case_name?: string;
  case_factor?: string | number | null;
  case_retail_price?: string | number | null;
  discount_type?: string;
  vat_status?: string;
  stock_on_hand?: string;
  is_active: boolean;
};

type Employee = {
  employee_number: string;
  full_name: string;
  role: string;
  is_active: boolean;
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
      apiGet<Product[]>("/api/v1/products?offset=0&limit=100"),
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
      { key: "status", label: "Status", render: (row) => {
        const availability = stockAvailability((row as Product).stock_on_hand);
        return <span aria-label={availability.label} className={`${styles.availabilityDot} ${styles[availability.tone]}`} role="img" title={`${availability.label} (${(row as Product).stock_on_hand ?? 0} ${(row as Product).base_unit})`} />;
      }, value: (row) => stockAvailability((row as Product).stock_on_hand).label, sortable: true, filterable: true },
    ];
    return [
      { key: "employee", label: "Employee", render: (row) => (row as Employee).employee_number },
      { key: "name", label: "Name", render: (row) => (row as Employee).full_name },
      { key: "role", label: "Role", render: (row) => (row as Employee).role },
      { key: "status", label: "Status", render: (row) => ((row as Employee).is_active ? "Active" : "Inactive"), value: (row) => (row as Employee).is_active ? "Active" : "Inactive", sortable: true, filterable: true },
    ];
  }, [section]);
  const rowActions = (): TableAction[] => {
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
        <div className={styles.state}>Loading {title.toLowerCase()}…</div>
      )}

      {state.status === "error" && (
        <div className={styles.error}>
          <strong>Unable to load {title.toLowerCase()}</strong>
          <span>{state.message}</span>
        </div>
      )}

      {state.status === "ready" && state.data.length === 0 && (
        <div className={styles.state}>No {title.toLowerCase()} records found.</div>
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
                {section === "employees" && <Link className={styles.onboardLink} href="/workspace/employees/new">Onboard employee</Link>}
                <span className={styles.liveBadge} role="img" aria-label="Database connected" title="Connected to the live database"><span className={styles.statusDot} /></span>
              </div>}
              columns={tableColumns}
              rows={state.data}
              rowKey={(row) => {
                if (section === "sales" || section === "reports") return (row as Sale).id;
                if (section === "inventory") return (row as InventoryBalance).sku;
                if (section === "products") return (row as Product).sku;
                return (row as Employee).employee_number;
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
