import styles from "./page.module.css";
import GlobalSearch from "@/components/global-search";
import AppSidebar from "@/components/app-sidebar";
import { getCurrentUser } from "@/lib/server-auth";
import { redirect } from "next/navigation";
import { canAccessDashboard, defaultWorkspacePath } from "@/lib/workspace-access";

export const instant = false;

type IconName =
  | "dashboard"
  | "sales"
  | "inventory"
  | "products"
  | "employees"
  | "reports"
  | "settings"
  | "bell"
  | "chevron"
  | "arrow"
  | "alert";

function Icon({ name, size = 20 }: { name: IconName; size?: number }) {
  const paths: Record<IconName, React.ReactNode> = {
    dashboard: (
      <>
        <rect x="3" y="3" width="7" height="7" rx="1" />
        <rect x="14" y="3" width="7" height="7" rx="1" />
        <rect x="3" y="14" width="7" height="7" rx="1" />
        <rect x="14" y="14" width="7" height="7" rx="1" />
      </>
    ),
    sales: (
      <>
        <path d="M3 3h2l2.2 10.2a2 2 0 0 0 2 1.6h7.7a2 2 0 0 0 2-1.6L20 7H6" />
        <circle cx="10" cy="19" r="1" />
        <circle cx="18" cy="19" r="1" />
      </>
    ),
    inventory: (
      <>
        <path d="M4 7.5 12 3l8 4.5-8 4.5-8-4.5Z" />
        <path d="m4 12 8 4.5 8-4.5M4 16.5 12 21l8-4.5" />
      </>
    ),
    products: (
      <>
        <path d="M20 13V8l-8-4-8 4v5" />
        <path d="M4 8l8 4 8-4M12 12v9" />
      </>
    ),
    employees: (
      <>
        <circle cx="9" cy="8" r="3" />
        <path d="M3 20v-2a6 6 0 0 1 12 0v2M16 5.2a3 3 0 0 1 0 5.6M18 14a5 5 0 0 1 3 4.6V20" />
      </>
    ),
    reports: (
      <>
        <path d="M4 20V10M10 20V4M16 20v-7M22 20H2" />
      </>
    ),
    settings: (
      <>
        <circle cx="12" cy="12" r="3" />
        <path d="M19.4 15a1.7 1.7 0 0 0 .3 1.9l.1.1-2.8 2.8-.1-.1a1.7 1.7 0 0 0-1.9-.3 1.7 1.7 0 0 0-1 1.6v.2h-4V21a1.7 1.7 0 0 0-1-1.6 1.7 1.7 0 0 0-1.9.3l-.1.1L4.2 17l.1-.1a1.7 1.7 0 0 0 .3-1.9A1.7 1.7 0 0 0 3 14H2.8v-4H3a1.7 1.7 0 0 0 1.6-1 1.7 1.7 0 0 0-.3-1.9L4.2 7 7 4.2l.1.1A1.7 1.7 0 0 0 9 4.6a1.7 1.7 0 0 0 1-1.6v-.2h4V3a1.7 1.7 0 0 0 1 1.6 1.7 1.7 0 0 0 1.9-.3l.1-.1L19.8 7l-.1.1a1.7 1.7 0 0 0-.3 1.9 1.7 1.7 0 0 0 1.6 1h.2v4H21a1.7 1.7 0 0 0-1.6 1Z" />
      </>
    ),
    bell: (
      <>
        <path d="M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9M10 21h4" />
      </>
    ),
    chevron: <path d="m9 18 6-6-6-6" />,
    arrow: <path d="M5 12h14M13 6l6 6-6 6" />,
    alert: (
      <>
        <path d="M10.3 3.7 2.6 17a2 2 0 0 0 1.7 3h15.4a2 2 0 0 0 1.7-3L13.7 3.7a2 2 0 0 0-3.4 0Z" />
        <path d="M12 9v4M12 17h.01" />
      </>
    ),
  };

  return (
    <svg
      aria-hidden="true"
      fill="none"
      height={size}
      viewBox="0 0 24 24"
      width={size}
    >
      <g
        stroke="currentColor"
        strokeLinecap="round"
        strokeLinejoin="round"
        strokeWidth="1.8"
      >
        {paths[name]}
      </g>
    </svg>
  );
}

const metrics = [
  {
    label: "Today's sales",
    value: "₱28,450",
    change: "+12.4%",
    detail: "vs. yesterday",
    tone: "green",
  },
  {
    label: "Transactions",
    value: "184",
    change: "+8.2%",
    detail: "vs. yesterday",
    tone: "blue",
  },
  {
    label: "Average sale",
    value: "₱154.62",
    change: "+3.7%",
    detail: "vs. yesterday",
    tone: "orange",
  },
  {
    label: "Stock alerts",
    value: "12",
    change: "4 urgent",
    detail: "needs attention",
    tone: "red",
  },
];

const chartPoints = [42, 55, 48, 67, 58, 74, 65, 82, 76, 90, 84, 96];

const activity = [
  {
    title: "Stock receipt posted",
    detail: "San Miguel Foods · 48 items",
    time: "12 min ago",
    tone: "green",
  },
  {
    title: "New sale recorded",
    detail: "Receipt #1847 · ₱1,286",
    time: "18 min ago",
    tone: "blue",
  },
  {
    title: "Stock count completed",
    detail: "Main branch · 142 products",
    time: "1 hr ago",
    tone: "orange",
  },
];

