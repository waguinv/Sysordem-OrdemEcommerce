"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { type FormEvent, useCallback, useEffect, useState } from "react";

import { Erro } from "@/components/Acesso";
import { usePode } from "@/components/Sessao";
import { api, mensagemDe } from "@/lib/api";
import type { ListaPreco } from "@/lib/estoque";

/** ECO-PRE-01. Tabelas de preço: atacado (por quantidade no pedido) e listas personalizadas por cliente. */
export default function Precos() {
  const router = useRouter();
  const podeEditar = usePode("catalogo.editar");
  const [listas, setListas] = useState<ListaPreco[] | null>(null);
  const [erro, setErro] = useState<string | null>(null);
  const [nome, setNome] = useState("");
  const [erroNova, setErroNova] = useState<string | null>(null);
  const [criando, setCriando] = useState(false);

  const carregar = useCallback(async () => {
    setErro(null);
    try {
      setListas(await api<ListaPreco[]>("GET", "/price-lists"));
    } catch (e) {
      setErro(mensagemDe(e));
    }
  }, []);

  useEffect(() => { void carregar(); }, [carregar]);

  async function criar(e: FormEvent) {
    e.preventDefault();
    if (nome.trim().length < 2) {
      setErroNova("Dê um nome à lista (ex.: Revendedoras).");
      return;
    }
    setErroNova(null);
    setCriando(true);
    try {
      const l = await api<ListaPreco>("POST", "/price-lists", { name: nome.trim() });
      router.push(`/app/precos/${l.id}`);
    } catch (e) {
      setErroNova(mensagemDe(e));
      setCriando(false);
    }
  }

  const atacado = listas?.find((l) => l.kind === "atacado");
  const outras = listas?.filter((l) => l.kind !== "atacado") ?? [];

  return (
    <section className="pagina">
      <h1 className="titulo-pagina">Tabelas de preço</h1>
      <p className="small muted">
        O preço de cada produto (varejo) fica no cadastro do produto. Aqui você define preços diferentes: o <strong>atacado</strong>, que vale
        quando o pedido soma um mínimo de peças, e <strong>listas</strong> para clientes específicos.
      </p>
      <Erro texto={erro} />
      {erro && <button type="button" className="botao" onClick={() => void carregar()}>Tentar de novo</button>}
      {listas === null ? (
        !erro && <p className="muted">Carregando…</p>
      ) : (
        <>
          {atacado && (
            <Link className="item-cadastro cartao" href={`/app/precos/${atacado.id}`}>
              <span className="item-cadastro__titulo">
                Atacado
                <span className={`etiqueta ${atacado.status === "ativa" ? "etiqueta--ok" : "etiqueta--apagado"}`}>{atacado.status === "ativa" ? "Ligado" : "Desligado"}</span>
              </span>
              <span className="small muted">
                A partir de {atacado.min_quantity ?? "—"} peças no pedido · {atacado.item_count} {atacado.item_count === 1 ? "item com preço" : "itens com preço"}
              </span>
            </Link>
          )}

          <h2 className="subtitulo">Listas por cliente</h2>
          {outras.length === 0 ? (
            <p className="small muted">Nenhuma lista ainda. Crie uma para revendedoras ou clientes especiais e escolha a lista na ficha do cliente.</p>
          ) : (
            <ul className="lista">
              {outras.map((l) => (
                <li key={l.id}>
                  <Link className="item-cadastro cartao" href={`/app/precos/${l.id}`}>
                    <span className="item-cadastro__titulo">
                      {l.name}
                      {l.status === "inativa" && <span className="etiqueta etiqueta--apagado">Inativa</span>}
                    </span>
                    <span className="small muted">{l.item_count} {l.item_count === 1 ? "item com preço" : "itens com preço"}</span>
                  </Link>
                </li>
              ))}
            </ul>
          )}

          {podeEditar && (
            <form className="form cartao ficha" onSubmit={(e) => void criar(e)}>
              <div className="campo">
                <label htmlFor="nova-lista">Nova lista</label>
                <input id="nova-lista" value={nome} onChange={(e) => setNome(e.target.value)} maxLength={60} placeholder="Ex.: Revendedoras" autoComplete="off" />
              </div>
              <Erro texto={erroNova} />
              <button type="submit" className="botao primario" disabled={criando}>{criando ? "Criando…" : "Criar lista"}</button>
            </form>
          )}
        </>
      )}
    </section>
  );
}
