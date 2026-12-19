"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";

import { Erro } from "@/components/Acesso";
import { usePode } from "@/components/Sessao";
import { api, ErroApi, mensagemDe } from "@/lib/api";
import { deApi, type DetalheCaixa, moedaCentavos, nomeForma, nomeMovimentoCaixa, textoDiferenca } from "@/lib/caixa";
import { formatarDataHora } from "@/lib/formato";

/** ECO-PDV-06. Resumo de um caixa: troco, vendas por forma, sangrias, suprimentos, esperado, contado e movimentos. */
export default function ResumoCaixaPagina() {
  const { id } = useParams<{ id: string }>();
  const pode = usePode("caixa.conferir");
  const [caixa, setCaixa] = useState<DetalheCaixa | null>(null);
  const [naoAchado, setNaoAchado] = useState(false);
  const [erro, setErro] = useState<string | null>(null);

  const carregar = useCallback(async () => {
    setErro(null);
    try {
      setCaixa(await api<DetalheCaixa>("GET", `/pos/sessions/${encodeURIComponent(id)}`));
    } catch (e) {
      if (e instanceof ErroApi && (e.status === 404 || e.status === 422)) setNaoAchado(true);
      else setErro(mensagemDe(e));
    }
  }, [id]);

  useEffect(() => { if (pode) void carregar(); }, [carregar, pode]);

  const voltar = <Link href="/app/caixa/historico">← Caixas anteriores</Link>;
  if (!pode) {
    return (
      <section className="pagina">
        {voltar}
        <div className="cartao"><p>Só o dono ou um administrador confere os caixas.</p></div>
      </section>
    );
  }
  if (naoAchado) {
    return (
      <section className="pagina">
        {voltar}
        <div className="cartao"><p>Caixa não encontrado.</p></div>
      </section>
    );
  }
  if (!caixa) {
    return (
      <section className="pagina">
        {voltar}
        <Erro texto={erro} />
        {erro ? <button type="button" className="botao" onClick={() => void carregar()}>Tentar de novo</button> : <p className="muted">Carregando…</p>}
      </section>
    );
  }

  const r = (v: string | null) => (v === null ? "—" : moedaCentavos(deApi(v)));
  const dif = textoDiferenca(caixa.difference);
  return (
    <section className="pagina">
      {voltar}
      <div className="pagina__topo">
        <h1 className="titulo-pagina">Caixa nº {caixa.number}</h1>
        <span className={`etiqueta ${caixa.status === "aberto" ? "etiqueta--ok" : ""}`}>{caixa.status === "aberto" ? "Aberto" : "Fechado"}</span>
      </div>
      <p className="small muted">
        Aberto em {formatarDataHora(caixa.opened_at)}
        {caixa.closed_at && ` · fechado em ${formatarDataHora(caixa.closed_at)}`} · {caixa.sale_count}{" "}
        {caixa.sale_count === 1 ? "venda" : "vendas"}
        {caixa.close_note && ` · ${caixa.close_note}`}
      </p>
      {dif && <p className={deApi(caixa.difference ?? "0") === 0 ? "aviso ok" : "aviso alerta"}>{dif}</p>}

      <div className="cartao">
        <h2 className="subtitulo">Dinheiro na gaveta</h2>
        <dl className="resumo-caixa">
          <dt>Troco inicial</dt><dd className="num">{r(caixa.opening_amount)}</dd>
          <dt>Suprimentos</dt><dd className="num">{r(caixa.supplies)}</dd>
          <dt>Sangrias</dt><dd className="num">{r(caixa.withdrawals)}</dd>
          <dt>Esperado</dt><dd className="num">{r(caixa.expected_cash)}</dd>
          <dt>Contado</dt><dd className="num">{r(caixa.counted_cash)}</dd>
        </dl>
      </div>

      {caixa.totals && caixa.totals.length > 0 && (
        <div className="cartao">
          <h2 className="subtitulo">Vendas por forma de pagamento</h2>
          <dl className="resumo-caixa">
            {caixa.totals.map((t) => (
              <div key={t.method} className="resumo-caixa__linha">
                <dt>{nomeForma(t.method)}{deApi(t.reversals) > 0 && <span className="small muted"> (cancelado {r(t.reversals)})</span>}</dt>
                <dd className="num">{r(t.net)}</dd>
              </div>
            ))}
          </dl>
        </div>
      )}

      <h2 className="subtitulo">Movimentos</h2>
      {caixa.movements.length === 0 ? (
        <div className="cartao"><p className="muted">Nenhum movimento.</p></div>
      ) : (
        <ul className="lista">
          {caixa.movements.map((m) => (
            <li key={m.id} className="cartao linha-mov">
              <div className="linha-mov__topo">
                <strong>
                  {nomeMovimentoCaixa(m.kind)} · {nomeForma(m.method)} · <span className="num">{m.kind === "sangria" || m.kind === "estorno" ? "− " : ""}{r(m.amount)}</span>
                </strong>
                <span className="small muted">
                  {formatarDataHora(m.created_at)}
                  {m.reason && ` · ${m.reason}`}
                </span>
              </div>
              {m.order_id && (
                <Link className="small" href={`/app/caixa/venda/${m.order_id}`}>Recibo da venda nº {m.order_number}</Link>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
