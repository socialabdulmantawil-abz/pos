"use client";

import Link from "next/link";
import { FormEvent, useEffect, useMemo, useState } from "react";
import {
  Branch,
  createEmployee,
  Employee,
  EmployeeRole,
  listBranches,
  listEmployees,
  nextEmployeeNumberPreview,
  ROLE_LABELS,
} from "@/lib/employees";
import styles from "./onboarding.module.css";

// Owners are provisioned by the owner account, not through HR onboarding.
const ROLE_OPTIONS = (Object.keys(ROLE_LABELS) as EmployeeRole[]).filter(
  (role) => role !== "owner",
);

export default function EmployeeOnboardingPage() {
  const [branches, setBranches] = useState<Branch[]>([]);
  const [employees, setEmployees] = useState<Employee[]>([]);
  const [fullName, setFullName] = useState("");
  const [role, setRole] = useState<EmployeeRole>("cashier");
  const [pin, setPin] = useState("");
  const [selectedBranches, setSelectedBranches] = useState<string[]>([]);
  const [created, setCreated] = useState<Employee | null>(null);
  const [error, setError] = useState("");
  const [isLoading, setIsLoading] = useState(true);
  const [isSubmitting, setIsSubmitting] = useState(false);

  useEffect(() => {
    let active = true;
    Promise.all([listBranches(), listEmployees()])
      .then(([branchList, employeeList]) => {
        if (!active) {
          return;
        }
        setBranches(branchList);
        setEmployees(employeeList);
      })
      .catch((loadError: unknown) => {
        if (!active) {
          return;
        }
        if (
          loadError instanceof Error &&
          loadError.message === "Sign-in required."
        ) {
          return;
        }
        setError(
          loadError instanceof Error
            ? loadError.message
            : "Unable to load onboarding data.",
        );
      })
      .finally(() => {
        if (active) {
          setIsLoading(false);
        }
      });
    return () => {
      active = false;
    };
  }, []);

  const employeeNumberPreview = useMemo(
    () => nextEmployeeNumberPreview(employees, role),
    [employees, role],
  );

  function toggleBranch(branchId: string) {
    setSelectedBranches((current) =>
      current.includes(branchId)
        ? current.filter((id) => id !== branchId)
        : [...current, branchId],
    );
  }

  function resetForm() {
    setCreated(null);
    setFullName("");
    setPin("");
    setSelectedBranches([]);
    setError("");
  }

  async function refreshEmployees() {
    try {
      setEmployees(await listEmployees());
    } catch {
      // The preview simply falls back to the last known list.
    }
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");

    if (!/^[0-9]{6}$/.test(pin)) {
      setError("PIN must contain exactly 6 digits.");
      return;
    }

    setIsSubmitting(true);
    try {
      const employee = await createEmployee({
        full_name: fullName.trim(),
        role,
        pin,
        branch_ids: selectedBranches,
      });
      setCreated(employee);
      void refreshEmployees();
    } catch (createError) {
      setError(
        createError instanceof Error
          ? createError.message
          : "Unable to onboard employee. Please try again.",
      );
    } finally {
      setIsSubmitting(false);
    }
  }

  return (
    <main className={styles.page}>
      <header className={styles.header}>
        <div>
          <Link className={styles.backLink} href="/workspace/employees">
            ← Employees
          </Link>
          <p className={styles.eyebrow}>HR onboarding · Form 201</p>
          <h1>New employee signup</h1>
          <p className={styles.subtitle}>
            Register a newly joined employee. The employee number is generated
            from the position abbreviation and is used to sign in.
          </p>
        </div>
      </header>

      {created ? (
        <section className={styles.successCard}>
          <p className={styles.successEyebrow}>Employee onboarded</p>
          <h2>{created.full_name}</h2>
          <dl className={styles.summary}>
            <div>
              <dt>Employee number</dt>
              <dd>{created.employee_number}</dd>
            </div>
            <div>
              <dt>Position</dt>
              <dd>{ROLE_LABELS[created.role]}</dd>
            </div>
            <div>
              <dt>Status</dt>
              <dd>{created.is_active ? "Active" : "Inactive"}</dd>
            </div>
          </dl>
          <p className={styles.hint}>
            Share the temporary PIN with the employee. They will be asked to
            set a new PIN on first sign-in.
          </p>
          <div className={styles.successActions}>
            <button type="button" onClick={resetForm}>
              Onboard another employee
            </button>
            <Link className={styles.secondaryLink} href="/workspace/employees">
              Back to employee list
            </Link>
          </div>
        </section>
      ) : (
        <section className={styles.card}>
          {isLoading ? (
            <p className={styles.loading}>Loading onboarding form…</p>
          ) : (
            <form className={styles.form} onSubmit={handleSubmit}>
              <div className={styles.field}>
                <span className={styles.label}>Employee number</span>
                <output className={styles.numberPreview}>
                  {employeeNumberPreview}
                </output>
                <small className={styles.hint}>
                  Assigned automatically from the selected position.
                </small>
              </div>

              <label className={styles.field}>
                <span className={styles.label}>Full name</span>
                <input
                  autoComplete="name"
                  onChange={(event) => setFullName(event.target.value)}
                  placeholder="e.g. Juan Dela Cruz"
                  required
                  value={fullName}
                />
              </label>

              <label className={styles.field}>
                <span className={styles.label}>Position</span>
                <select
                  onChange={(event) =>
                    setRole(event.target.value as EmployeeRole)
                  }
                  value={role}
                >
                  {ROLE_OPTIONS.map((option) => (
                    <option key={option} value={option}>
                      {ROLE_LABELS[option]}
                    </option>
                  ))}
                </select>
              </label>

              <label className={styles.field}>
                <span className={styles.label}>Temporary 6-digit PIN</span>
                <input
                  autoComplete="new-password"
                  inputMode="numeric"
                  maxLength={6}
                  minLength={6}
                  onChange={(event) =>
                    setPin(event.target.value.replace(/\D/g, ""))
                  }
                  pattern="[0-9]{6}"
                  placeholder="••••••"
                  required
                  type="password"
                  value={pin}
                />
              </label>

              <fieldset className={styles.branches}>
                <legend className={styles.label}>Branch assignment</legend>
                {branches.length === 0 ? (
                  <p className={styles.hint}>No branches available yet.</p>
                ) : (
                  <div className={styles.branchList}>
                    {branches.map((branch) => (
                      <label className={styles.branchOption} key={branch.id}>
                        <input
                          checked={selectedBranches.includes(branch.id)}
                          onChange={() => toggleBranch(branch.id)}
                          type="checkbox"
                        />
                        <span>
                          {branch.name}
                          {branch.is_main ? " (main)" : ""}
                        </span>
                      </label>
                    ))}
                  </div>
                )}
              </fieldset>

              {error && <p className={styles.error}>{error}</p>}

              <button disabled={isSubmitting} type="submit">
                {isSubmitting ? "Creating employee…" : "Create employee"}
              </button>
            </form>
          )}
        </section>
      )}
    </main>
  );
}
