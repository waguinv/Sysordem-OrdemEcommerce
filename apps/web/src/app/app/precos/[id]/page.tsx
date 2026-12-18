"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { type FormEvent, useCallback, useEffect, useState } from "react";

import { Erro } from "@/components/Acesso";
import { usePode } from "@/components/Sessao";
import { api, ErroApi, mensagemDe } from "@/lib/api";
import { valorParaApi, valorParaCampo } from "@/lib/catalogo";
import { alteracoesPrecos, descontoSobreVarejo, type ItemLista, type ListaPreco, minimoValido, nomeOpcoes } from "@/lib/estoque";
import { moeda } from "@/lib/painel";

type Pagina = { items: ItemLista[]; next_cursor: string | null };

/** ECO-PRE-02. Uma tabela de preço: ligar/desligar, mínimo do atacado e o preço de cada item. */
export default function ListaPrecoPagina() {
  const { id } = useParams<{ id: string }>();
  const podeEditar = usePode("catalogo.editar");
  const [lista, setLista] = useState<ListaPreco | null>(null);
  const [naoAchou, setNaoAchou] = useState(false);
  const [erro, setErro] = useState<string | null>(null);
  const [aviso, setAviso] = useState<string | null>(null);

  const carregarLista = useCallback(async () => {
    setErro(null);
    try {
      setLista(await api<ListaPreco>("GET", `/price-lists/${encodeURIComponent(id)}`));
    } catch (e) {
      if (e instanceof ErroApi && e.status === 404) setNaoAchou(true);
      else setErro(mensagemDe(e));
    }
  }, [id]);

  useEffect(() => { void carregarLista(); }, [carregarLista]);

  if (naoAchou) {
    return (
      <section className="pagina">
        <Link className="voltar" href="/app/precos">← Tabelas de preço</Link>
        <div className="cartao nao-encontrado"><p>Tabela de preço não encontrada.</p></div>
      </section>
    );
  }
  if (!lista) return erro ? <Erro texto={erro} /> : <p className="muted">Carregando…</p>;

  const atacado = lista.kind === "atacado";

  return (
    <section className="pagina">
      <Link className="voltar" href="/app/precos">← Tabelas de preço</Link>
      <h1 className="titulo-pagina">
        {atacado ? "Atacado" : lista.name}{" "}
        <span className={`etiqueta ${lista.status === "ativa" ? "etiqueta--ok" : "etiqueta--apagado"}`}>
          {lista.status === "ativa" ? (atacado ? "Ligado" : "Ativa") : atacado ? "Desligado" : "Inativa"}
        </span>
      </h1>
      {aviso && <p className="aviso ok" role="status">{aviso}</p>}
      <p className="small muted">
        {atacado
          ? `Quando o pedido soma pelo menos ${lista.min_quantity ?? "—"} peças, os itens com preço de atacado saem por esse preço. Itens sem preço aqui continuam no varejo.`
          : "Clientes ligados a esta lista (na ficha do cliente) compram pelos preços daqui. Itens sem preço aqui saem pelo varejo."}
      </p>
      {podeEditar && <Ajustes lista={lista} onSalvo={(l, msg) => { setLista(l); setAviso(msg); }} />}
      <Itens lista={lista} podeEditar={podeEditar} onSalvo={(msg) => { setAviso(msg); void carregarLista(); }} />
    </section>
  );
}

