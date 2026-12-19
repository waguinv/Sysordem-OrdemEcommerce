"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";

import { Erro } from "@/components/Acesso";
import { CodigoBarras, FolhaEtiquetas } from "@/components/painel/Etiquetas";
import { usePode, useSessao } from "@/components/Sessao";
import { api, mensagemDe } from "@/lib/api";
import { FORMATOS_VOLUME, type FormatoVolume, linhasEndereco } from "@/lib/etiquetas";
import type { Tarefa } from "@/lib/expedicao";
import type { Pedido } from "@/lib/pedidos";

/** ECO-EXP-06. Etiquetas dos volumes de um pedido embalado: código do volume (Code 128) e destino. */
export default function EtiquetasVolumes() {
  const { id } = useParams<{ id: string }>();
  const sessao = useSessao();
  const pode = usePode("pedidos.expedir");
  const [tarefa, setTarefa] = useState<Tarefa | null>(null);
  const [pedido, setPedido] = useState<Pedido | null>(null);
  const [formato, setFormato] = useState<FormatoVolume>("termica");
  const [erro, setErro] = useState<string | null>(null);

  const carregar = useCallback(async () => {
    setErro(null);
    try {
      const t = await api<Tarefa>("GET", `/fulfillment/tasks/${encodeURIComponent(id)}`);
      setTarefa(t);
      setPedido(await api<Pedido>("GET", `/orders/${t.order_id}`).catch(() => null));
    } catch (e) {
      setErro(mensagemDe(e));
    }
  }, [id]);

  useEffect(() => { if (pode) void carregar(); }, [carregar, pode]);

  const voltar = <Link className="nao-imprimir" href={`/app/expedicao/${id}`}>← Tarefa</Link>;
  if (!pode) {
    return (
      <section className="pagina">
        {voltar}
        <div className="cartao"><p>Seu acesso não inclui a expedição.</p></div>
      </section>
    );
  }
  if (!tarefa) {
    return (
      <section className="pagina">
        {voltar}
        <Erro texto={erro} />
        {erro ? <button type="button" className="botao" onClick={() => void carregar()}>Tentar de novo</button> : <p className="muted">Carregando…</p>}
      </section>
    );
  }

  const f = FORMATOS_VOLUME[formato];
  const endereco = pedido?.delivery.address ? linhasEndereco(pedido.delivery.address) : null;
  const retirada = tarefa.delivery_method === "retirada";

  return (
    <section className="pagina">
      <div className="nao-imprimir pagina">
        {voltar}
        <h1 className="titulo-pagina">Etiquetas dos volumes · Pedido nº {tarefa.order_number}</h1>
        {tarefa.packages.length === 0 ? (
          <div className="cartao cartao-vazio">
            <p>Os volumes aparecem aqui depois de fechar a embalagem na conferência.</p>
            <Link className="botao" href={`/app/expedicao/${id}`}>Voltar à tarefa</Link>
          </div>
        ) : (
          <>
            <div className="campo">
              <label htmlFor="formato">Onde vai imprimir</label>
              <select id="formato" value={formato} onChange={(e) => setFormato(e.target.value as FormatoVolume)}>
                {Object.entries(FORMATOS_VOLUME).map(([v, x]) => <option key={v} value={v}>{x.nome}</option>)}
              </select>
            </div>
            <button type="button" className="botao primario" onClick={() => window.print()}>
              Imprimir {tarefa.packages.length} {tarefa.packages.length === 1 ? "etiqueta" : "etiquetas"}
            </button>
            <p className="small muted">Cole uma etiqueta em cada volume. No romaneio, a leitura do código confere se todos saíram.</p>
          </>
        )}
      </div>
      {tarefa.packages.length > 0 && (
        <FolhaEtiquetas pagina={f.pagina} largura={f.largura} altura={f.altura}>
          {tarefa.packages.map((v) => (
            <article key={v.code} className="etiqueta-volume">
              <div className="etiqueta-volume__topo">
                <span>{sessao.empresa?.name}</span>
                <strong>Volume {v.number}/{v.total}</strong>
              </div>
              <strong className="etiqueta-volume__pedido">Pedido nº {tarefa.order_number}</strong>
              <div className="etiqueta-volume__destino">
                <span>{tarefa.customer_name ?? "Cliente"}</span>
                {retirada ? <span>Retirada na loja</span> : endereco?.map((l) => <span key={l}>{l}</span>)}
              </div>
              <CodigoBarras texto={v.code} altura={formato === "termica" ? "14mm" : "12mm"} />
              <span className="etiqueta-volume__codigo">{v.code}</span>
            </article>
          ))}
        </FolhaEtiquetas>
      )}
    </section>
  );
}
