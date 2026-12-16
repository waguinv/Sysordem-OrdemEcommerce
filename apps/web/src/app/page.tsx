import { redirect } from "next/navigation";

/** A raiz leva ao painel; a vitrine pública de cada loja fica em /{endereço-da-loja} (WEB-001). */
export default function Raiz() {
  redirect("/app");
}
