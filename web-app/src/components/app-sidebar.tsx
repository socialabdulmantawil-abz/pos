"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import SidebarDateTime from "@/components/sidebar-date-time";
import type { CurrentUser } from "@/lib/server-auth";
import { canAccessDashboard, canAccessWorkspaceSection } from "@/lib/workspace-access";
import styles from "@/app/page.module.css";

type IconName = "dashboard" | "sales" | "inventory" | "products" | "employees" | "reports" | "settings";

const sections: { title: string; items: { label: string; icon: IconName }[] }[] = [
  { title: "Workspace", items: [{ label: "Dashboard", icon: "dashboard" }, { label: "Sales", icon: "sales" }, { label: "Reports", icon: "reports" }] },
  { title: "Products", items: [{ label: "Products", icon: "products" }, { label: "Inventory", icon: "inventory" }] },
  { title: "HR", items: [{ label: "Employees", icon: "employees" }] },
];

function SidebarIcon({ name }: { name: IconName }) {
  const glyphs: Record<IconName, React.ReactNode> = {
    dashboard: <><rect x="3" y="3" width="7" height="7" rx="1" /><rect x="14" y="3" width="7" height="7" rx="1" /><rect x="3" y="14" width="7" height="7" rx="1" /><rect x="14" y="14" width="7" height="7" rx="1" /></>,
    sales: <><path d="M3 3h2l2.2 10.2a2 2 0 0 0 2 1.6h7.7a2 2 0 0 0 2-1.6L20 7H6" /><circle cx="10" cy="19" r="1" /><circle cx="18" cy="19" r="1" /></>,
    inventory: <><path d="M4 7.5 12 3l8 4.5-8 4.5-8-4.5Z" /><path d="m4 12 8 4.5 8-4.5M4 16.5 12 21l8-4.5" /></>,
    products: <><path d="M20 13V8l-8-4-8 4v5" /><path d="M4 8l8 4 8-4M12 12v9" /></>,
    employees: <><circle cx="9" cy="8" r="3" /><path d="M3 20v-2a6 6 0 0 1 12 0v2M16 5.2a3 3 0 0 1 0 5.6M18 14a5 5 0 0 1 3 4.6V20" /></>,
    reports: <><path d="M4 20V10M10 20V4M16 20v-7M22 20H2" /></>,
    settings: <><circle cx="12" cy="12" r="3" /><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.9l.1.1-2.8 2.8-.1-.1a1.7 1.7 0 0 0-1.9-.3 1.7 1.7 0 0 0-1 1.6v.2h-4V21a1.7 1.7 0 0 0-1-1.6 1.7 1.7 0 0 0-1.9.3l-.1.1L4.2 17l.1-.1a1.7 1.7 0 0 0 .3-1.9A1.7 1.7 0 0 0 3 14H2.8v-4H3a1.7 1.7 0 0 0 1.6-1 1.7 1.7 0 0 0-.3-1.9L4.2 7 7 4.2l.1.1A1.7 1.7 0 0 0 9 4.6a1.7 1.7 0 0 0 1-1.6v-.2h4V3a1.7 1.7 0 0 0 1 1.6 1.7 1.7 0 0 0 1.9-.3l.1-.1L19.8 7l-.1.1a1.7 1.7 0 0 0 .3 1.9 1.7 1.7 0 0 0 1.6 1h.2v4H21a1.7 1.7 0 0 0-1.6 1Z" /></>,
  };

  return <svg aria-hidden="true" fill="none" height={20} viewBox="0 0 24 24" width={20}><g stroke="currentColor" strokeLinecap="round" strokeLinejoin="round" strokeWidth="1.8">{glyphs[name]}</g></svg>;
}

export default function AppSidebar({ user, branchName }: { user: CurrentUser; branchName: string | null }) {
  const pathname = usePathname();
  const visibleSections = sections.map((section) => ({
    ...section,
    items: section.items.filter((item) => item.label === "Dashboard" ? canAccessDashboard(user.role) : canAccessWorkspaceSection(user.role, item.label.toLowerCase())),
  })).filter((section) => section.items.length > 0);
  const initials = user.full_name.trim().split(/\s+/).map((part) => part[0]).join("").slice(0, 2).toUpperCase() || "U";
  const role = user.role.split("_").map((part) => part.charAt(0).toUpperCase() + part.slice(1)).join(" ");

  return <aside className={styles.sidebar}>
    <Link className={styles.brand} href="/">{branchName ? `${branchName} ` : ""}Dashboard</Link>
    <nav aria-label="Main navigation" className={styles.nav}>
      {visibleSections.map((section) => <div className={styles.navSection} key={section.title}>
        <p className={styles.navLabel}>{section.title}</p>
        {section.items.map((item) => {
          const href = item.label === "Dashboard" ? "/" : `/workspace/${item.label.toLowerCase()}`;
          const active = item.label === "Dashboard" ? pathname === "/" : pathname === href || pathname.startsWith(`${href}/`);
          return <Link aria-current={active ? "page" : undefined} className={`${styles.navItem} ${active ? styles.active : ""}`} href={href} key={item.label}>
            <SidebarIcon name={item.icon} /><span>{item.label}</span>
          </Link>;
        })}
      </div>)}
    </nav>
    <div className={styles.sidebarBottom}>
      {user.role === "owner" && <>
        <p className={styles.navLabel}>Settings</p>
        <Link className={`${styles.navItem} ${pathname === "/settings" ? styles.active : ""}`} href="/#settings"><SidebarIcon name="settings" /><span>Settings</span></Link>
      </>}
      <SidebarDateTime />
      <div className={styles.user}><span className={styles.avatar}>{initials}</span><span className={styles.userText}><strong>{user.full_name}</strong><small>{role}</small></span></div>
    </div>
  </aside>;
}
