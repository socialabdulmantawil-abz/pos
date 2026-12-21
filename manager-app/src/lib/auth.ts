export type LoginResponse = {
  employee_number: string;
  full_name: string;
  role: string;
  must_change_pin: boolean;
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

export async function csrfToken(): Promise<string> {
  const response = await fetch("/api/v1/auth/csrf", {
    credentials: "include",
  });

  if (!response.ok) {
    throw new Error(await readError(response));
  }

  const payload = (await response.json()) as { csrf_token: string };
  return payload.csrf_token;
}

export async function login(
  employeeNumber: string,
  pin: string,
): Promise<LoginResponse> {
  const token = await csrfToken();
  const response = await fetch("/api/v1/auth/login", {
    method: "POST",
    credentials: "include",
    headers: {
      "Content-Type": "application/json",
      "X-CSRFToken": token,
    },
    body: JSON.stringify({
      employee_number: employeeNumber,
      pin,
    }),
  });

  if (!response.ok) {
    throw new Error(await readError(response));
  }

  return (await response.json()) as LoginResponse;
}

export async function changePin(
  currentPin: string,
  newPin: string,
): Promise<void> {
  const token = await csrfToken();
  const response = await fetch("/api/v1/auth/change-pin", {
    method: "POST",
    credentials: "include",
    headers: {
      "Content-Type": "application/json",
      "X-CSRFToken": token,
    },
    body: JSON.stringify({
      current_pin: currentPin,
      new_pin: newPin,
    }),
  });

  if (!response.ok) {
    throw new Error(await readError(response));
  }
}
