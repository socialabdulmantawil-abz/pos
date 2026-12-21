"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { listProductCatalog, ProductCatalogRow } from "@/lib/products";
import styles from "@/app/workspace/employees/new/onboarding.module.css";

export default function ProductDetailPage() {
  const { productId } = useParams<{ productId: string }>();
  const [product, setProduct] = useState<ProductCatalogRow | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    let active = true;
    listProductCatalog().then((products) => {
      if (!active) return;
      const found = products.find((item) => item.id === productId);
      if (!found) throw new Error("Product not found.");
      setProduct(found);
    }).catch((loadError: unknown) => { if (active) setError(loadError instanceof Error ? loadError.message : "Unable to load product."); });
    return () => { active = false; };
  }, [productId]);
  if (error) return <main className={styles.page}><p className={styles.error}>{error}</p></main>;
  if (!product) return <main className={styles.page} aria-busy="true">Loading product…</main>;
  const groups: [string, [string, string | number | boolean | null][]][] = [
    ["Product details", [["SKU", product.sku], ["Product name", product.name], ["Filipino name", product.name_fil || "—"], ["Category", product.category], ["Base unit", product.base_unit], ["Barcode", product.barcode || "—"]]],
    ["Units and pricing", [["Unit cost", product.cost ?? "—"], ["Retail price", product.retail_price ?? "—"], ["Wholesale minimum", product.wholesale_min_qty ?? "—"], ["Wholesale price", product.wholesale_price ?? "—"], ["Case unit", product.case_name || "—"], ["Units per case", product.case_factor ?? "—"], ["Case retail price", product.case_retail_price ?? "—"]]],
    ["Sales settings", [["Sold by weight", product.sold_by_weight ? "Yes" : "No"], ["VAT status", product.vat_status], ["Discount", product.discount_type], ["Availability", product.is_active ? "Active" : "Inactive"]]],
  ];
  return (
    <main className={styles.page}>
      <header className={styles.header}>
        <p className={styles.eyebrow}>Product catalog</p>
        <h1>{product.name}</h1>
        <p className={styles.subtitle}>{product.sku} · {product.is_active ? "Active" : "Inactive"}</p>
      </header>
      {groups.map(([title, fields]) => (
        <section className={styles.formSection} key={title}>
          <h2>{title}</h2>
          <dl className={styles.profileGrid}>
            {fields.map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{String(value)}</dd></div>)}
          </dl>
        </section>
      ))}
      <div className={`${styles.formActions} ${styles.profileActions}`}>
        <Link className={styles.cancelLink} href="/workspace/products">Back</Link>
        <Link className={styles.primaryAction} href={`/workspace/products/${productId}/edit`}>Edit product</Link>
      </div>
    </main>
  );
}
