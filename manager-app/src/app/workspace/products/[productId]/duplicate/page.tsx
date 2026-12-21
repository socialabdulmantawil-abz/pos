"use client";

import { useParams } from "next/navigation";
import ProductCatalogForm from "@/components/product-catalog-form";

export default function DuplicateProductPage() {
  const { productId } = useParams<{ productId: string }>();
  return <ProductCatalogForm duplicateFrom={productId} />;
}
