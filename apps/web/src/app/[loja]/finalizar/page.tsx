import type { Metadata } from "next";
import { notFound } from "next/navigation";

import { Finalizar } from "@/components/loja/Finalizar";
import { buscarLoja } from "@/lib/loja-servidor";

export const metadata: Metadata = { title: "Finalizar pedido", robots: { index: false } };

type Props = { params: Promise<{ loja: string }> };

/** ECO-LOJ-04: dados, entrega e pagamento; preço, frete e total vêm do servidor. */
export default async function PaginaFinalizar({ params }: Props) {
  const loja = await buscarLoja((await params).loja);
  if (!loja) notFound();
  return (
    <section className="loja__secao">
      <h1 className="loja__titulo">Finalizar pedido</h1>
      <Finalizar slug={loja.slug} nomeLoja={loja.brand.display_name} pix={loja.checkout.pix} sandbox={loja.checkout.sandbox} whatsapp={loja.whatsapp} />
    </section>
  );
}
