"use client";

import { useParams } from "next/navigation";
import ProductCatalogForm from "@/components/product-catalog-form";

export default function EditProductPage() {
  const { productId } = useParams<{ productId: string }>();
  return <ProductCatalogForm productId={productId} />;
}
