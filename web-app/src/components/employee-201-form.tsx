"use client";

import Link from "next/link";
import { Fragment, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { Branch, createEmployeeFile, EmployeeFile, EmployeeFileFields, EmployeeRole, getEmployeeFile, listBranches, ROLE_LABELS, updateEmployeeFile } from "@/lib/employees";
import styles from "@/app/workspace/employees/new/onboarding.module.css";

const empty: EmployeeFileFields = { full_name: "", date_of_birth: "", present_address: "", permanent_address: "", mobile_number: "", email_address: "", government_id_type: "", government_id_number: "", emergency_contact_name: "", emergency_contact_relationship: "", emergency_contact_number: "", sss_number: "", philhealth_number: "", pagibig_mid_number: "", bir_tin: "", position: "", department: "", date_hired: "", employment_status: "onboarding" };
const roles = (Object.keys(ROLE_LABELS) as EmployeeRole[]).filter((role) => role !== "owner");
const sections: { title: string; keys: (keyof EmployeeFileFields)[] }[] = [
  { title: "Personal information", keys: ["full_name", "date_of_birth", "present_address", "permanent_address", "mobile_number", "email_address", "government_id_type", "government_id_number"] },
  { title: "Emergency contact", keys: ["emergency_contact_name", "emergency_contact_relationship", "emergency_contact_number"] },
  { title: "Government information", keys: ["sss_number", "philhealth_number", "pagibig_mid_number", "bir_tin"] },
  { title: "Employment information", keys: ["position", "department", "date_hired", "employment_status"] },
];
const labels: Record<keyof EmployeeFileFields, string> = { full_name: "Full legal name", date_of_birth: "Date of birth", present_address: "Present address", permanent_address: "Permanent address", mobile_number: "Mobile number", email_address: "Email address", government_id_type: "Government ID type", government_id_number: "Government ID number", emergency_contact_name: "Full name", emergency_contact_relationship: "Relationship", emergency_contact_number: "Contact number", sss_number: "SSS number", philhealth_number: "PhilHealth number", pagibig_mid_number: "Pag-IBIG MID number", bir_tin: "BIR TIN", position: "Job position", department: "Department", date_hired: "Date hired", employment_status: "Employment status" };
const required = new Set<keyof EmployeeFileFields>(["full_name", "date_of_birth", "present_address", "mobile_number", "position", "department", "date_hired"]);

function valueOf(profile: EmployeeFile["profile"], key: keyof EmployeeFileFields) { return profile[key] ?? ""; }

export default function Employee201Form({ employeeId }: { employeeId?: string }) {
  const router = useRouter();
  const [values, setValues] = useState<EmployeeFileFields>(empty);
  const [branches, setBranches] = useState<Branch[]>([]);
  const [selected, setSelected] = useState<string[]>([]);
  const [role, setRole] = useState<EmployeeRole>("cashier");
  const [pin, setPin] = useState("");
  const [posEnabled, setPosEnabled] = useState(true);
  const [files, setFiles] = useState<File[]>([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(Boolean(employeeId));
  const [step, setStep] = useState(1);
  const [sameAddress, setSameAddress] = useState(false);
  const stepTitles = ["Personal", "Contacts & IDs", "Employment", "POS & documents"];
  useEffect(() => {
    let live = true;
    Promise.all([listBranches(), employeeId ? getEmployeeFile(employeeId) : Promise.resolve(null)]).then(([branchList, employee]) => {
      if (!live) return;
      setBranches(branchList);
      if (employee) {
        setValues(Object.fromEntries(Object.keys(empty).map((key) => [key, valueOf(employee.profile, key as keyof EmployeeFileFields)])) as EmployeeFileFields);
        setSameAddress(Boolean(employee.profile.present_address && employee.profile.present_address === employee.profile.permanent_address));
        setRole(employee.role); setSelected(employee.branch_ids); setPosEnabled(employee.is_active);
      }
    }).catch((e: unknown) => setError(e instanceof Error ? e.message : "Unable to load employee form.")).finally(() => setLoading(false));
    return () => { live = false; };
  }, [employeeId]);
  const set = (key: keyof EmployeeFileFields, value: string) => {
    const upper = value.toLocaleUpperCase("en-PH");
    setValues((current) => ({ ...current, [key]: upper, ...(key === "present_address" && sameAddress ? { permanent_address: upper } : {}) }));
  };
  async function save(draft: boolean) {
    setError(""); setBusy(true);
    try {
      if (!draft && posEnabled && !/^[0-9]{6}$/.test(pin) && !employeeId) throw new Error("Enter a temporary six-digit PIN to enable POS access.");
      const normalized = { ...values, date_of_birth: values.date_of_birth || null, date_hired: values.date_hired || null };
      let id = employeeId;
      if (id) await updateEmployeeFile(id, { ...normalized, is_draft: draft });
      else {
        const result = await createEmployeeFile({ ...normalized, role, pin: posEnabled && !draft ? pin : "", branch_ids: selected, is_draft: draft, pos_access_enabled: posEnabled });
        id = result.id;
      }
      if (files.length && id) {
        const { uploadEmployeeDocument } = await import("@/lib/employees");
        for (const file of files) await uploadEmployeeDocument(id, file);
      }
      router.push(`/workspace/employees/${id}`);
    } catch (e: unknown) { setError(e instanceof Error ? e.message : "Unable to save employee file."); }
    finally { setBusy(false); }
  }
  return <main className={styles.page}>
    <header className={styles.header}><p className={styles.eyebrow}>HR · Employee 201 file</p><h1>{employeeId ? "Edit employee file" : "New employee"}</h1><p className={styles.subtitle}>Fields marked required must be completed before submission. You can save an incomplete form as a draft.</p></header>
    {loading ? <section className={styles.card} aria-busy="true">Loading employee file…</section> : <form className={`${styles.form} ${styles.wideForm}`} onSubmit={(event) => { event.preventDefault(); if (step < stepTitles.length) setStep((current) => current + 1); else void save(false); }}>
      <ol className={styles.stepper} aria-label="Employee form steps">{stepTitles.map((title, index) => <li className={index + 1 === step ? styles.currentStep : index + 1 < step ? styles.completedStep : ""} key={title}><span>{index + 1 < step ? "✓" : index + 1}</span><small>{title}</small></li>)}</ol>
      {sections.filter((_, index) => (step === 1 && index === 0) || (step === 2 && (index === 1 || index === 2)) || (step === 3 && index === 3)).map((section) => <section className={styles.formSection} key={section.title}><h2>{section.title}</h2><div className={styles.fieldGrid}>{section.keys.map((key) => <Fragment key={key}>{key === "permanent_address" ? <div className={`${styles.field} ${styles.fullWidth}`}><div className={styles.addressFieldHeader}><span className={styles.label}>{labels[key]} <span className={styles.requiredMark}>Optional</span></span><label className={styles.addressCheck}><input checked={sameAddress} type="checkbox" onChange={(event) => { const checked = event.target.checked; setSameAddress(checked); setValues((current) => ({ ...current, permanent_address: checked ? current.present_address : "" })); }} /><span>Same as present address</span></label></div><input aria-label={labels[key]} autoComplete="street-address" disabled={sameAddress} type="text" value={values[key]} onChange={(event) => set(key, event.target.value)} /></div> : <label className={`${styles.field} ${key.includes("address") ? styles.fullWidth : ""}`}><span className={styles.label}>{labels[key]} <span className={styles.requiredMark}>{required.has(key) ? "Required" : "Optional"}</span></span>{key === "employment_status" ? <select value={values[key]} onChange={(event) => set(key, event.target.value)}><option value="onboarding">Onboarding</option><option value="active">Active</option><option value="on_leave">On leave</option><option value="terminated">Terminated</option></select> : <input autoComplete={key === "full_name" ? "name" : key === "email_address" ? "email" : key === "mobile_number" ? "tel" : "off"} required={required.has(key)} type={key === "date_of_birth" || key === "date_hired" ? "date" : key === "email_address" ? "email" : "text"} inputMode={key.includes("number") || key.endsWith("_tin") ? "numeric" : undefined} value={values[key]} onChange={(event) => set(key, event.target.value)} />}</label>}</Fragment>)}</div></section>)}
      {step === 4 && !employeeId && <section className={styles.formSection}><h2>POS access (separate from the confidential 201 file)</h2><label className={styles.checkRow}><input type="checkbox" checked={posEnabled} onChange={(event) => setPosEnabled(event.target.checked)} />Enable POS sign-in after submission</label><div className={styles.fieldGrid}><label className={styles.field}><span className={styles.label}>POS role <span className={styles.requiredMark}>Required</span></span><select value={role} onChange={(event) => setRole(event.target.value as EmployeeRole)}>{roles.map((item) => <option key={item} value={item}>{ROLE_LABELS[item]}</option>)}</select></label>{posEnabled && <label className={styles.field}><span className={styles.label}>Temporary 6-digit PIN <span className={styles.requiredMark}>Required</span></span><input inputMode="numeric" maxLength={6} type="password" value={pin} onChange={(event) => setPin(event.target.value.replace(/\D/g, ""))} /></label>}</div><fieldset className={styles.branches}><legend className={styles.label}>Branch or store assignment</legend><div className={styles.branchList}>{branches.map((branch) => <label className={styles.branchOption} key={branch.id}><input type="checkbox" checked={selected.includes(branch.id)} onChange={() => setSelected((current) => current.includes(branch.id) ? current.filter((id) => id !== branch.id) : [...current, branch.id])} />{branch.name}{branch.is_main ? " (main)" : ""}</label>)}</div></fieldset></section>}
      {step === 4 && <><section className={styles.formSection}><h2>Supporting documents <span className={styles.requiredMark}>Optional · PDF, JPG, PNG · up to 5 MB each</span></h2><input aria-label="Supporting documents" type="file" accept=".pdf,.jpg,.jpeg,.png" multiple onChange={(event) => setFiles(Array.from(event.target.files ?? []))} /></section><aside className={styles.privacy}><strong>Philippine Data Privacy Act notice</strong><p>Your employer collects this information for personnel administration, employment obligations, emergency contact, and separately managed POS access. Access to this 201 file is limited to authorized HR personnel and owners. Information is kept according to the business retention schedule and applicable law. For questions or requests about your personal data, contact the business’s designated privacy contact.</p></aside></>}
      {error && <p className={styles.error} role="alert">{error}</p>}<div className={styles.formActions}><Link className={styles.cancelLink} href="/workspace/employees">Cancel</Link>{step > 1 && <button className={styles.secondaryButton} disabled={busy} type="button" onClick={() => setStep((current) => current - 1)}>Back</button>}<button disabled={busy} className={styles.draftButton} formNoValidate type="button" onClick={() => void save(true)}>Save Draft</button><button disabled={busy} type="submit">{busy ? "Saving…" : step < stepTitles.length ? "Continue" : "Submit"}</button></div>
    </form>}
  </main>;
}
