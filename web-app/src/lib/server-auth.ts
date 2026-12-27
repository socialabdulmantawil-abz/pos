import { cookies } from "next/headers";
import { redirect } from "next/navigation";

export type CurrentUser = {
  employee_number: string;
  full_name: string;
  role: string;
  must_change_pin: boolean;
};

type BranchSummary = {
  name: string;
  is_main: boolean;
};

export async function getCurrentUser(): Promise<CurrentUser> {
  const cookieStore = await cookies();
  const cookieHeader = cookieStore.toString();

  if (!cookieHeader) {
    redirect("/login");
  }

  const backendUrl = process.env.BACKEND_URL ?? "http://127.0.0.1:8000";

  let response: Response;
  try {
    response = await fetch(`${backendUrl}/api/v1/auth/me`, {
      headers: { Cookie: cookieHeader },
      cache: "no-store",
    });
  } catch {
    redirect("/login");
  }

  if (!response.ok) {
    redirect("/login");
  }

  return (await response.json()) as CurrentUser;
}

export async function getCurrentBranchName(): Promise<string | null> {
  const cookieStore = await cookies();
  const cookieHeader = cookieStore.toString();
  if (!cookieHeader) return null;

  const backendUrl = process.env.BACKEND_URL ?? "http://127.0.0.1:8000";
  try {
    const response = await fetch(`${backendUrl}/api/v1/branches`, {
      headers: { Cookie: cookieHeader },
      cache: "no-store",
    });
    if (!response.ok) return null;
    const branches = (await response.json()) as BranchSummary[];
    return branches.find((branch) => branch.is_main)?.name ?? branches[0]?.name ?? null;
  } catch {
    return null;
  }
}
