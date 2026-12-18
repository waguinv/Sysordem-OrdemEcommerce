"use client";

import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useState } from "react";

import { Erro } from "@/components/Acesso";
import { usePode } from "@/components/Sessao";
import { api, mensagemDe } from "@/lib/api";
import { nomeOpcoes, quantidade, type Saldo } from "@/lib/estoque";

/** ECO-EST-01. Saldo de cada variante: na prateleira, reservado por pedidos e disponível para vender. */
export default function Estoque() {
  return (
    <Suspense fallback={<p className="muted">Carregando…</p>}>
      <Saldos />
    </Suspense>
  );
}

function Saldos() {
  const router = useRouter();
  const caminho = usePathname();
  const params = useSearchParams();
  const podeEntrada = usePode("estoque.entrada");
  const podeAjustar = usePode("estoque.ajustar");
  const soDisponivel = params.get("disponivel") === "1";
  const [busca, setBusca] = useState(params.get("q") ?? "");
  const [itens, setItens] = useState<Saldo[] | null>(null);
  const [proximo, setProximo] = useState<string | null>(null);
  const [erro, setErro] = useState<string | null>(null);
  const [carregando, setCarregando] = useState(false);

  const filtrar = useCallback(
    (mudanca: Record<string, string>) => {
      const p = new URLSearchParams(params.toString());
      for (const [k, v] of Object.entries(mudanca)) {
        if (v) p.set(k, v);
        else p.delete(k);
      }
      const q = p.toString();
      router.replace(q ? `${caminho}?${q}` : caminho, { scroll: false });
    },
    [params, router, caminho],
  );

  const carregar = useCallback(
    async (cursor: string | null) => {
      setCarregando(true);
      setErro(null);
      try {
        const p = new URLSearchParams({ limit: "50" });
        const q = params.get("q");
        if (q) p.set("q", q);
        if (soDisponivel) p.set("only_available", "true");
        if (cursor) p.set("cursor", cursor);
        const r = await api<{ items: Saldo[]; next_cursor: string | null }>("GET", `/stock/balances?${p}`);
        setItens((antes) => (cursor && antes ? [...antes, ...r.items] : r.items));
        setProximo(r.next_cursor ?? null);
      } catch (e) {
        setErro(mensagemDe(e));
      } finally {
        setCarregando(false);
      }
    },
    [params, soDisponivel],
  );

  useEffect(() => { void carregar(null); }, [carregar]);

  useEffect(() => {
    if (busca.trim() === (params.get("q") ?? "")) return;
    const t = setTimeout(() => filtrar({ q: busca.trim() }), 350);
    return () => clearTimeout(t);
  }, [busca, params, filtrar]);

  const filtrando = Boolean(params.get("q")) || soDisponivel;

  return (
    <section className="pagina">
      <div className="pagina__topo">
        <h1 className="titulo-pagina">Estoque</h1>
        {podeEntrada && <Link className="botao primario" href="/app/estoque/lancar">Lançar entrada</Link>}
      </div>
      <div className="acoes-linha">
        {podeAjustar && <Link className="botao" href="/app/estoque/lancar?tipo=ajuste">Contar / ajustar</Link>}
        <Link className="botao" href="/app/estoque/movimentos">Histórico</Link>
      </div>
      <div className="filtros">
        <div className="campo">
          <label htmlFor="busca">Buscar</label>
          <input id="busca" type="search" value={busca} onChange={(e) => setBusca(e.target.value)} placeholder="Produto, SKU ou código de barras" maxLength={100} autoComplete="off" />
        </div>
        <label className="caixa">
          <input type="checkbox" checked={soDisponivel} onChange={(e) => filtrar({ disponivel: e.target.checked ? "1" : "" })} />
          Só com disponível para vender
        </label>
      </div>
      <p className="small muted">
        <strong>Físico</strong> é o que está na prateleira; <strong>reservado</strong> está separado para pedidos; <strong>disponível</strong> é o que ainda dá para vender.
      </p>
      <Erro texto={erro} />
      {erro && <button type="button" className="botao" onClick={() => void carregar(null)}>Tentar de novo</button>}
      {itens === null ? (
        !erro && <p className="muted">Carregando…</p>
      ) : itens.length === 0 ? (
        <div className="cartao cartao-vazio">
          {filtrando ? (
            <>
              <p>Nada encontrado com esses filtros.</p>
              <button type="button" className="botao" onClick={() => { setBusca(""); filtrar({ q: "", disponivel: "" }); }}>Limpar filtros</button>
            </>
          ) : (
            <>
              <p>Ainda não há produtos. O estoque aparece aqui depois que você cadastra os produtos.</p>
              <Link className="botao" href="/app/produtos/novo">Cadastrar produto</Link>
            </>
          )}
        </div>
      ) : (
        <ul className="lista" aria-live="polite">
          {itens.map((s) => {
            const opcoes = nomeOpcoes(s.options);
            const disponivel = Number(s.available);
            return (
              <li key={s.variant_id} className="saldo cartao">
                <div className="saldo__nome">
                  <Link href={`/app/produtos/${s.product_id}`}>{s.product_name}</Link>
                  {opcoes && <span className="muted"> · {opcoes}</span>}
                  <span className="small muted saldo__sku">{s.sku}</span>
                </div>
                <dl className="saldo__numeros">
                  <div><dt>Físico</dt><dd>{quantidade(s.on_hand)}</dd></div>
                  <div><dt>Reservado</dt><dd>{quantidade(s.reserved)}</dd></div>
                  <div className={disponivel > 0 ? "" : "saldo__zerado"}><dt>Disponível</dt><dd>{quantidade(s.available)}</dd></div>
                </dl>
                <Link className="small" href={`/app/estoque/movimentos?variante=${s.variant_id}&nome=${encodeURIComponent(opcoes ? `${s.product_name} · ${opcoes}` : s.product_name)}`}>
                  Ver movimentos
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
