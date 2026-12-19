"use client";

import Link from "next/link";
import { useParams, useSearchParams } from "next/navigation";
import { type FormEvent, useCallback, useEffect, useState } from "react";

import { Erro } from "@/components/Acesso";
import { usePode } from "@/components/Sessao";
import { api, type Esquemas, ErroApi, mensagemDe } from "@/lib/api";
import { UNIDADES, valorParaApi, valorParaCampo } from "@/lib/catalogo";
import { moeda } from "@/lib/painel";

type Produto = Esquemas["ProductOut"];
type Variante = Esquemas["VariantOut"];

/** ECO-CAT-03. Produto com a grade: preço de cada variante e produto ativo ou inativo. */
export default function ProdutoDetalhe() {
  const { id } = useParams<{ id: string }>();
  const recemCriado = useSearchParams().get("novo") === "1";
  const podeEditar = usePode("catalogo.editar");
  const verCusto = usePode("custos.ver");
  const [produto, setProduto] = useState<Produto | null>(null);
  const [naoAchado, setNaoAchado] = useState(false);
  const [erro, setErro] = useState<string | null>(null);
  const [aviso, setAviso] = useState<string | null>(recemCriado ? "Produto salvo." : null);

  const carregar = useCallback(async () => {
    setErro(null);
    try {
      setProduto(await api<Produto>("GET", `/products/${encodeURIComponent(id)}`));
    } catch (e) {
      if (e instanceof ErroApi && (e.status === 404 || e.status === 422)) setNaoAchado(true);
      else setErro(mensagemDe(e));
    }
  }, [id]);

  useEffect(() => { void carregar(); }, [carregar]);

  async function alternarSituacao() {
    if (!produto) return;
    const status = produto.status === "ativo" ? "inativo" : "ativo";
    setErro(null);
    try {
      setProduto(await api<Produto>("PATCH", `/products/${produto.id}`, { status }));
      setAviso(status === "ativo" ? "Produto ativado." : "Produto inativado: ele sai da loja e do caixa.");
    } catch (e) {
      setErro(mensagemDe(e));
    }
  }

  function trocarVariante(v: Variante) {
    setProduto((p) => (p ? { ...p, variants: p.variants.map((x) => (x.id === v.id ? v : x)) } : p));
  }

  if (naoAchado) {
    return (
      <section className="pagina">
        <Link className="voltar" href="/app/produtos">← Produtos</Link>
        <p className="aviso alerta">Produto não encontrado nesta empresa.</p>
      </section>
    );
  }
  if (!produto) {
    return (
      <section className="pagina">
        <Link className="voltar" href="/app/produtos">← Produtos</Link>
        <Erro texto={erro} />
        {erro ? <button type="button" className="botao" onClick={() => void carregar()}>Tentar de novo</button> : <p className="muted">Carregando…</p>}
      </section>
    );
  }

  return (
    <section className="pagina">
      <Link className="voltar" href="/app/produtos">← Produtos</Link>
      <div className="pagina__topo">
        <div>
          <h1 className="titulo-pagina">{produto.name}</h1>
          <p className="small muted">
            Cód. {produto.code} · {UNIDADES[produto.unit] ?? produto.unit}
            {produto.category ? ` · ${produto.category.name}` : ""}
            {produto.status === "inativo" ? " · Inativo" : ""}
          </p>
        </div>
        {podeEditar && (
          <button type="button" className="botao" onClick={() => void alternarSituacao()}>
            {produto.status === "ativo" ? "Inativar" : "Ativar"}
          </button>
        )}
      </div>
      {aviso && <p className="aviso ok" role="status">{aviso}</p>}
      <Erro texto={erro} />
      {produto.description && <p>{produto.description}</p>}

      <h2 className="bloco__titulo">
        {produto.variants.length} {produto.variants.length === 1 ? "variante" : "variantes"}
      </h2>
      <Link className="botao" href={`/app/produtos/${produto.id}/etiquetas`}>Imprimir etiquetas</Link>
      <ul className="lista variantes">
        {produto.variants.map((v) => (
          <li key={v.id}>
            <LinhaVariante produtoId={produto.id} variante={v} podeEditar={podeEditar} verCusto={verCusto} aoSalvar={trocarVariante} />
          </li>
        ))}
      </ul>
    </section>
  );
}

function LinhaVariante({
  produtoId, variante: v, podeEditar, verCusto, aoSalvar,
}: { produtoId: string; variante: Variante; podeEditar: boolean; verCusto: boolean; aoSalvar: (v: Variante) => void }) {
  const [erro, setErro] = useState<string | null>(null);
  const [salvo, setSalvo] = useState(false);
  const [enviando, setEnviando] = useState(false);
  const nome = v.options.length ? v.options.map((o) => o.value).join(" · ") : "Variante única";

  async function salvar(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const preco = valorParaApi(String(new FormData(e.currentTarget).get("preco") ?? ""));
    if (!preco) {
      setErro("Preço inválido.");
      return;
    }
    setErro(null);
    setSalvo(false);
    setEnviando(true);
    try {
      aoSalvar(await api<Variante>("PATCH", `/products/${produtoId}/variants/${v.id}`, { price: preco }));
      setSalvo(true);
    } catch (err) {
      setErro(mensagemDe(err));
    } finally {
      setEnviando(false);
    }
  }

  return (
    <div className="variante cartao">
      <div>
        <p className="item-produto__nome">
          {v.options.map((o) => o.swatch && <span key={o.value_id} className="amostra" style={{ background: o.swatch }} aria-hidden="true" />)}
          {nome}
          {v.status === "inativo" && <span className="etiqueta">Inativa</span>}
        </p>
        <p className="small muted">
          SKU {v.sku} · código {v.barcode ?? v.internal_code}
          {verCusto && v.cost ? ` · custo ${moeda(v.cost)}` : ""}
        </p>
      </div>
      {podeEditar ? (
        <form className="variante__preco" onSubmit={(e) => void salvar(e)}>
          <label className="sr-only" htmlFor={`preco-${v.id}`}>Preço de {nome}</label>
          <input id={`preco-${v.id}`} name="preco" inputMode="decimal" defaultValue={valorParaCampo(v.price)} required />
          <button className="botao" type="submit" disabled={enviando}>{enviando ? "…" : "Salvar"}</button>
        </form>
      ) : (
        <span className="num item-produto__preco">{moeda(v.price)}</span>
      )}
      {(erro || salvo) && (
        <p className={`small variante__msg ${erro ? "aviso erro" : "muted"}`} role="status">
          {erro ?? "Preço salvo."}
        </p>
      )}
    </div>
  );
}
