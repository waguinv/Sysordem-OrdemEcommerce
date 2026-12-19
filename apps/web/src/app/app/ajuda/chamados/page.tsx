"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import { Erro } from "@/components/Acesso";
import { usePode } from "@/components/Sessao";
import { api, mensagemDe } from "@/lib/api";
import { formatarDataHora } from "@/lib/formato";
import { type Chamado, nomeSituacaoChamado, type PaginaChamados, type SituacaoChamado, textoEntrega, tomChamado } from "@/lib/suporte";

const FILTROS: { valor: SituacaoChamado | ""; nome: string }[] = [
  { valor: "", nome: "Todos" },
  { valor: "novo", nome: "Recebidos" },
  { valor: "em_analise", nome: "Em análise" },
  { valor: "resolvido", nome: "Resolvidos" },
];

/** ECO-SUP-03. Meus chamados: protocolo, situação e resposta da SysOrdem. Dono e administrador veem os da empresa. */
export default function MeusChamados() {
  const empresaToda = usePode("empresa.editar");
  const [filtro, setFiltro] = useState<SituacaoChamado | "">("");
  const [itens, setItens] = useState<Chamado[] | null>(null);
  const [proximo, setProximo] = useState<string | null>(null);
  const [erro, setErro] = useState<string | null>(null);
  const [carregando, setCarregando] = useState(false);

  const carregar = useCallback(async (cursor: string | null) => {
    setErro(null);
    setCarregando(true);
    try {
      const p = new URLSearchParams({ limit: "30" });
      if (filtro) p.set("status", filtro);
      if (cursor) p.set("cursor", cursor);
      const r = await api<PaginaChamados>("GET", `/support/tickets?${p}`);
      setItens((antes) => (cursor && antes ? [...antes, ...r.items] : r.items));
      setProximo(r.next_cursor ?? null);
    } catch (e) {
      setErro(mensagemDe(e));
    } finally {
      setCarregando(false);
    }
  }, [filtro]);

  useEffect(() => { void carregar(null); }, [carregar]);

  return (
    <section className="pagina">
      <Link href="/app/ajuda">← Preciso de ajuda</Link>
      <h1 className="titulo-pagina">Meus chamados</h1>
      {empresaToda && <p className="small muted">Você vê os chamados de toda a empresa.</p>}
      <div className="segmentos" role="group" aria-label="Filtrar por situação">
        {FILTROS.map((f) => (
          <button key={f.valor} type="button" aria-pressed={filtro === f.valor} onClick={() => { setItens(null); setFiltro(f.valor); }}>
            {f.nome}
          </button>
        ))}
      </div>
      <Erro texto={erro} />
      {itens === null ? (
        !erro && <p className="muted">Carregando…</p>
      ) : itens.length === 0 ? (
        <div className="cartao cartao-vazio">
          <p>Nenhum chamado{filtro ? " nesta situação" : ""}.</p>
          <Link className="botao" href="/app/ajuda">Abrir um chamado</Link>
        </div>
      ) : (
        <ul className="lista">
          {itens.map((c) => (
            <li key={c.id}>
              <Link className="item-pedido cartao" href={`/app/ajuda/chamados/${c.id}`}>
                <span className="item-pedido__titulo">
                  {c.protocol}
                  {c.unread && <span className="etiqueta etiqueta--ok">Resposta nova</span>}
                  <span className={`etiqueta ${tomChamado(c.status)}`}>{nomeSituacaoChamado(c.status)}</span>
                  {c.urgency === "urgente" && <span className="etiqueta etiqueta--alerta">Urgente</span>}
                </span>
                <span className="item-pedido__info small">{c.happened.length > 90 ? `${c.happened.slice(0, 90)}…` : c.happened}</span>
                <span className="small muted">
                  {formatarDataHora(c.created_at)}
                  {!c.mine && ` · ${c.requester_name}`}
                  {c.screen_code && ` · ${c.screen_code}`}
                  {textoEntrega(c.delivery) && ` · ${textoEntrega(c.delivery)}`}
                </span>
              </Link>
            </li>
          ))}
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
