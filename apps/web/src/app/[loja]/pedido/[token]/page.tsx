import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";

import { PagarPix } from "@/components/loja/PagarPix";
import { formatarCep, formatarFone, linkWhatsApp, mensagemDoPedido, reais, situacaoDoPedido } from "@/lib/loja";
import { buscarLoja, buscarPedido } from "@/lib/loja-servidor";

type Props = { params: Promise<{ loja: string; token: string }> };

// O código do pedido está no endereço: nada de indexar nem de repassar o endereço a outros sites.
export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const { loja, token } = await params;
  const pedido = await buscarPedido(loja, token);
  return {
    title: pedido ? `Pedido nº ${pedido.number}` : "Pedido não encontrado",
    robots: { index: false, follow: false },
    referrer: "no-referrer",
  };
}

const QUANDO = new Intl.DateTimeFormat("pt-BR", { dateStyle: "short", timeStyle: "short", timeZone: "America/Sao_Paulo" });

/** ECO-LOJ-05: a página do pedido, aberta pelo código secreto do link. */
export default async function PaginaPedido({ params }: Props) {
  const { loja: slug, token } = await params;
  const [loja, pedido] = await Promise.all([buscarLoja(slug), buscarPedido(slug, token)]);
  if (!loja || !pedido) notFound();
  const base = `/${loja.slug}`;
  const aguardando = pedido.status === "aguardando_pagamento";
  const zap = pedido.whatsapp ? linkWhatsApp(pedido.whatsapp, mensagemDoPedido(loja.brand.display_name, pedido.number)) : null;
  const end = pedido.delivery.address;
  return (
    <section className="loja__secao pedido">
      <div className="pedido__topo">
        <h1 className="loja__titulo">Pedido nº {pedido.number}</h1>
        <span className={`pedido__situacao pedido__situacao--${pedido.status}`}>{situacaoDoPedido(pedido.status)}</span>
      </div>
      <p className="pedido__quando">Feito em {QUANDO.format(new Date(pedido.created_at))}</p>

      {aguardando ? (
        <div className="pedido__pagar">
          <h2>Pagamento</h2>
          {pedido.expires_at ? (
            <p>
              Pague até <strong>{QUANDO.format(new Date(pedido.expires_at))}</strong>. Depois disso, o pedido é cancelado e os produtos voltam para a loja.
            </p>
          ) : null}
          {pedido.pix_available ? <PagarPix slug={loja.slug} token={token} /> : null}
          {zap ? (
            <a className={`loja__botao${pedido.pix_available ? " loja__botao--contorno" : ""}`} href={zap} target="_blank" rel="noopener noreferrer">
              {pedido.pix_available ? "Prefiro combinar pelo WhatsApp" : "Combinar o pagamento pelo WhatsApp"}
            </a>
          ) : pedido.pix_available ? null : (
            <p>A loja vai chamar você no WhatsApp {formatarFone(pedido.customer.whatsapp)} para combinar o pagamento.</p>
          )}
        </div>
      ) : pedido.status === "cancelado" ? (
        <p className="pedido__aviso">Este pedido foi cancelado. {zap ? "Em caso de dúvida, fale com a loja." : ""}</p>
      ) : (
        <p className="pedido__aviso pedido__aviso--ok" role="status">
          Pagamento confirmado. A loja já está cuidando do seu pedido.
        </p>
      )}

      <h2 className="pedido__subtitulo">Itens</h2>
      <ul className="pedido__itens">
        {pedido.items.map((i, n) => (
          <li key={n}>
            <span>
              {i.quantity}× {i.product_name}
              {i.options.length > 0 ? <small>{i.options.map((o) => `${o.attribute}: ${o.value}`).join(" · ")}</small> : null}
            </span>
            <span>{reais(i.total)}</span>
          </li>
        ))}
      </ul>
      <div className="finalizar__resumo">
        <p>
          <span>Produtos</span>
          <span>{reais(pedido.subtotal)}</span>
        </p>
        <p>
          <span>Entrega</span>
          <span>{Number(pedido.shipping_amount) === 0 ? "Grátis" : reais(pedido.shipping_amount)}</span>
        </p>
        <p className="finalizar__total">
          <span>Total</span>
          <strong>{reais(pedido.total)}</strong>
        </p>
      </div>

      <h2 className="pedido__subtitulo">Entrega</h2>
      <p>
        {pedido.delivery.label ?? (pedido.delivery.method === "retirada" ? "Retirar na loja" : "Entrega")}
        {end ? (
          <>
            <br />
            {end.street}, {end.number}
            {end.complement ? ` – ${end.complement}` : ""} · {end.district} · {end.city}/{end.state} · CEP {formatarCep(end.zip_code)}
          </>
        ) : null}
      </p>
      <h2 className="pedido__subtitulo">Seus dados</h2>
      <p>
        {pedido.customer.name} · {formatarFone(pedido.customer.whatsapp)}
        {pedido.customer.email ? ` · ${pedido.customer.email}` : ""}
      </p>
      {pedido.notes ? <p>Observação: {pedido.notes}</p> : null}

      <p className="pedido__guarde">Guarde o endereço desta página: é por ele que você acompanha o pedido.</p>
      <Link href={base} className="loja__link">
        Voltar para a loja
      </Link>
    </section>
  );
}
