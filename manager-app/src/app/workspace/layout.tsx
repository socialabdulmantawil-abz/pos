import AppSidebar from "@/components/app-sidebar";
import WorkspacePageTitle from "@/components/workspace-page-title";
import { getCurrentUser } from "@/lib/server-auth";
import styles from "../page.module.css";
import shellStyles from "./workspace-shell.module.css";
import type { ReactNode } from "react";

export default async function WorkspaceLayout({ children }: { children: ReactNode }) {
  const user = await getCurrentUser();

  return (
    <div className={styles.shell}>
      <AppSidebar user={user} />
      <main className={`${styles.main} ${shellStyles.main}`}>
        <header className={`${styles.header} ${shellStyles.header}`}>
          <div><h1><WorkspacePageTitle /></h1></div>
          <div className={styles.headerActions}>
            <div className={shellStyles.branch}><span className={styles.branchDot} />Main Branch</div>
          </div>
        </header>
        {children}
      </main>
    </div>
  );
}
