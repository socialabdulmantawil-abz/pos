export type WorkspaceSection = "sales" | "inventory" | "products" | "employees" | "reports";
export type AppRole = "owner" | "hr" | "manager" | "cashier" | "stock_clerk";

const allowedSections: Record<AppRole, WorkspaceSection[]> = {
  owner: ["sales", "inventory", "products", "employees", "reports"],
  hr: ["employees"],
  manager: ["sales", "reports"],
  cashier: ["sales"],
  stock_clerk: ["inventory", "products"],
};

export function canAccessWorkspaceSection(role: string, section: string): boolean {
  return role === "owner" || Boolean(allowedSections[role as AppRole]?.includes(section as WorkspaceSection));
}

export function canAccessDashboard(role: string): boolean {
  return role === "owner" || role === "manager";
}

export function defaultWorkspacePath(role: string): string {
  if (role === "hr") return "/workspace/employees";
  if (role === "stock_clerk") return "/workspace/inventory";
  return "/workspace/sales";
}
