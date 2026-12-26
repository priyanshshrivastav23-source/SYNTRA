import { redirect } from "next/navigation";

export default function ManagerRegisterRedirect() {
  redirect("/join?role=manager");
}
