"use client";

import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useState } from "react";

import { Erro } from "@/components/Acesso";
import { usePode } from "@/components/Sessao";
import { api, mensagemDe } from "@/lib/api";
import {
  FILTROS,
  type Filtro,
  hojeISO,
  type PaginaParcelas,
  type Parcela,
  type Resumo,
  situacao,
  textoParcela,
  type Tipo,
} from "@/lib/financeiro";
import { formatarData } from "@/lib/formato";
import { moeda } from "@/lib/painel";

/** ECO-FIN-01. Contas a pagar e a receber: resumo do que vence e a agenda de parcelas. */
export default function Financeiro() {
  return (
    <Suspense fallback={<p className="muted">Carregando…</p>}>
      <Agenda />
    </Suspense>
  );
}

function Agenda() {
  const pode = usePode("financeiro.ver");
  const lancar = usePode("financeiro.lancar");
  const router = useRouter();
  const caminho = usePathname();
  const params = useSearchParams();
  const tipo: Tipo = params.get("tipo") === "receber" ? "receber" : "pagar";
  const filtro = (FILTROS.find((f) => f.valor === params.get("ver"))?.valor ?? "abertas") as Filtro;
  const [busca, setBusca] = useState(params.get("q") ?? "");
  const [resumo, setResumo] = useState<Resumo | null>(null);
  const [itens, setItens] = useState<Parcela[] | null>(null);
  const [proximo, setProximo] = useState<string | null>(null);
  const [erro, setErro] = useState<string | null>(null);
  const [carregando, setCarregando] = useState(false);
  const hoje = hojeISO();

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
        const p = new URLSearchParams({ limit: "30", kind: tipo, status: filtro });
        const q = params.get("q");
        if (q) p.set("q", q);
        if (cursor) p.set("cursor", cursor);
        const [r, s] = await Promise.all([
          api<PaginaParcelas>("GET", `/finance/installments?${p}`),
          cursor ? Promise.resolve(null) : api<Resumo>("GET", "/finance/summary"),
        ]);
        if (s) setResumo(s);
        setItens((antes) => (cursor && antes ? [...antes, ...r.items] : r.items));
        setProximo(r.next_cursor ?? null);
      } catch (e) {
        setErro(mensagemDe(e));
      } finally {
        setCarregando(false);
      }
    },
    [tipo, filtro, params],
  );

  useEffect(() => {
    if (pode) void carregar(null);
  }, [carregar, pode]);

  useEffect(() => {
    const atual = params.get("q") ?? "";
    if (busca.trim() === atual) return;
    const t = setTimeout(() => filtrar({ q: busca.trim() }), 350);
    return () => clearTimeout(t);
  }, [busca, params, filtrar]);

  if (!pode) {
    return (
      <section className="pagina">
        <Link className="voltar" href="/app">← Início</Link>
        <div className="cartao"><p>O financeiro é só para o dono e os administradores da empresa.</p></div>
      </section>
    );
  }

  const r = resumo?.[tipo];
  const verbo = tipo === "pagar" ? "pago" : "recebido";

  return (
    <section className="pagina">
      <div className="pagina__topo">
        <h1 className="titulo-pagina">Financeiro</h1>
        {lancar && <Link className="botao primario" href={`/app/financeiro/nova?tipo=${tipo}`}>Nova conta</Link>}
      </div>
      <div className="chips" role="group" aria-label="Tipo de conta">
        <button type="button" aria-pressed={tipo === "pagar"} onClick={() => filtrar({ tipo: "" })}>A pagar</button>
        <button type="button" aria-pressed={tipo === "receber"} onClick={() => filtrar({ tipo: "receber" })}>A receber</button>
      </div>
      {r && (
        <div className="kpis">
          <div className={`kpi cartao${Number(r.overdue) > 0 ? " kpi--alerta" : ""}`}>
            <span className="kpi__titulo">Vencido</span>
            <span className="kpi__valor num">{moeda(r.overdue)}</span>
            <span className="kpi__ajuda">{r.overdue_count} {r.overdue_count === 1 ? "parcela" : "parcelas"}</span>
          </div>
          <div className="kpi cartao">
            <span className="kpi__titulo">Vence hoje</span>
            <span className="kpi__valor num">{moeda(r.due_today)}</span>
          </div>
          <div className="kpi cartao">
            <span className="kpi__titulo">Próximos 7 dias</span>
            <span className="kpi__valor num">{moeda(r.next_7_days)}</span>
            <span className="kpi__ajuda">30 dias: {moeda(r.next_30_days)}</span>
          </div>
          <div className="kpi cartao">
            <span className="kpi__titulo">{tipo === "pagar" ? "Pago" : "Recebido"} no mês</span>
            <span className="kpi__valor num">{moeda(r.settled_this_month)}</span>
          </div>
        </div>
      )}
      <div className="filtros">
        <div className="campo">
          <label htmlFor="busca">Buscar</label>
          <input
            id="busca"
            type="search"
            value={busca}
            onChange={(e) => setBusca(e.target.value)}
            placeholder={tipo === "pagar" ? "Descrição, documento ou fornecedor" : "Descrição, documento ou cliente"}
            maxLength={60}
            autoComplete="off"
          />
        </div>
        <div className="campo">
          <label htmlFor="ver">Mostrar</label>
          <select id="ver" value={filtro} onChange={(e) => filtrar({ ver: e.target.value === "abertas" ? "" : e.target.value })}>
            {FILTROS.map((f) => <option key={f.valor} value={f.valor}>{f.nome}</option>)}
          </select>
        </div>
      </div>
      <Erro texto={erro} />
      {erro && (
        <button type="button" className="botao" onClick={() => void carregar(null)}>Tentar de novo</button>
      )}
      {itens === null ? (
        !erro && <p className="muted">Carregando…</p>
      ) : itens.length === 0 ? (
        <div className="cartao cartao-vazio">
          {filtro !== "abertas" || params.get("q") ? (
            <>
              <p>Nenhuma conta com esses filtros.</p>
              <button type="button" className="botao" onClick={() => { setBusca(""); filtrar({ ver: "", q: "" }); }}>
                Limpar filtros
              </button>
            </>
          ) : (
            <>
              <p>
                {tipo === "pagar"
                  ? "Nenhuma conta a pagar em aberto. Lance aluguel, fornecedores e despesas para não perder vencimentos."
                  : "Nenhuma conta a receber em aberto. Lance vendas fiadas ou parceladas para acompanhar quem deve."}
              </p>
              {lancar && <Link className="botao primario" href={`/app/financeiro/nova?tipo=${tipo}`}>Lançar conta</Link>}
            </>
          )}
        </div>
      ) : (
        <ul className="lista" aria-live="polite">
          {itens.map((p) => {
            const s = situacao(p, hoje);
            return (
              <li key={p.id}>
                <Link className="item-pedido cartao" href={`/app/financeiro/${p.entry_id}`}>
                  <span className="item-pedido__titulo">
                    {p.description}
                    <span className={`etiqueta etiqueta--${s.tom}`}>{s.nome}</span>
                  </span>
                  <span className="item-pedido__info small muted">
                    Vence {formatarData(p.due_date)} · {textoParcela(p)}
                    {p.party_name ? ` · ${p.party_name}` : ""}
                    {p.category_name ? ` · ${p.category_name}` : ""}
                    {Number(p.paid_amount) > 0 && p.status === "aberta" ? ` · ${verbo} ${moeda(p.paid_amount)}` : ""}
                  </span>
                  <span className="item-pedido__total num">{moeda(p.status === "aberta" ? p.remaining : p.amount)}</span>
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
