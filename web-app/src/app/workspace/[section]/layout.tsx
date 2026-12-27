import { notFound } from "next/navigation";
import { Suspense, type ReactNode } from "react";
import { getCurrentUser } from "@/lib/server-auth";
import { canAccessWorkspaceSection } from "@/lib/workspace-access";
import styles from "./workspace.module.css";

function WorkspaceTableSkeleton() {
  const columns = Array.from({ length: 5 }, (_, index) => index);
  return (
    <div aria-label="Loading workspace table" aria-live="polite" role="status">
      <section aria-hidden="true" className={`${styles.tableCard} ${styles.skeletonFallback}`}>
        <div className={styles.skeletonHeading}>
          <span className={`${styles.skeletonBlock} ${styles.skeletonTitle}`} />
          <span className={`${styles.skeletonBlock} ${styles.skeletonSearch}`} />
          <span className={`${styles.skeletonBlock} ${styles.skeletonCount}`} />
        </div>
        <div className={styles.skeletonTable}>
          {Array.from({ length: 7 }, (_, row) => <div className={styles.skeletonRow} key={row} style={{ gridTemplateColumns: `repeat(${columns.length}, minmax(70px, 1fr))` }}>{columns.map((column) => <span className={styles.skeletonBlock} key={column} />)}</div>)}
        </div>
      </section>
      <span className={styles.visuallyHidden}>Loading records…</span>
    </div>
  );
}

async function AuthorizedWorkspaceSection({
  children,
  params,
}: { children: ReactNode; params: Promise<{ section: string }> }) {
  const [{ section }, user] = await Promise.all([params, getCurrentUser()]);

  if (!canAccessWorkspaceSection(user.role, section)) {
    notFound();
  }

  return children;
}

export default function WorkspaceSectionLayout(props: {
  children: ReactNode;
  params: Promise<{ section: string }>;
}) {
  return (
    <Suspense fallback={<WorkspaceTableSkeleton />}>
      <AuthorizedWorkspaceSection {...props} />
    </Suspense>
  );
}
