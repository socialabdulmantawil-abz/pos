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
  profile_status: "not_started" | "draft" | "complete";
  profile_completion: number;
  employment_status: EmploymentStatus;
};

export type EmploymentStatus = "onboarding" | "active" | "on_leave" | "terminated";

export type EmployeeFileFields = {
  full_name: string;
  date_of_birth: string;
  present_address: string;
  permanent_address: string;
  mobile_number: string;
  email_address: string;
  government_id_type: string;
  government_id_number: string;
  emergency_contact_name: string;
  emergency_contact_relationship: string;
  emergency_contact_number: string;
  sss_number: string;
  philhealth_number: string;
  pagibig_mid_number: string;
  bir_tin: string;
  position: string;
  department: string;
  date_hired: string;
  employment_status: EmploymentStatus;
};

export type EmployeeDocument = {
  id: string;
  filename: string;
  content_type: string;
  file_size: number;
  created_at: string;
};

export type EmployeeFile = Employee & {
  profile: Omit<EmployeeFileFields, "date_of_birth" | "date_hired"> & {
    date_of_birth: string | null;
    date_hired: string | null;
  };
  documents: EmployeeDocument[];
};

export type EmployeeAuditEvent = {
  action: string;
  changed_fields: string[];
  actor_name: string;
  created_at: string;
};

export type EmployeeCreateInput = {
  full_name: string;
  role: EmployeeRole;
  pin: string;
  branch_ids: string[];
};

export type EmployeeOnboardingInput = Omit<EmployeeFileFields, "date_of_birth" | "date_hired"> & {
  date_of_birth: string | null;
  date_hired: string | null;
  role: EmployeeRole;
  pin: string;
  branch_ids: string[];
  is_draft: boolean;
  pos_access_enabled: boolean;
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

async function csrfJson<T>(path: string, method: "POST" | "PUT" | "PATCH", body: unknown): Promise<T> {
  const token = await csrfToken();
  const response = await fetch(path, {
    method,
    credentials: "include",
    headers: { "Content-Type": "application/json", "X-CSRFToken": token },
    body: JSON.stringify(body),
  });
  if (response.status === 401) redirectToLogin();
  if (!response.ok) throw new Error(await readError(response));
  return (await response.json()) as T;
}

export async function createEmployeeFile(input: EmployeeOnboardingInput): Promise<EmployeeFile> {
  return csrfJson<EmployeeFile>("/api/v1/employees/onboard", "POST", input);
}

export async function getEmployeeFile(employeeId: string): Promise<EmployeeFile> {
  const response = await fetch(`/api/v1/employees/${employeeId}/201-file`, {
    credentials: "include",
    cache: "no-store",
  });
  if (response.status === 401) redirectToLogin();
  if (!response.ok) throw new Error(await readError(response));
  return (await response.json()) as EmployeeFile;
}

export async function updateEmployeeFile(
  employeeId: string,
  input: Omit<EmployeeFileFields, "date_of_birth" | "date_hired"> & { date_of_birth: string | null; date_hired: string | null; is_draft: boolean },
): Promise<EmployeeFile> {
  return csrfJson<EmployeeFile>(`/api/v1/employees/${employeeId}/201-file`, "PUT", input);
}

export async function updateEmployeePosAccess(
  employeeId: string,
  input: { role: EmployeeRole; branch_ids: string[]; enabled: boolean; pin?: string },
): Promise<Employee> {
  return csrfJson<Employee>(`/api/v1/employees/${employeeId}/pos-access`, "PATCH", input);
}

export async function listEmployeeAudit(employeeId: string): Promise<EmployeeAuditEvent[]> {
  const response = await fetch(`/api/v1/employees/${employeeId}/audit`, { credentials: "include", cache: "no-store" });
  if (response.status === 401) redirectToLogin();
  if (!response.ok) throw new Error(await readError(response));
  return (await response.json()) as EmployeeAuditEvent[];
}

export async function uploadEmployeeDocument(employeeId: string, file: File): Promise<EmployeeDocument> {
  const token = await csrfToken();
  const formData = new FormData();
  formData.append("file", file);
  const response = await fetch(`/api/v1/employees/${employeeId}/documents`, {
    method: "POST",
    credentials: "include",
    headers: { "X-CSRFToken": token },
    body: formData,
  });
  if (response.status === 401) redirectToLogin();
  if (!response.ok) throw new Error(await readError(response));
  return (await response.json()) as EmployeeDocument;
}

export async function deleteEmployeeDocument(employeeId: string, documentId: string): Promise<void> {
  const token = await csrfToken();
  const response = await fetch(`/api/v1/employees/${employeeId}/documents/${documentId}`, {
    method: "DELETE",
    credentials: "include",
    headers: { "X-CSRFToken": token },
  });
  if (response.status === 401) redirectToLogin();
  if (!response.ok) throw new Error(await readError(response));
}
