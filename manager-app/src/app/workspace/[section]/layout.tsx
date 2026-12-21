import { notFound } from "next/navigation";
import { getCurrentUser } from "@/lib/server-auth";
import { canAccessWorkspaceSection } from "@/lib/workspace-access";
import type { ReactNode } from "react";

export default async function WorkspaceSectionLayout({
  children,
  params,
}: { children: ReactNode; params: Promise<{ section: string }> }) {
  const [{ section }, user] = await Promise.all([params, getCurrentUser()]);

  if (!canAccessWorkspaceSection(user.role, section)) {
    notFound();
  }

  return children;
}
