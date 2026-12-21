"use client";

import Link from "next/link";
import { useEffect, useState, type FormEvent } from "react";
import { useRouter } from "next/navigation";
import { getNextProductSku, listProductCatalog, listProductCategories, lookupProductBarcode, ProductBarcodeMatch, ProductCatalogInput, ProductCatalogRow, ProductCategory, saveProductCatalog, searchProductCatalogByBarcode } from "@/lib/products";
import styles from "@/app/workspace/employees/new/onboarding.module.css";

type FormValues = Omit<ProductCatalogInput, "cost" | "retail_price" | "wholesale_min_qty" | "wholesale_price" | "case_factor" | "case_retail_price"> & {
  cost: string;
  retail_price: string;
  wholesale_price: string;
  case_factor: string;
  case_retail_price: string;
};

const initial: FormValues = {
  sku: "", name: "", name_fil: "", category_id: "", base_unit: "", sold_by_weight: false,
  vat_status: "vatable", discount_type: "none", is_active: true, barcode: "", cost: "",
  retail_price: "", wholesale_price: "", case_name: "", case_factor: "", case_retail_price: "",
};

const steps = ["Product details", "Units & pricing", "Sales settings"];
const fieldLabels: Partial<Record<keyof FormValues, string>> = {
  sku: "SKU", name: "Product name", name_fil: "Product name (Filipino)", category_id: "Category",
  base_unit: "Base unit", barcode: "Barcode", cost: "Unit cost", retail_price: "Retail price",
  wholesale_price: "Wholesale price", case_name: "Case unit name", case_factor: "Units per case",
  case_retail_price: "Case retail price", vat_status: "VAT status", discount_type: "Discount type",
};

function fromProduct(product: ProductCatalogRow): FormValues {
  return {
    sku: product.sku, name: product.name, name_fil: product.name_fil, category_id: product.category_id,
    base_unit: product.base_unit, sold_by_weight: product.sold_by_weight, vat_status: product.vat_status,
    discount_type: product.discount_type, is_active: product.is_active, barcode: product.barcode,
    cost: product.cost === null ? "" : String(product.cost), retail_price: product.retail_price === null ? "" : String(product.retail_price),
    wholesale_price: product.wholesale_price === null ? "" : String(product.wholesale_price), case_name: product.case_name,
    case_factor: product.case_factor === null ? "" : String(product.case_factor), case_retail_price: product.case_retail_price === null ? "" : String(product.case_retail_price),
  };
}

