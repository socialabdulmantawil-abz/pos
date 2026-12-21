"use client";

import { usePathname } from "next/navigation";

const pageTitles: Record<string, string> = {
  sales: "Sales",
  inventory: "Inventory",
  products: "Products",
  employees: "Employees",
  reports: "Reports",
};

export default function WorkspacePageTitle() {
  const pathname = usePathname();
  const section = pathname.split("/").filter(Boolean)[1] ?? "";
  return <>{pageTitles[section] ?? "Workspace"}</>;
}
