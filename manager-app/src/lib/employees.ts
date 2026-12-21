import { csrfToken } from "./auth";

export type EmployeeRole = "owner" | "hr" | "manager" | "cashier" | "stock_clerk";

export type Branch = {
  id: string;
  code: string;
  name: string;
  is_main: boolean;
  is_active: boolean;
};

export type Employee = {
  id: string;
  employee_number: string;
  full_name: string;
  role: EmployeeRole;
  is_active: boolean;
  must_change_pin: boolean;
  branch_ids: string[];
};

export type EmployeeCreateInput = {
  full_name: string;
  role: EmployeeRole;
  pin: string;
  branch_ids: string[];
};

type ApiError = {
  detail?: unknown;
};

function formatErrorDetail(detail: unknown): string | null {
  if (typeof detail === "string" && detail.trim()) {
    return detail;
  }

  if (Array.isArray(detail)) {
    const messages = detail
      .map((item) => {
        if (typeof item === "string") {
          return item;
        }
        if (item && typeof item === "object") {
          const record = item as Record<string, unknown>;
          for (const key of ["msg", "detail", "message"]) {
            if (typeof record[key] === "string") {
              return record[key] as string;
            }
          }
        }
        return null;
      })
      .filter((message): message is string => Boolean(message));
    return messages.length > 0 ? messages.join(" ") : null;
  }

  if (detail && typeof detail === "object") {
    const record = detail as Record<string, unknown>;
    for (const key of ["detail", "msg", "message"]) {
      if (typeof record[key] === "string") {
        return record[key] as string;
      }
    }
  }

  return null;
}

export const ROLE_LABELS: Record<EmployeeRole, string> = {
  owner: "Owner",
  hr: "HR",
  manager: "Manager",
  cashier: "Cashier",
  stock_clerk: "Stock clerk",
};

export const ROLE_PREFIXES: Record<EmployeeRole, string> = {
  owner: "OWN",
  hr: "HR",
  manager: "MGR",
  cashier: "CASH",
  stock_clerk: "STK",
};

async function readError(response: Response): Promise<string> {
  try {
    const payload = (await response.json()) as ApiError;
    return (
      formatErrorDetail(payload.detail) ??
      "Something went wrong. Please try again."
    );
  } catch {
    return "Something went wrong. Please try again.";
  }
}

function redirectToLogin(): never {
  sessionStorage.setItem(
    "post-login-path",
    window.location.pathname + window.location.search,
  );
  window.location.replace("/login");
  throw new Error("Sign-in required.");
}

export async function listBranches(): Promise<Branch[]> {
  const response = await fetch("/api/v1/branches", {
    credentials: "include",
    cache: "no-store",
  });
  if (response.status === 401) {
    redirectToLogin();
  }
  if (!response.ok) {
    throw new Error(await readError(response));
  }
  return (await response.json()) as Branch[];
}

export async function listEmployees(): Promise<Employee[]> {
  const response = await fetch("/api/v1/employees", {
    credentials: "include",
    cache: "no-store",
  });
  if (response.status === 401) {
    redirectToLogin();
  }
  if (!response.ok) {
    throw new Error(await readError(response));
  }
  return (await response.json()) as Employee[];
}

export function nextEmployeeNumberPreview(
  employees: Employee[],
  role: EmployeeRole,
): string {
  const prefix = ROLE_PREFIXES[role];
  const pattern = new RegExp(`^${prefix}-(\\d+)$`);
  let highest = 0;
  for (const employee of employees) {
    const match = pattern.exec(employee.employee_number);
    if (match) {
      highest = Math.max(highest, Number(match[1]));
    }
  }
  return `${prefix}-${String(highest + 1).padStart(4, "0")}`;
}

export async function createEmployee(
  input: EmployeeCreateInput,
): Promise<Employee> {
  const token = await csrfToken();
  const response = await fetch("/api/v1/employees/", {
    method: "POST",
    credentials: "include",
    headers: {
      "Content-Type": "application/json",
      "X-CSRFToken": token,
    },
    body: JSON.stringify(input),
  });

  if (response.status === 401) {
    redirectToLogin();
  }
  if (!response.ok) {
    throw new Error(await readError(response));
  }
  return (await response.json()) as Employee;
}
