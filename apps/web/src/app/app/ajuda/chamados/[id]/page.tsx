"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";

import { Erro } from "@/components/Acesso";
import { api, ErroApi, mensagemDe } from "@/lib/api";
import { formatarDataHora } from "@/lib/formato";
import { type DetalheChamado, nomeSituacaoChamado, textoEntrega, tomChamado } from "@/lib/suporte";

/** ECO-SUP-04. Um chamado: o relato, a situação e a resposta da SysOrdem. Abrir apaga a novidade do sino. */
export default function ChamadoPagina() {
  const { id } = useParams<{ id: string }>();
  const [c, setC] = useState<DetalheChamado | null>(null);
  const [naoAchado, setNaoAchado] = useState(false);
  const [erro, setErro] = useState<string | null>(null);

  const carregar = useCallback(async () => {
    setErro(null);
    try {
      const d = await api<DetalheChamado>("GET", `/support/tickets/${encodeURIComponent(id)}`);
      setC(d);
      if (d.unread && d.mine) void api("POST", `/support/tickets/${d.id}/read`).catch(() => undefined);
    } catch (e) {
      if (e instanceof ErroApi && (e.status === 404 || e.status === 422)) setNaoAchado(true);
      else setErro(mensagemDe(e));
    }
  }, [id]);

  useEffect(() => { void carregar(); }, [carregar]);

  const voltar = <Link href="/app/ajuda/chamados">← Meus chamados</Link>;
  if (naoAchado) {
    return (
      <section className="pagina">
        {voltar}
        <div className="cartao"><p>Chamado não encontrado.</p></div>
      </section>
    );
  }
  if (!c) {
    return (
      <section className="pagina">
        {voltar}
        <Erro texto={erro} />
        {erro ? <button type="button" className="botao" onClick={() => void carregar()}>Tentar de novo</button> : <p className="muted">Carregando…</p>}
      </section>
    );
  }

  const entrega = textoEntrega(c.delivery);
  return (
    <section className="pagina">
      {voltar}
      <div className="pagina__topo">
        <h1 className="titulo-pagina">Chamado {c.protocol}</h1>
        <span className={`etiqueta ${tomChamado(c.status)}`}>{nomeSituacaoChamado(c.status)}</span>
      </div>
      <p className="small muted">
        Aberto em {formatarDataHora(c.created_at)} por {c.mine ? "você" : c.requester_name}
        {c.urgency === "urgente" && " · urgente"}
        {c.screen_code && ` · tela ${c.screen_code}${c.screen_name ? ` (${c.screen_name})` : ""}`}
      </p>
      {entrega && <p className={c.delivery === "falhou" ? "aviso alerta" : "aviso ok"}>{entrega}</p>}

      <div className="cartao bloco-config">
        <h2 className="subtitulo">Resposta da SysOrdem</h2>
        {c.reply ? (
          <>
            <p className="resposta-suporte">{c.reply}</p>
            {c.replied_at && <p className="small muted">Respondido em {formatarDataHora(c.replied_at)}</p>}
          </>
        ) : (
          <p className="muted">Ainda sem resposta. Quando chegar, o botão Ajuda no topo acende.</p>
        )}
        {c.resolved_at && <p className="small muted">Resolvido em {formatarDataHora(c.resolved_at)}.</p>}
      </div>

      <div className="cartao bloco-config">
        <h2 className="subtitulo">O que aconteceu</h2>
        <p className="texto-livre">{c.happened}</p>
        {c.did_what && <><h3 className="small"><strong>O que estava fazendo</strong></h3><p className="texto-livre">{c.did_what}</p></>}
        {c.expected && <><h3 className="small"><strong>O que esperava</strong></h3><p className="texto-livre">{c.expected}</p></>}
      </div>
      <Link className="botao" href="/app/ajuda">Abrir outro chamado</Link>
    </section>
  );
}