export default async function Home() {
  const user = await getCurrentUser();
  if (!canAccessDashboard(user.role)) redirect(defaultWorkspacePath(user.role));
  const roleTitle = user.role === "manager" ? "Manager Dashboard" : "Dashboard";
  return (
    <div className={styles.shell}>
      <AppSidebar user={user} />

      <main className={styles.main}>
        <header className={styles.header}>
          <div>
            <h1>{roleTitle}</h1>
          </div>
          <GlobalSearch />
          <div className={styles.headerActions}>
            <button className={styles.branchButton} type="button">
              <span className={styles.branchDot} />
              Main Branch
              <Icon name="chevron" size={16} />
            </button>
            <button aria-label="Notifications" className={styles.iconButton} type="button">
              <Icon name="bell" />
              <span className={styles.notificationDot} />
            </button>
          </div>
        </header>

        <section className={styles.metrics} aria-label="Daily overview">
          {metrics.map((metric) => (
            <article className={styles.metricCard} key={metric.label}>
              <div className={`${styles.metricIcon} ${styles[metric.tone]}`}>
                {metric.tone === "red" ? (
                  <Icon name="alert" />
                ) : (
                  <span className={styles.metricGlyph}>
                    {metric.tone === "green"
                      ? "₱"
                      : metric.tone === "blue"
                        ? "#"
                        : "×"}
                  </span>
                )}
              </div>
              <p>{metric.label}</p>
              <div className={styles.metricValueRow}>
                <strong>{metric.value}</strong>
                <span
                  className={
                    metric.tone === "red"
                      ? styles.urgent
                      : styles.positive
                  }
                >
                  {metric.change}
                </span>
              </div>
              <small>{metric.detail}</small>
            </article>
          ))}
        </section>

        <section className={styles.contentGrid}>
          <article className={styles.panel} id="sales-overview">
            <div className={styles.panelHeader}>
              <div>
                <p className={styles.panelEyebrow}>Performance</p>
                <h2>Sales overview</h2>
              </div>
              <button className={styles.periodButton} type="button">
                This week
                <Icon name="chevron" size={15} />
              </button>
            </div>
            <div className={styles.salesSummary}>
              <strong>₱182,740</strong>
              <span>+18.2% from last week</span>
            </div>
            <div className={styles.chart} aria-label="Weekly sales chart">
              <div className={styles.chartGrid} />
              <div className={styles.chartBars}>
                {chartPoints.map((point, index) => (
                  <span
                    className={index === chartPoints.length - 1 ? styles.currentBar : ""}
                    key={`${point}-${index}`}
                    style={{ height: `${point}%` }}
                  />
                ))}
              </div>
              <div className={styles.chartLabels}>
                <span>Mon</span>
                <span>Tue</span>
                <span>Wed</span>
                <span>Thu</span>
                <span>Fri</span>
                <span>Sat</span>
                <span>Sun</span>
              </div>
            </div>
          </article>

          <article className={styles.panel} id="stock-alerts">
            <div className={styles.panelHeader}>
              <div>
                <p className={styles.panelEyebrow}>Inventory</p>
                <h2>Stock alerts</h2>
              </div>
              <a className={styles.textLink} href="#inventory">
                View all <Icon name="arrow" size={15} />
              </a>
            </div>
            <div className={styles.alertList}>
              <div className={styles.alertItem}>
                <span className={styles.alertIcon}>
                  <Icon name="alert" size={18} />
                </span>
                <div>
                  <strong>Lucky Me Pancit Canton</strong>
                  <small>Only 3 pcs remaining</small>
                </div>
                <span className={styles.urgentTag}>Urgent</span>
              </div>
              <div className={styles.alertItem}>
                <span className={styles.alertIcon}>
                  <Icon name="alert" size={18} />
                </span>
                <div>
                  <strong>Alaska Evaporated Milk</strong>
                  <small>Only 5 pcs remaining</small>
                </div>
                <span className={styles.urgentTag}>Urgent</span>
              </div>
              <div className={styles.alertItem}>
                <span className={`${styles.alertIcon} ${styles.warningIcon}`}>
                  <Icon name="alert" size={18} />
                </span>
                <div>
                  <strong>Silver Swan Soy Sauce</strong>
                  <small>Only 8 pcs remaining</small>
                </div>
                <span className={styles.warningTag}>Low</span>
              </div>
            </div>
          </article>
        </section>

        <section className={styles.bottomGrid}>
          <article className={styles.panel}>
            <div className={styles.panelHeader}>
              <div>
                <p className={styles.panelEyebrow}>Live updates</p>
                <h2>Recent activity</h2>
              </div>
              <a className={styles.textLink} href="#reports">
                See report <Icon name="arrow" size={15} />
              </a>
            </div>
            <div className={styles.activityList}>
              {activity.map((item) => (
                <div className={styles.activityItem} key={item.title}>
                  <span className={`${styles.activityDot} ${styles[item.tone]}`} />
                  <div>
                    <strong>{item.title}</strong>
                    <small>{item.detail}</small>
                  </div>
                  <time>{item.time}</time>
                </div>
              ))}
            </div>
          </article>

          <article className={`${styles.panel} ${styles.quickActions}`}>
            <div>
              <p className={styles.panelEyebrow}>Shortcuts</p>
              <h2>Quick actions</h2>
            </div>
            <div className={styles.actionGrid}>
              <button type="button">
                <span><Icon name="inventory" /></span>
                Add stock
              </button>
              <button type="button">
                <span><Icon name="products" /></span>
                Add product
              </button>
              <button type="button">
                <span><Icon name="reports" /></span>
                Run report
              </button>
            </div>
          </article>
        </section>
      </main>
    </div>
  );
}
