import { cookies } from "next/headers";
import { redirect } from "next/navigation";

export type CurrentUser = {
  employee_number: string;
  full_name: string;
  role: string;
  must_change_pin: boolean;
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