function Ajustes({ lista, onSalvo }: { lista: ListaPreco; onSalvo: (l: ListaPreco, msg: string) => void }) {
  const atacado = lista.kind === "atacado";
  const [nome, setNome] = useState(lista.name);
  const [minimo, setMinimo] = useState(String(lista.min_quantity ?? ""));
  const [erro, setErro] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);

  async function patch(corpo: Record<string, unknown>, msg: string) {
    setErro(null);
    setOcupado(true);
    try {
      onSalvo(await api<ListaPreco>("PATCH", `/price-lists/${encodeURIComponent(lista.id)}`, corpo), msg);
    } catch (e) {
      setErro(mensagemDe(e));
    } finally {
      setOcupado(false);
    }
  }

  function salvar(e: FormEvent) {
    e.preventDefault();
    if (atacado) {
      const n = minimoValido(minimo);
      if (n === null) {
        setErro("Mínimo de peças: um número inteiro de 1 a 10000.");
        return;
      }
      if (n !== lista.min_quantity) void patch({ min_quantity: n }, "Mínimo do atacado salvo.");
    } else {
      if (nome.trim().length < 2) {
        setErro("O nome precisa de pelo menos 2 letras.");
        return;
      }
      if (nome.trim() !== lista.name) void patch({ name: nome.trim() }, "Nome salvo.");
    }
  }

  const ativa = lista.status === "ativa";
  return (
    <form className="form cartao ficha" onSubmit={salvar}>
      <div className="campo">
        {atacado ? (
          <>
            <label htmlFor="minimo">Mínimo de peças no pedido</label>
            <input id="minimo" inputMode="numeric" value={minimo} onChange={(e) => setMinimo(e.target.value)} autoComplete="off" />
          </>
        ) : (
          <>
            <label htmlFor="nome-lista">Nome da lista</label>
            <input id="nome-lista" value={nome} onChange={(e) => setNome(e.target.value)} maxLength={60} autoComplete="off" />
          </>
        )}
      </div>
      <Erro texto={erro} />
      <div className="acoes-linha">
        <button type="submit" className="botao" disabled={ocupado}>Salvar</button>
        <button
          type="button"
          className={ativa ? "botao" : "botao primario"}
          disabled={ocupado}
          onClick={() =>
            void patch(
              { status: ativa ? "inativa" : "ativa" },
              atacado ? (ativa ? "Atacado desligado: a loja volta a cobrar só varejo." : "Atacado ligado.") : ativa ? "Lista inativada." : "Lista reativada.",
            )
          }
        >
          {atacado ? (ativa ? "Desligar atacado" : "Ligar atacado") : ativa ? "Inativar lista" : "Reativar lista"}
        </button>
      </div>
    </form>
  );
}

