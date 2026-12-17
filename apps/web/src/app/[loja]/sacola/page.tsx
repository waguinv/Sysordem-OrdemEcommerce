import type { Metadata } from "next";
import { notFound } from "next/navigation";

import { Sacola } from "@/components/loja/Sacola";
import { buscarLoja } from "@/lib/loja-servidor";

type Props = { params: Promise<{ loja: string }> };

export const metadata: Metadata = { title: "Sacola", robots: { index: false } };

/** Sacola da loja (ECO-LOJ-03). O conteúdo fica no aparelho e é conferido no servidor. */
export default async function PaginaSacola({ params }: Props) {
  const loja = await buscarLoja((await params).loja);
  if (!loja) notFound();
  return (
    <>
      <h1 className="vitrine__titulo">Sua sacola</h1>
      <Sacola slug={loja.slug} />
    </>
  );
}