export default function ProductCatalogForm({ productId, duplicateFrom }: { productId?: string; duplicateFrom?: string }) {
  const router = useRouter();
  const [values, setValues] = useState<FormValues>(initial);
  const [categories, setCategories] = useState<ProductCategory[]>([]);
  const [step, setStep] = useState(0);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [noBarcode, setNoBarcode] = useState(false);
  const [barcodeMatches, setBarcodeMatches] = useState<ProductCatalogRow[]>([]);
  const [barcodeStatus, setBarcodeStatus] = useState<"idle" | "searching" | "clear" | "matches" | "error">("idle");
  const [exactBarcodeMatch, setExactBarcodeMatch] = useState<ProductBarcodeMatch | null>(null);

  useEffect(() => {
    let active = true;
    const sourceId = productId ?? duplicateFrom;
    Promise.all([listProductCategories(), getNextProductSku(), sourceId ? listProductCatalog() : Promise.resolve([] as ProductCatalogRow[])])
      .then(([categoryList, nextSku, products]) => {
        if (!active) return;
        setCategories(categoryList);
        if (sourceId) {
          const product = products.find((item) => item.id === sourceId);
          if (!product) throw new Error("Product not found.");
          setValues(productId ? fromProduct(product) : { ...fromProduct(product), sku: nextSku, is_active: true });
          if (!product.barcode) setNoBarcode(true);
        } else if (categoryList.length) {
          setValues((current) => ({ ...current, sku: nextSku, category_id: categoryList[0].id }));
        }
      })
      .catch((loadError: unknown) => { if (active) setError(loadError instanceof Error ? loadError.message : "Unable to load product form."); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [productId, duplicateFrom]);

  useEffect(() => {
    if (productId || noBarcode || !values.barcode.trim()) {
      return;
    }
    let active = true;
    const timer = window.setTimeout(() => {
      const barcode = values.barcode.trim();
      void Promise.all([searchProductCatalogByBarcode(barcode), lookupProductBarcode(barcode)])
        .then(([matches, exact]) => { if (active) { setBarcodeMatches(matches); setExactBarcodeMatch(exact); setBarcodeStatus(exact ? "matches" : "clear"); } })
        .catch(() => { if (active) { setBarcodeMatches([]); setExactBarcodeMatch(null); setBarcodeStatus("error"); } });
    }, 250);
    return () => { active = false; window.clearTimeout(timer); };
  }, [values.barcode, noBarcode, productId]);

  const barcodeCleared = Boolean(productId || noBarcode || (values.barcode.trim() && barcodeStatus === "clear"));

  function change<K extends keyof FormValues>(key: K, value: FormValues[K]) {
    setValues((current) => ({ ...current, [key]: typeof value === "string" && key !== "barcode" ? value.toLocaleUpperCase("en-PH") : value }));
  }

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    if (!values.sku.trim() || !values.name.trim() || !values.category_id || !values.base_unit.trim()) {
      setError("Complete SKU, product name, category, and base unit before saving.");
      setStep(0);
      return;
    }
    if (values.sold_by_weight && values.base_unit.trim().toLowerCase() !== "kg") {
      setError("Products sold by weight must use kg as the base unit.");
      setStep(0);
      return;
    }
    if (values.wholesale_price && !/^\d+(?:\.\d+)?$/.test(values.wholesale_price)) {
      setError("Enter a valid wholesale price.");
      setStep(1);
      return;
    }
    setSaving(true);
    try {
      const payload: ProductCatalogInput = {
        ...values,
        sku: values.sku.trim(), name: values.name.trim(), name_fil: values.name_fil.trim(),
        base_unit: values.base_unit.trim().toLowerCase(), barcode: values.barcode.trim(), case_name: values.case_name.trim(),
        cost: values.cost || null, retail_price: values.retail_price || null,
        wholesale_min_qty: values.wholesale_price ? "25" : null, wholesale_price: values.wholesale_price || null,
        case_factor: values.case_factor || null, case_retail_price: values.case_retail_price || null,
      };
      const product = await saveProductCatalog(payload, productId);
      router.push(`/workspace/products/${product.id}`);
    } catch (saveError: unknown) {
      setError(saveError instanceof Error ? saveError.message : "Unable to save product.");
    } finally {
      setSaving(false);
    }
  }

  const field = (key: keyof FormValues, type = "text") => {
    const disabled = (key === "sku") || (!productId && key !== "barcode" && !barcodeCleared) || (key === "barcode" && noBarcode);
    const required = ["sku", "name", "category_id", "base_unit"].includes(key) || (key === "barcode" && !productId && !noBarcode);
    if (key === "barcode") return <div className={`${styles.field} ${styles.fullWidth}`} key={key}>
      <div className={styles.addressFieldHeader}><span className={styles.label}>Barcode <span className={styles.requiredMark}>{required ? "Required · search catalog" : "Optional"}</span></span>{!productId && <label className={styles.addressCheck}><input checked={noBarcode} type="checkbox" onChange={(event) => { const checked = event.target.checked; setNoBarcode(checked); setBarcodeStatus("idle"); setBarcodeMatches([]); setExactBarcodeMatch(null); if (checked) change("barcode", ""); }} /><span>No barcode available</span></label>}</div>
      <input aria-label="Search products by barcode" autoComplete="off" disabled={noBarcode} type="search" value={values.barcode} onChange={(event) => { const barcode = event.target.value; change("barcode", barcode); setBarcodeMatches([]); setExactBarcodeMatch(null); setBarcodeStatus(barcode.trim() ? "searching" : "idle"); }} />
      {!productId && values.barcode.trim() && barcodeStatus === "searching" && <small className={styles.hint}>Searching existing product barcodes…</small>}
      {!productId && barcodeStatus === "clear" && <small className={styles.barcodeClear}>No exact barcode match found. You can continue.</small>}
      {!productId && barcodeStatus === "error" && <small className={styles.barcodeError}>Could not verify this barcode. Other fields remain locked.</small>}
      {!productId && exactBarcodeMatch && <div className={styles.barcodeMatches}><strong>This barcode is already in the catalog</strong><Link href={`/workspace/products/${exactBarcodeMatch.product_id}`}><span>{exactBarcodeMatch.product_sku} · {exactBarcodeMatch.product_name}</span><small>{exactBarcodeMatch.unit_name} · View existing product</small></Link></div>}
      {!productId && !exactBarcodeMatch && barcodeStatus === "clear" && barcodeMatches.length > 0 && <div className={styles.barcodeMatches}><strong>Similar barcode matches</strong>{barcodeMatches.slice(0, 5).map((match) => <Link href={`/workspace/products/${match.id}`} key={match.id}><span>{match.sku} · {match.name}</span><small>{match.barcode || "Barcode match"} · View product</small></Link>)}</div>}
    </div>;
    return <label className={styles.field} key={key}>
      <span className={styles.label}>{fieldLabels[key]} <span className={styles.requiredMark}>{key === "sku" ? productId ? "Existing SKU" : "Auto-generated" : required ? "Required" : "Optional"}</span></span>
      {key === "category_id" ? <select disabled={disabled} value={values.category_id} onChange={(event) => setValues((current) => ({ ...current, category_id: event.target.value }))}><option value="" disabled>Select category</option>{categories.map((category) => <option key={category.id} value={category.id}>{category.name}</option>)}</select> : key === "vat_status" ? <select disabled={disabled} value={values.vat_status} onChange={(event) => setValues((current) => ({ ...current, vat_status: event.target.value as FormValues["vat_status"] }))}><option value="vatable">Vatable</option><option value="exempt">Exempt</option></select> : key === "discount_type" ? <select disabled={disabled} value={values.discount_type} onChange={(event) => setValues((current) => ({ ...current, discount_type: event.target.value as FormValues["discount_type"] }))}><option value="none">None</option><option value="bnpc_5">BNPC 5%</option><option value="statutory_20">Statutory 20%</option></select> : <input autoComplete="off" disabled={disabled} inputMode={type === "number" ? "decimal" : undefined} type={type === "number" ? "text" : type} value={String(values[key])} onChange={(event) => change(key, event.target.value as FormValues[typeof key])} />}
    </label>;
  };

  return <main className={styles.page}>
    <header className={styles.header}><p className={styles.eyebrow}>Products · Catalog</p><h1>{productId ? "Edit product" : duplicateFrom ? "Duplicate product" : "New product"}</h1><p className={styles.subtitle}>Add catalog details, packaging, and prices. Fields marked required must be completed.</p></header>
    {loading ? <section className={styles.card} aria-busy="true">Loading product form…</section> : <form className={`${styles.form} ${styles.wideForm}`} noValidate onSubmit={(event) => { if (step < steps.length - 1) { event.preventDefault(); setStep((current) => current + 1); } else void save(event); }}>
      <ol className={`${styles.stepper} ${styles.productStepper}`} aria-label="Product form steps">{steps.map((title, index) => <li className={step === index ? styles.currentStep : step > index ? styles.completedStep : ""} key={title}><span>{step > index ? "✓" : index + 1}</span><small>{title}</small></li>)}</ol>
      {step === 0 && <section className={styles.formSection}><h2>Product details</h2><div className={styles.fieldGrid}>{field("barcode")}{field("sku")}{field("name")}{field("name_fil")}{field("category_id")}{field("base_unit")}</div></section>}
      {step === 1 && <section className={styles.formSection}><h2>Units and pricing</h2><div className={styles.fieldGrid}>{field("cost", "number")}{field("retail_price", "number")}{field("wholesale_price", "number")}{field("case_name")}{field("case_factor", "number")}{field("case_retail_price", "number")}</div><p className={styles.hint}>Wholesale pricing uses the approved minimum quantity of 25. Prices and costs are saved as effective dated records.</p></section>}
      {step === 2 && <section className={styles.formSection}><h2>Sales settings</h2><div className={styles.fieldGrid}>{field("vat_status")}{field("discount_type")}</div><label className={styles.checkRow}><input checked={values.sold_by_weight} type="checkbox" onChange={(event) => setValues((current) => ({ ...current, sold_by_weight: event.target.checked, base_unit: event.target.checked ? "KG" : current.base_unit }))} />Sold by weight (uses kg as the base unit)</label><label className={styles.checkRow}><input checked={values.is_active} type="checkbox" onChange={(event) => setValues((current) => ({ ...current, is_active: event.target.checked }))} />Product is active and available for sale</label></section>}
      {error && <p className={styles.error} role="alert">{error}</p>}
      <div className={styles.formActions}><Link className={styles.cancelLink} href="/workspace/products">Cancel</Link>{step > 0 && <button className={styles.secondaryButton} disabled={saving} type="button" onClick={() => { setError(""); setStep((current) => current - 1); }}>Back</button>}<button disabled={saving || (step === 0 && !barcodeCleared)} type="submit">{saving ? "Saving…" : step < steps.length - 1 ? "Continue" : productId ? "Save changes" : "Create product"}</button></div>
    </form>}
  </main>;
}
