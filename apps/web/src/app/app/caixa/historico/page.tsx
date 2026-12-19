"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import { Erro } from "@/components/Acesso";
import { usePode } from "@/components/Sessao";
import { api, mensagemDe } from "@/lib/api";
import { deApi, moedaCentavos, type PaginaCaixas, type ResumoCaixa } from "@/lib/caixa";
import { formatarDataHora } from "@/lib/formato";

/** ECO-PDV-05. Caixas anteriores, do mais recente, com a diferença do fechamento. */
export default function HistoricoCaixas() {
  const pode = usePode("caixa.conferir");
  const [itens, setItens] = useState<ResumoCaixa[] | null>(null);
  const [proximo, setProximo] = useState<string | null>(null);
  const [erro, setErro] = useState<string | null>(null);
  const [carregando, setCarregando] = useState(false);

  const carregar = useCallback(async (cursor: string | null) => {
    setErro(null);
    setCarregando(true);
    try {
      const p = new URLSearchParams({ limit: "30" });
      if (cursor) p.set("cursor", cursor);
      const r = await api<PaginaCaixas>("GET", `/pos/sessions?${p}`);
      setItens((antes) => (cursor && antes ? [...antes, ...r.items] : r.items));
      setProximo(r.next_cursor ?? null);
    } catch (e) {
      setErro(mensagemDe(e));
    } finally {
      setCarregando(false);
    }
  }, []);

  useEffect(() => { if (pode) void carregar(null); }, [carregar, pode]);

  const voltar = <Link href="/app/caixa">← Caixa</Link>;
  if (!pode) {
    return (
      <section className="pagina">
        {voltar}
        <div className="cartao"><p>Só o dono ou um administrador confere os caixas.</p></div>
      </section>
    );
  }

  return (
    <section className="pagina">
      {voltar}
      <h1 className="titulo-pagina">Caixas anteriores</h1>
      <Erro texto={erro} />
      {itens === null ? (
        !erro && <p className="muted">Carregando…</p>
      ) : itens.length === 0 ? (
        <div className="cartao cartao-vazio">
          <p>Nenhum caixa ainda.</p>
          <Link className="botao" href="/app/caixa">Abrir o caixa</Link>
        </div>
      ) : (
        <ul className="lista">
          {itens.map((c) => {
            const d = c.difference === null ? null : deApi(c.difference);
            return (
              <li key={c.id}>
                <Link className="item-pedido cartao" href={`/app/caixa/historico/${c.id}`}>
                  <span className="item-pedido__titulo">
                    Caixa nº {c.number}
                    <span className={`etiqueta ${c.status === "aberto" ? "etiqueta--ok" : d !== null && d !== 0 ? "etiqueta--alerta" : ""}`}>
                      {c.status === "aberto" ? "Aberto" : d === null ? "Fechado" : d === 0 ? "Bateu" : d > 0 ? `Sobra ${moedaCentavos(d)}` : `Falta ${moedaCentavos(-d)}`}
                    </span>
                  </span>
                  <span className="item-pedido__info small muted">
                    {formatarDataHora(c.opened_at)}
                    {c.closed_at && ` até ${formatarDataHora(c.closed_at)}`} · {c.sale_count} {c.sale_count === 1 ? "venda" : "vendas"}
                  </span>
                </Link>
              </li>
            );
          })}
        </ul>
      )}
      {proximo && (
        <button type="button" className="botao" disabled={carregando} onClick={() => void carregar(proximo)}>
          {carregando ? "Carregando…" : "Carregar mais"}
        </button>
      )}
    </section>
  );
}
