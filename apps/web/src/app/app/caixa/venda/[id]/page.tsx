"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { type FormEvent, useCallback, useEffect, useState } from "react";

import { Erro } from "@/components/Acesso";
import { usePode, useSessao } from "@/components/Sessao";
import { api, ErroApi, mensagemDe } from "@/lib/api";
import { deApi, type Loja, moedaCentavos, nomeForma, type Venda } from "@/lib/caixa";
import { formatarDataHora } from "@/lib/formato";
import { quantidade } from "@/lib/pedidos";

/** ECO-PDV-02. Recibo não fiscal da venda do balcão, com a marca da loja; imprimir e cancelar. */
export default function Recibo() {
  const { id } = useParams<{ id: string }>();
  const sessao = useSessao();
  const podeCancelar = usePode("pedidos.cancelar");
  const [venda, setVenda] = useState<Venda | null>(null);
  const [loja, setLoja] = useState<Loja | null>(null);
  const [naoAchada, setNaoAchada] = useState(false);
  const [erro, setErro] = useState<string | null>(null);
  const [aviso, setAviso] = useState<string | null>(null);

  const carregar = useCallback(async () => {
    setErro(null);
    try {
      setVenda(await api<Venda>("GET", `/pos/sales/${encodeURIComponent(id)}`));
    } catch (e) {
      if (e instanceof ErroApi && (e.status === 404 || e.status === 422)) setNaoAchada(true);
      else setErro(mensagemDe(e));
    }
  }, [id]);

  useEffect(() => { void carregar(); }, [carregar]);
  // Marca publicada da loja (a mesma da loja virtual) para o cabeçalho do recibo.
  useEffect(() => {
    const slug = sessao.empresa?.slug;
    if (slug) api<Loja>("GET", `/storefront/${encodeURIComponent(slug)}`).then(setLoja, () => setLoja(null));
  }, [sessao.empresa?.slug]);

  const voltar = <Link className="nao-imprimir" href="/app/caixa">← Caixa</Link>;
  if (naoAchada) {
    return (
      <section className="pagina">
        {voltar}
        <div className="cartao cartao-vazio">
          <p>Venda do caixa não encontrada.</p>
          <Link className="botao" href="/app/caixa">Voltar ao caixa</Link>
        </div>
      </section>
    );
  }
  if (!venda) {
    return (
      <section className="pagina">
        {voltar}
        <Erro texto={erro} />
        {erro ? <button type="button" className="botao" onClick={() => void carregar()}>Tentar de novo</button> : <p className="muted">Carregando…</p>}
      </section>
    );
  }

  const p = venda.order;
  const marca = loja?.brand;
  const nome = marca?.display_name || loja?.name || sessao.empresa?.name || "";
  const logo = marca?.logo_light_url;

  return (
    <section className="pagina">
      <div className="nao-imprimir pagina">
        {voltar}
        <h1 className="titulo-pagina">Venda nº {p.number}</h1>
        {aviso && <p className="aviso ok" role="status">{aviso}</p>}
        <Erro texto={erro} />
        <div className="atalhos">
          <button type="button" className="botao primario" onClick={() => window.print()}>Imprimir recibo</button>
          <Link className="botao" href="/app/caixa">Nova venda</Link>
          <Link className="botao" href={`/app/pedidos/${p.id}`}>Ver o pedido</Link>
        </div>
      </div>

      <article className="recibo" style={marca ? { ["--recibo-cor" as string]: marca.primary } : undefined}>
        <header className="recibo__topo">
          {logo ? <img src={logo} alt={nome} className="recibo__logo" /> : <strong className="recibo__nome">{nome}</strong>}
          {logo && <span>{nome}</span>}
          {marca?.slogan && <span className="recibo__slogan">{marca.slogan}</span>}
        </header>
        <p className="recibo__titulo">RECIBO · NÃO É DOCUMENTO FISCAL</p>
        {venda.cancelled && <p className="recibo__cancelado">VENDA CANCELADA</p>}
        <p>
          Venda nº {p.number} · {formatarDataHora(p.created_at)}
          <br />
          Caixa nº {venda.session_number}
          {p.customer?.name ? <><br />Cliente: {p.customer.name}</> : null}
        </p>
        <table className="recibo__itens">
          <tbody>
            {p.items.map((i) => (
              <tr key={i.variant_id}>
                <td>
                  {i.product_name}{i.options ? ` · ${i.options}` : ""}
                  <br />
                  <span className="recibo__miudo">{quantidade(i.quantity)} × {moedaCentavos(deApi(i.unit_price))}</span>
                </td>
                <td className="num">{moedaCentavos(deApi(i.total))}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <dl className="recibo__totais">
          <dt>Subtotal</dt><dd className="num">{moedaCentavos(deApi(p.subtotal))}</dd>
          {p.discount && <><dt>Desconto</dt><dd className="num">− {moedaCentavos(deApi(p.discount.amount))}</dd></>}
          <dt className="recibo__total">Total</dt><dd className="num recibo__total">{moedaCentavos(deApi(p.total))}</dd>
          {venda.payments.map((f, n) => (
            <FormaRecibo key={n} forma={f} />
          ))}
          {deApi(venda.change) > 0 && <><dt>Troco</dt><dd className="num">{moedaCentavos(deApi(venda.change))}</dd></>}
        </dl>
        <p className="recibo__rodape">Obrigado pela preferência!</p>
      </article>

      {podeCancelar && !venda.cancelled && (
        <CancelarVenda
          onCancelar={async (motivo) => {
            setErro(null);
            setAviso(null);
            try {
              setVenda(await api<Venda>("POST", `/pos/sales/${p.id}/cancel`, { reason: motivo }));
              setAviso("Venda cancelada: as peças voltaram ao estoque e o valor saiu do caixa.");
              return true;
            } catch (e) {
              setErro(mensagemDe(e));
              return false;
            }
          }}
        />
      )}
    </section>
  );
}

function FormaRecibo({ forma: f }: { forma: Venda["payments"][number] }) {
  const detalhe = [
    f.installments && f.installments > 1 ? `${f.installments}x` : null,
    f.nsu ? `NSU ${f.nsu}` : null,
    f.note,
  ].filter(Boolean).join(" · ");
  return (
    <>
      <dt>
        {nomeForma(f.method)}
        {detalhe && <span className="recibo__miudo"> ({detalhe})</span>}
      </dt>
      <dd className="num">{moedaCentavos(deApi(f.method === "dinheiro" && f.received ? f.received : f.amount))}</dd>
    </>
  );
}

function CancelarVenda({ onCancelar }: { onCancelar: (motivo: string) => Promise<boolean> }) {
  const [motivo, setMotivo] = useState("");
  const [erro, setErro] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);
  async function cancelar(e: FormEvent) {
    e.preventDefault();
    if (motivo.trim().length < 3) {
      setErro("Escreva o motivo (pelo menos 3 letras).");
      return;
    }
    if (!window.confirm("Cancelar esta venda? As peças voltam ao estoque e o valor sai do caixa.")) return;
    setOcupado(true);
    setErro(null);
    await onCancelar(motivo.trim());
    setOcupado(false);
  }
  return (
    <details className="cartao nao-imprimir">
      <summary>Cancelar esta venda</summary>
      <form className="form" onSubmit={(e) => void cancelar(e)}>
        <p className="small muted">Só enquanto o caixa desta venda estiver aberto. Depois de fechado, vira devolução.</p>
        <div className="campo">
          <label htmlFor="motivo-cancelar">Motivo</label>
          <input id="motivo-cancelar" value={motivo} onChange={(e) => { setMotivo(e.target.value); setErro(null); }} maxLength={200} />
        </div>
        <Erro texto={erro} />
        <button type="submit" className="botao botao--perigo" disabled={ocupado}>Cancelar a venda</button>
      </form>
    </details>
  );
}