function Itens({ lista, podeEditar, onSalvo }: { lista: ListaPreco; podeEditar: boolean; onSalvo: (msg: string) => void }) {
  const [busca, setBusca] = useState("");
  const [q, setQ] = useState("");
  const [soComPreco, setSoComPreco] = useState(false);
  const [itens, setItens] = useState<ItemLista[] | null>(null);
  const [proximo, setProximo] = useState<string | null>(null);
  const [digitado, setDigitado] = useState<Record<string, string>>({});
  const [erro, setErro] = useState<string | null>(null);
  const [erroSalvar, setErroSalvar] = useState<string | null>(null);
  const [carregando, setCarregando] = useState(false);
  const [salvando, setSalvando] = useState(false);

  const carregar = useCallback(
    async (cursor: string | null) => {
      setCarregando(true);
      setErro(null);
      try {
        const p = new URLSearchParams({ limit: "50" });
        if (q) p.set("q", q);
        if (soComPreco) p.set("only_priced", "true");
        if (cursor) p.set("cursor", cursor);
        const r = await api<Pagina>("GET", `/price-lists/${encodeURIComponent(lista.id)}/items?${p}`);
        setItens((antes) => (cursor && antes ? [...antes, ...r.items] : r.items));
        setProximo(r.next_cursor ?? null);
      } catch (e) {
        setErro(mensagemDe(e));
      } finally {
        setCarregando(false);
      }
    },
    [lista.id, q, soComPreco],
  );

  useEffect(() => { void carregar(null); }, [carregar]);

  useEffect(() => {
    const t = setTimeout(() => setQ(busca.trim()), 350);
    return () => clearTimeout(t);
  }, [busca]);

  const mudancas = itens ? alteracoesPrecos(itens, digitado) : { itens: [] };
  const pendentes = "itens" in mudancas ? mudancas.itens.length : 0;

  async function salvar(e: FormEvent) {
    e.preventDefault();
    if (!itens) return;
    const r = alteracoesPrecos(itens, digitado);
    if ("problema" in r) {
      setErroSalvar(r.problema);
      return;
    }
    if (r.itens.length === 0) return;
    setErroSalvar(null);
    setSalvando(true);
    try {
      const res = await api<{ updated: number; removed: number }>("PUT", `/price-lists/${encodeURIComponent(lista.id)}/items`, { items: r.itens });
      setDigitado({});
      const partes = [res.updated && `${res.updated} preço(s) salvo(s)`, res.removed && `${res.removed} item(ns) tirado(s) da lista`].filter(Boolean);
      onSalvo(partes.length ? `${partes.join(" e ")}.` : "Preços salvos.");
      await carregar(null);
    } catch (e) {
      setErroSalvar(mensagemDe(e));
    } finally {
      setSalvando(false);
    }
  }

  return (
    <form className="form" onSubmit={(e) => void salvar(e)}>
      <h2 className="subtitulo">Preços</h2>
      <div className="filtros">
        <div className="campo">
          <label htmlFor="busca-preco">Buscar</label>
          <input id="busca-preco" type="search" value={busca} onChange={(e) => setBusca(e.target.value)} placeholder="Produto ou SKU" maxLength={100} autoComplete="off" />
        </div>
        <label className="caixa">
          <input type="checkbox" checked={soComPreco} onChange={(e) => setSoComPreco(e.target.checked)} />
          Só os que têm preço nesta lista
        </label>
      </div>
      {podeEditar && <p className="small muted">Deixe em branco para o item sair pelo varejo. Salve no botão do fim da página.</p>}
      <Erro texto={erro} />
      {itens === null ? (
        !erro && <p className="muted">Carregando…</p>
      ) : itens.length === 0 ? (
        <div className="cartao cartao-vazio">
          <p>{q || soComPreco ? "Nenhum item com esses filtros." : "Nenhum produto ativo no catálogo ainda."}</p>
          {!q && !soComPreco && <Link className="botao" href="/app/produtos/novo">Cadastrar produto</Link>}
        </div>
      ) : (
        <ul className="lista">
          {itens.map((i) => {
            const opcoes = nomeOpcoes(i.options);
            const valor = digitado[i.variant_id] ?? valorParaCampo(i.price);
            const dica = descontoSobreVarejo(i.base_price, valor.trim() ? valorParaApi(valor) : null);
            return (
              <li key={i.variant_id} className="variante cartao">
                <div>
                  <strong>{i.product_name}</strong>
                  {opcoes && <span className="muted"> · {opcoes}</span>}
                  <span className="small muted" style={{ display: "block" }}>
                    {i.sku} · varejo {moeda(i.base_price)}
                    {i.cost !== null && ` · custo ${moeda(i.cost)}`}
                  </span>
                </div>
                <div className="variante__preco">
                  {podeEditar ? (
                    <>
                      <label className="sr-only" htmlFor={`p-${i.variant_id}`}>Preço de {i.product_name} {opcoes}</label>
                      <input
                        id={`p-${i.variant_id}`}
                        inputMode="decimal"
                        value={valor}
                        onChange={(e) => setDigitado((d) => ({ ...d, [i.variant_id]: e.target.value }))}
                        placeholder="varejo"
                        autoComplete="off"
                      />
                    </>
                  ) : (
                    <strong>{i.price ? moeda(i.price) : "varejo"}</strong>
                  )}
                </div>
                {dica && <span className="small muted variante__msg">{dica}</span>}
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
      {podeEditar && itens && itens.length > 0 && (
        <div className="rodape-form">
          <Erro texto={erroSalvar} />
          <button type="submit" className="botao primario" disabled={salvando || pendentes === 0}>
            {salvando ? "Salvando…" : pendentes ? `Salvar ${pendentes} ${pendentes === 1 ? "preço" : "preços"}` : "Nenhuma mudança"}
          </button>
        </div>
      )}
    </form>
  );
}
