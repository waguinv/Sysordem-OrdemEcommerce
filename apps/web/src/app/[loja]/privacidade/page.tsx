import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";

import { formatarFone } from "@/lib/loja";
import { buscarLoja } from "@/lib/loja-servidor";

export const metadata: Metadata = { title: "Política de privacidade" };

type Props = { params: Promise<{ loja: string }> };

/** ECO-LOJ-06: política de privacidade da loja. RASCUNHO até a revisão por um profissional (ADR-0045). */
export default async function PrivacidadeLoja({ params }: Props) {
  const loja = await buscarLoja((await params).loja);
  if (!loja) notFound();
  const nome = loja.brand.display_name;
  const contato = loja.whatsapp ? `pelo WhatsApp ${formatarFone(loja.whatsapp)}` : "pelos canais de atendimento da loja";
  return (
    <article className="loja__secao texto-legal">
      <p className="texto-legal__rascunho" role="note">
        Rascunho em revisão jurídica. O texto final pode mudar.
      </p>
      <h1 className="loja__titulo">Política de privacidade</h1>
      <p>
        Esta loja virtual é de <strong>{nome}</strong>, responsável pelos seus dados pessoais (controladora, pela Lei Geral de Proteção de Dados, LGPD). A loja funciona
        na plataforma Ordem+, da SysOrdem Soluções Digitais, que trata os dados em nome da loja (operadora).
      </p>
      <h2>Quais dados usamos</h2>
      <ul>
        <li>Para fazer o pedido: nome, WhatsApp, endereço de entrega e, se você informar, e-mail e CPF.</li>
        <li>Para pagar com Pix: o e-mail é enviado ao provedor de pagamento (Mercado Pago), que gera a cobrança.</li>
        <li>Para entregar por transportadora: o CEP e o endereço são enviados à empresa de frete escolhida.</li>
        <li>Para proteger a loja contra abuso: o endereço de internet (IP) é usado por alguns minutos para limitar tentativas.</li>
      </ul>
      <h2>Para que usamos</h2>
      <p>Só para separar, cobrar, entregar e falar com você sobre o seu pedido, e para cumprir obrigações legais (como as fiscais). Não vendemos seus dados.</p>
      <h2>No seu aparelho</h2>
      <p>A sacola e o link dos seus últimos pedidos ficam guardados no seu navegador. Não usamos cookies de propaganda nem de rastreamento.</p>
      <h2>Por quanto tempo</h2>
      <p>Os dados do pedido ficam guardados pelo tempo que a lei exige para registros de venda. Depois disso, são apagados ou anonimizados.</p>
      <h2>Seus direitos</h2>
      <p>
        Você pode pedir para ver, corrigir ou apagar seus dados, ou saber com quem foram compartilhados. Fale com {nome} {contato}.
      </p>
      <Link href={`/${loja.slug}`} className="loja__link">
        Voltar para a loja
      </Link>
    </article>
  );
}
