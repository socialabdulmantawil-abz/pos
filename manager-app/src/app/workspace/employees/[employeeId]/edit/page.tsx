"use client";

import { useParams } from "next/navigation";
import Employee201Form from "@/components/employee-201-form";

export default function EditEmployee201Page() {
  const { employeeId } = useParams<{ employeeId: string }>();
  return <Employee201Form employeeId={employeeId} />;
}
