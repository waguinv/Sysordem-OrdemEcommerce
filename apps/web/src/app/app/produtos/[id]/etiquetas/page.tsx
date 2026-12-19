"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useMemo, useState } from "react";

import { Erro } from "@/components/Acesso";
import { CodigoBarras, FolhaEtiquetas } from "@/components/painel/Etiquetas";
import { usePode } from "@/components/Sessao";
import { api, type Esquemas, mensagemDe } from "@/lib/api";
import { nomeOpcoes } from "@/lib/estoque";
import { codigoDaEtiqueta, FORMATOS_PRODUTO, type FormatoProduto, quantidadeEtiquetas, repetir } from "@/lib/etiquetas";
import { moeda } from "@/lib/painel";

type Produto = Esquemas["ProductOut"];
type Variante = Esquemas["VariantOut"];

/** ECO-CAT-04. Etiquetas (tags) das peças de um produto: nome, grade, preço e código interno em Code 128. */
export default function EtiquetasProduto() {
  const { id } = useParams<{ id: string }>();
  const pode = usePode("catalogo.ver");
  const [produto, setProduto] = useState<Produto | null>(null);
  const [quantidades, setQuantidades] = useState<Record<string, string>>({});
  const [formato, setFormato] = useState<FormatoProduto>("termica");
  const [comPreco, setComPreco] = useState(true);
  const [erro, setErro] = useState<string | null>(null);

  const carregar = useCallback(async () => {
    setErro(null);
    try {
      const p = await api<Produto>("GET", `/products/${encodeURIComponent(id)}`);
      setProduto(p);
      setQuantidades(Object.fromEntries(p.variants.filter((v) => v.status === "ativo").map((v) => [v.id, "1"])));
    } catch (e) {
      setErro(mensagemDe(e));
    }
  }, [id]);

  useEffect(() => { if (pode) void carregar(); }, [carregar, pode]);

  const ativas = useMemo(() => produto?.variants.filter((v) => v.status === "ativo") ?? [], [produto]);
  const invalida = ativas.find((v) => quantidadeEtiquetas(quantidades[v.id] ?? "") === null);
  const etiquetas = useMemo(
    () =>
      repetir<Variante>(
        ativas.map((v) => ({ item: v, quantidade: quantidadeEtiquetas(quantidades[v.id] ?? "") ?? 0 })),
      ),
    [ativas, quantidades],
  );

  const voltar = <Link className="nao-imprimir" href={`/app/produtos/${id}`}>← Produto</Link>;
  if (!pode) {
    return (
      <section className="pagina">
        {voltar}
        <div className="cartao"><p>Seu acesso não inclui o catálogo.</p></div>
      </section>
    );
  }
  if (!produto) {
    return (
      <section className="pagina">
        {voltar}
        <Erro texto={erro} />
        {erro ? <button type="button" className="botao" onClick={() => void carregar()}>Tentar de novo</button> : <p className="muted">Carregando…</p>}
      </section>
    );
  }

  const f = FORMATOS_PRODUTO[formato];
  return (
    <section className="pagina">
      <div className="nao-imprimir pagina">
        {voltar}
        <h1 className="titulo-pagina">Etiquetas · {produto.name}</h1>
        <p className="small muted">
          O código de barras é o código interno de cada variante: é o que a separação e a conferência leem.
        </p>
        {ativas.length === 0 ? (
          <div className="cartao"><p>Nenhuma variante ativa para etiquetar.</p></div>
        ) : (
          <>
            <ul className="lista">
              {ativas.map((v) => (
                <li key={v.id} className="cartao linha-mov">
                  <div className="linha-mov__topo">
                    <strong>{nomeOpcoes(v.options) || "Única"}</strong>
                    <span className="small muted">{v.internal_code} · {moeda(v.price)}</span>
                  </div>
                  <div className="campo campo--curto">
                    <label htmlFor={`q-${v.id}`}>Quantas etiquetas</label>
                    <input
                      id={`q-${v.id}`}
                      inputMode="numeric"
                      value={quantidades[v.id] ?? ""}
                      onChange={(e) => setQuantidades((q) => ({ ...q, [v.id]: e.target.value }))}
                      maxLength={3}
                    />
                  </div>
                </li>
              ))}
            </ul>
            <div className="campo">
              <label htmlFor="formato">Onde vai imprimir</label>
              <select id="formato" value={formato} onChange={(e) => setFormato(e.target.value as FormatoProduto)}>
                {Object.entries(FORMATOS_PRODUTO).map(([v, x]) => <option key={v} value={v}>{x.nome}</option>)}
              </select>
            </div>
            <label className="caixa">
              <input type="checkbox" checked={comPreco} onChange={(e) => setComPreco(e.target.checked)} />
              Mostrar o preço de varejo
            </label>
            {invalida ? (
              <Erro texto={`${nomeOpcoes(invalida.options) || "Variante"}: quantidade de 0 a 500.`} />
            ) : (
              <button type="button" className="botao primario" disabled={etiquetas.length === 0} onClick={() => window.print()}>
                Imprimir {etiquetas.length} {etiquetas.length === 1 ? "etiqueta" : "etiquetas"}
              </button>
            )}
          </>
        )}
      </div>
      {!invalida && etiquetas.length > 0 && (
        <FolhaEtiquetas pagina={f.pagina} largura={f.largura} altura={f.altura}>
          {etiquetas.map((v, n) => {
            const codigo = codigoDaEtiqueta(v);
            return (
              <article key={`${v.id}-${n}`} className="etiqueta-produto">
                <span className="etiqueta-produto__nome">{produto.name}</span>
                <span className="etiqueta-produto__grade">
                  {nomeOpcoes(v.options)}
                  {comPreco && <strong>{moeda(v.price)}</strong>}
                </span>
                {codigo && <CodigoBarras texto={codigo} altura={formato === "termica" ? "8mm" : "9mm"} />}
                <span className="etiqueta-produto__codigo">{v.internal_code}</span>
              </article>
            );
          })}
        </FolhaEtiquetas>
      )}
    </section>
  );
}
