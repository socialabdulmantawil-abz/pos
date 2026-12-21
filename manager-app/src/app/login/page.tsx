"use client";

import { FormEvent, useState } from "react";
import { useRouter } from "next/navigation";
import { changePin, login, LoginResponse } from "@/lib/auth";
import styles from "./login.module.css";

type Step = "login" | "change-pin";

export default function LoginPage() {
  const router = useRouter();
  const [step, setStep] = useState<Step>("login");
  const [session, setSession] = useState<LoginResponse | null>(null);
  const [employeeNumber, setEmployeeNumber] = useState("");
  const [pin, setPin] = useState("");
  const [currentPin, setCurrentPin] = useState("");
  const [newPin, setNewPin] = useState("");
  const [confirmPin, setConfirmPin] = useState("");
  const [error, setError] = useState("");
  const [isSubmitting, setIsSubmitting] = useState(false);

  async function handleLogin(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    setIsSubmitting(true);

    try {
      const result = await login(employeeNumber, pin);
      setSession(result);
      sessionStorage.setItem("manager-session", JSON.stringify(result));

      if (result.must_change_pin) {
        setStep("change-pin");
        setCurrentPin(pin);
      } else {
        const destination =
          sessionStorage.getItem("post-login-path") ?? "/";
        sessionStorage.removeItem("post-login-path");
        router.push(destination);
      }
    } catch (loginError) {
      setError(
        loginError instanceof Error
          ? loginError.message
          : "Unable to sign in. Please try again.",
      );
    } finally {
      setIsSubmitting(false);
    }
  }

  async function handlePinChange(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");

    if (newPin !== confirmPin) {
      setError("The new PINs do not match.");
      return;
    }

    setIsSubmitting(true);
    try {
      await changePin(currentPin, newPin);
      if (session) {
        sessionStorage.setItem(
          "manager-session",
          JSON.stringify({ ...session, must_change_pin: false }),
        );
      }
      const destination =
        sessionStorage.getItem("post-login-path") ?? "/";
      sessionStorage.removeItem("post-login-path");
      router.push(destination);
    } catch (pinError) {
      setError(
        pinError instanceof Error
          ? pinError.message
          : "Unable to change PIN. Please try again.",
      );
    } finally {
      setIsSubmitting(false);
    }
  }

  return (
    <main className={styles.page}>
      <section className={styles.brandPanel}>
        <div className={styles.brand}>
          <span className={styles.brandMark}>P</span>
          <span>POS Manager</span>
        </div>
        <div className={styles.brandCopy}>
          <p>Store operations, simplified.</p>
          <h1>Keep your branch moving.</h1>
          <span>
            Monitor sales, inventory, and store activity from one secure
            workspace.
          </span>
        </div>
        <div className={styles.brandFooter}>
          <span>Secure manager access</span>
          <span>•</span>
          <span>Branch-aware</span>
        </div>
      </section>

      <section className={styles.formPanel}>
        <div className={styles.formCard}>
          {step === "login" ? (
            <>
              <p className={styles.eyebrow}>Manager workspace</p>
              <h2>Welcome back</h2>
              <p className={styles.subtitle}>
                Sign in with your employee credentials.
              </p>

              <form className={styles.form} onSubmit={handleLogin}>
                <label>
                  Employee number
                  <input
                    autoComplete="username"
                    onChange={(event) => setEmployeeNumber(event.target.value)}
                    placeholder="e.g. MGR-0001"
                    required
                    value={employeeNumber}
                  />
                </label>
                <label>
                  6-digit PIN
                  <input
                    autoComplete="current-password"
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

                {error && <p className={styles.error}>{error}</p>}

                <button disabled={isSubmitting} type="submit">
                  {isSubmitting ? "Signing in…" : "Sign in"}
                </button>
              </form>
            </>
          ) : (
            <>
              <p className={styles.eyebrow}>First sign-in</p>
              <h2>Set a new PIN</h2>
              <p className={styles.subtitle}>
                For security, replace the temporary PIN before continuing.
              </p>

              <form className={styles.form} onSubmit={handlePinChange}>
                <label>
                  Current PIN
                  <input
                    autoComplete="current-password"
                    inputMode="numeric"
                    maxLength={6}
                    minLength={6}
                    onChange={(event) =>
                      setCurrentPin(event.target.value.replace(/\D/g, ""))
                    }
                    pattern="[0-9]{6}"
                    required
                    type="password"
                    value={currentPin}
                  />
                </label>
                <label>
                  New 6-digit PIN
                  <input
                    autoComplete="new-password"
                    inputMode="numeric"
                    maxLength={6}
                    minLength={6}
                    onChange={(event) =>
                      setNewPin(event.target.value.replace(/\D/g, ""))
                    }
                    pattern="[0-9]{6}"
                    required
                    type="password"
                    value={newPin}
                  />
                </label>
                <label>
                  Confirm new PIN
                  <input
                    autoComplete="new-password"
                    inputMode="numeric"
                    maxLength={6}
                    minLength={6}
                    onChange={(event) =>
                      setConfirmPin(event.target.value.replace(/\D/g, ""))
                    }
                    pattern="[0-9]{6}"
                    required
                    type="password"
                    value={confirmPin}
                  />
                </label>

                {error && <p className={styles.error}>{error}</p>}

                <button disabled={isSubmitting} type="submit">
                  {isSubmitting ? "Updating…" : "Set PIN and continue"}
                </button>
              </form>
            </>
          )}
        </div>
      </section>
    </main>
  );
}
