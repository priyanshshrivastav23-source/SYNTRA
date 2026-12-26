import { redirect } from "next/navigation";

export default function EmployeeRegisterRedirect() {
  redirect("/join?role=employee");
}
