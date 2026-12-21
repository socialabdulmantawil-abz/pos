import AppSidebar from "@/components/app-sidebar";
import { getCurrentBranchName, getCurrentUser } from "@/lib/server-auth";
import styles from "../page.module.css";
import shellStyles from "./workspace-shell.module.css";
import { Suspense, type ReactNode } from "react";

async function WorkspaceFrame({ children }: { children: ReactNode }) {
  const user = await getCurrentUser();
  const branchName = await getCurrentBranchName();

  return (
    <div className={styles.shell}>
      <AppSidebar user={user} branchName={branchName} />
      <main className={`${styles.main} ${shellStyles.main}`}>
        {children}
      </main>
    </div>
  );
}

function WorkspaceShellSkeleton() {
  return (
    <div aria-busy="true" className={styles.shell}>
      <aside aria-hidden="true" className={`${styles.sidebar} ${shellStyles.skeletonSidebar}`}>
        <span className={shellStyles.skeletonBrand} />
        <span className={shellStyles.skeletonNavHeading} />
        {Array.from({ length: 6 }, (_, index) => <span className={shellStyles.skeletonNavItem} key={index} />)}
      </aside>
      <main className={`${styles.main} ${shellStyles.main}`}>
        <div aria-hidden="true" className={shellStyles.skeletonTable}>
          <span className={shellStyles.skeletonTableHeading} />
          {Array.from({ length: 6 }, (_, index) => <span className={shellStyles.skeletonTableRow} key={index} />)}
        </div>
        <span className={shellStyles.visuallyHidden}>Loading workspace…</span>
      </main>
    </div>
  );
}

export default function WorkspaceLayout({ children }: { children: ReactNode }) {
  return (
    <Suspense fallback={<WorkspaceShellSkeleton />}>
      <WorkspaceFrame>{children}</WorkspaceFrame>
    </Suspense>
  );
}
