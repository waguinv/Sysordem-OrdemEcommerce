"use client";

import { useCallback, useEffect, useState } from "react";

import { Barras, Bloco, GraficoReceita, LegendaReceita, MapaCalor, Tabela } from "@/components/painel/graficos";
import { useSessao } from "@/components/Sessao";
import { api, type Dashboard, ErroApi, mensagemDe, type PeriodoDashboard } from "@/lib/api";
import { formatarData } from "@/lib/formato";
import { decimal, inteiro, moeda, nomeCanal, nomePagamento, PERIODOS, rotuloDia, variacao } from "@/lib/painel";

type Ind = Dashboard["resumo"]["receita_liquida"];
type Cont = Dashboard["resumo"]["vendas"];

const CHAVE_PERIODO = "eco.periodoPainel";

/** INI-01 · Painel de gestão (DSH-001): o que vendeu, quanto sobrou, o que mudou e o que pede atenção. */
export default function Inicio() {
  const { empresa } = useSessao();
  const [periodo, setPeriodo] = useState<PeriodoDashboard>("30d");
  const [dados, setDados] = useState<Dashboard | null>(null);
  const [erro, setErro] = useState<string | null>(null);
  const [semAcesso, setSemAcesso] = useState(false);
  const [carregando, setCarregando] = useState(true);

  useEffect(() => {
    const salvo = localStorage.getItem(CHAVE_PERIODO);
    if (PERIODOS.some((p) => p.valor === salvo)) setPeriodo(salvo as PeriodoDashboard);
  }, []);

  const carregar = useCallback(async (p: PeriodoDashboard) => {
    setCarregando(true);
    try {
      setDados(await api<Dashboard>("GET", `/dashboard?periodo=${p}`));
      setErro(null);
    } catch (e) {
      if (e instanceof ErroApi && e.status === 403) setSemAcesso(true);
      else setErro(mensagemDe(e));
    } finally {
      setCarregando(false);
    }
  }, []);

  useEffect(() => { void carregar(periodo); }, [carregar, periodo]);

  function escolher(p: PeriodoDashboard) {
    localStorage.setItem(CHAVE_PERIODO, p);
    setPeriodo(p);
  }

  if (semAcesso) {
    return (
      <section className="cartao">
        <h1 className="titulo-pagina">Olá!</h1>
        <p className="muted">Seu papel nesta empresa não inclui os números de vendas. Fale com o dono da empresa se precisar deles.</p>
      </section>
    );
  }

  return (
    <div className="dash">
      <header className="dash__topo">
        <div>
          <h1 className="titulo-pagina">Painel de gestão</h1>
          <p className="small muted">
            {dados
              ? `${formatarData(dados.inicio)} a ${formatarData(dados.fim)} · variações contra ${formatarData(dados.inicio_anterior)} a ${formatarData(dados.fim_anterior)}`
              : empresa?.name}
          </p>
        </div>
        <button type="button" className="botao" onClick={() => void carregar(periodo)} disabled={carregando}>
          {carregando ? "Atualizando…" : "Atualizar"}
        </button>
      </header>

      <div className="periodos" role="group" aria-label="Período">
        {PERIODOS.map((p) => (
          <button key={p.valor} type="button" aria-pressed={periodo === p.valor} onClick={() => escolher(p.valor)}>
            {p.nome}
          </button>
        ))}
      </div>

      {erro && (
        <div className="aviso erro" role="alert">
          {erro}{" "}
          <button type="button" className="link-botao" onClick={() => void carregar(periodo)}>Tentar de novo</button>
        </div>
      )}
      {!dados && !erro && <p className="muted">Carregando os números…</p>}
      {dados && <Conteudo d={dados} />}
    </div>
  );
}

function Conteudo({ d }: { d: Dashboard }) {
  const r = d.resumo;
  const mensal = d.periodo === "12m";
  const semVendas = r.vendas.valor === 0 && (r.vendas.anterior ?? 0) === 0;
  const pontos = d.por_dia.map((p) => ({ dia: p.dia, receita: Number(p.receita), anterior: Number(p.receita_anterior), vendas: p.vendas }));

  return (
    <>
      <Atencao d={d} />

      <section className="kpis" aria-label="Indicadores principais">
        <Kpi destaque titulo="Receita líquida" ind={r.receita_liquida} ajuda="Vendas menos descontos, sem frete." />
        <KpiContagem titulo="Vendas" c={r.vendas} />
        <Kpi titulo="Ticket médio" ind={r.ticket_medio} ajuda="Receita líquida ÷ vendas." />
        {r.margem_estimada ? (
          <Kpi
            titulo="Margem estimada"
            ind={r.margem_estimada}
            extra={r.margem_pct !== null && r.margem_pct !== undefined ? `${decimal(r.margem_pct)}% da receita` : undefined}
            ajuda={
              r.custo_cobertura_pct !== null && r.custo_cobertura_pct !== undefined && r.custo_cobertura_pct < 100
                ? `Considera só ${decimal(r.custo_cobertura_pct)}% das vendas, as que têm custo cadastrado.`
                : "Receita menos o custo dos produtos. Não é lucro contábil."
            }
          />
        ) : (
          <Kpi titulo="Faturamento bruto" ind={r.faturamento_bruto} ajuda="Soma dos itens antes do desconto." />
        )}
        <KpiContagem titulo="Clientes atendidos" c={r.clientes} />
        <Kpi titulo="Descontos dados" ind={r.descontos} menorMelhor />
        {r.custo && <Kpi titulo="Custo dos produtos" ind={r.custo} menorMelhor />}
        <KpiContagem titulo="Cancelamentos" c={r.cancelamentos} menorMelhor extra={`${moeda(r.valor_cancelado)} cancelados`} />
      </section>

      {semVendas ? (
        <section className="cartao vazio-grande">
          <h2 className="bloco__titulo">Ainda não há vendas neste período</h2>
          <p className="muted">Assim que os pedidos forem confirmados, os gráficos aparecem aqui. Experimente um período maior.</p>
        </section>
      ) : (
        <>
          <Bloco
            titulo={mensal ? "Receita líquida por mês" : "Receita líquida por dia"}
            sub="Linha tracejada: mesmo intervalo do período anterior."
            legenda={<LegendaReceita />}
            tabela={
              <Tabela
                colunas={[mensal ? "Mês" : "Dia", "Receita", "Vendas", "Anterior"]}
                linhas={d.por_dia.map((p) => [rotuloDia(p.dia, mensal), moeda(p.receita), p.vendas, moeda(p.receita_anterior)])}
              />
            }
          >
            <GraficoReceita pontos={pontos} mensal={mensal} />
          </Bloco>

          <div className="dash__duas">
            <Bloco titulo="Vendas por canal" tabela={<TabelaFatias f={d.por_canal} nome={nomeCanal} />}>
              <Barras
                vazio="Sem vendas no período."
                itens={d.por_canal.map((f) => ({ nome: nomeCanal(f.chave), valor: Number(f.receita), texto: moeda(f.receita), detalhe: `${inteiro(f.vendas)} vendas · ${participacao(f.receita, r.receita_liquida.valor)}` }))}
              />
            </Bloco>
            <Bloco titulo="Formas de pagamento" tabela={<TabelaFatias f={d.por_pagamento} nome={nomePagamento} />}>
              <Barras
                vazio="Sem vendas no período."
                itens={d.por_pagamento.map((f) => ({ nome: nomePagamento(f.chave), valor: Number(f.receita), texto: moeda(f.receita), detalhe: `${inteiro(f.vendas)} vendas · ${participacao(f.receita, r.receita_liquida.valor)}` }))}
              />
            </Bloco>
          </div>

          <div className="dash__duas">
            <Bloco
              titulo="Produtos que mais vendem"
              sub="Por receita no período."
              tabela={
                <Tabela
                  colunas={["Produto", "Qtd.", "Receita", "Margem"]}
                  linhas={d.produtos_top.map((p) => [p.nome, decimal(p.quantidade), moeda(p.receita), p.margem_pct === null || p.margem_pct === undefined ? "—" : `${decimal(p.margem_pct)}%`])}
                />
              }
            >
              <Barras
                vazio="Sem vendas no período."
                itens={d.produtos_top.map((p) => ({
                  nome: p.nome,
                  valor: Number(p.receita),
                  texto: moeda(p.receita),
                  detalhe: `${decimal(p.quantidade)} vendidos${p.margem_pct === null || p.margem_pct === undefined ? "" : ` · margem ${decimal(p.margem_pct)}%`}`,
                }))}
              />
            </Bloco>
            <Bloco
              titulo="Quando você mais vende"
              sub="Vendas por dia da semana e hora."
              tabela={
                <Tabela
                  colunas={["Dia", "Hora", "Vendas"]}
                  linhas={d.calor_semana_hora.map((c) => [["Dom", "Seg", "Ter", "Qua", "Qui", "Sex", "Sáb"][c.dia_semana]!, `${c.hora}h`, c.vendas])}
                />
              }
            >
              <MapaCalor celulas={d.calor_semana_hora} />
            </Bloco>
          </div>
        </>
      )}

      <Operacao d={d} />
      {d.estoque && <Estoque e={d.estoque} />}

      <p className="small muted nota-rodape">
        Venda é o pedido confirmado (pago) ou adiante, pela data em que foi criado. Margem estimada não é lucro contábil:
        não desconta impostos, taxas e despesas. Contas a pagar e a receber entram com o módulo financeiro.
        Atualizado em {new Date(d.atualizado_em).toLocaleString("pt-BR", { timeZone: "America/Sao_Paulo" })}.
      </p>
    </>
  );
}

function participacao(parte: string, total: string): string {
  const t = Number(total);
  return t > 0 ? `${decimal((Number(parte) / t) * 100)}% do total` : "—";
}

function TabelaFatias({ f, nome }: { f: Dashboard["por_canal"]; nome: (k: string) => string }) {
  return <Tabela colunas={["Nome", "Receita", "Vendas"]} linhas={f.map((x) => [nome(x.chave), moeda(x.receita), x.vendas])} />;
}

function Delta({ pct, menorMelhor }: { pct: number | null | undefined; menorMelhor?: boolean }) {
  const v = variacao(pct, menorMelhor);
  return (
    <span className={`delta ${v.tendencia}`} title={v.texto}>
      {v.seta && <span aria-hidden>{v.seta} </span>}
      <span aria-hidden>{v.curto}</span>
      <span className="sr-only">{v.texto}</span>
    </span>
  );
}

function Kpi(p: { titulo: string; ind: Ind; destaque?: boolean; menorMelhor?: boolean; ajuda?: string; extra?: string }) {
  return (
    <article className={`cartao kpi${p.destaque ? " kpi--destaque" : ""}`}>
      <h2 className="kpi__titulo">{p.titulo}</h2>
      <p className="kpi__valor num">{moeda(p.ind.valor)}</p>
      {p.extra && <p className="small kpi__extra">{p.extra}</p>}
      <Delta pct={p.ind.comparacao.variacao_pct} menorMelhor={p.menorMelhor} />
      {p.ajuda && <p className="kpi__ajuda">{p.ajuda}</p>}
    </article>
  );
}

function KpiContagem(p: { titulo: string; c: Cont; menorMelhor?: boolean; extra?: string }) {
  return (
    <article className="cartao kpi">
      <h2 className="kpi__titulo">{p.titulo}</h2>
      <p className="kpi__valor num">{inteiro(p.c.valor)}</p>
      {p.extra && <p className="small kpi__extra">{p.extra}</p>}
      <Delta pct={p.c.variacao_pct} menorMelhor={p.menorMelhor} />
    </article>
  );
}

/** Frases curtas do que pede ação agora, das mais urgentes para as menos. */
function Atencao({ d }: { d: Dashboard }) {
  const itens: { nivel: "alerta" | "info"; texto: string }[] = [];
  const o = d.operacao;
  const e = d.estoque;
  if (e && e.negativas > 0) itens.push({ nivel: "alerta", texto: `${inteiro(e.negativas)} ${e.negativas === 1 ? "item está" : "itens estão"} com estoque negativo: confira as entradas.` });
  const acabando = e?.criticos.filter((c) => Number(c.saldo) <= 0 || (c.dias_de_cobertura ?? 99) < 7) ?? [];
  if (acabando.length) itens.push({ nivel: "alerta", texto: `${inteiro(acabando.length)} ${acabando.length === 1 ? "produto que vende bem acaba" : "produtos que vendem bem acabam"} em menos de 7 dias.` });
  if (o.a_separar + o.em_separacao > 0) itens.push({ nivel: "info", texto: `${inteiro(o.a_separar + o.em_separacao)} pedidos pagos esperando separação.` });
  if (o.prontos_para_envio > 0) itens.push({ nivel: "info", texto: `${inteiro(o.prontos_para_envio)} pedidos embalados prontos para enviar.` });
  if (o.aguardando_pagamento > 0) itens.push({ nivel: "info", texto: `${inteiro(o.aguardando_pagamento)} pedidos aguardando pagamento.` });
  if (itens.length === 0) return null;
  return (
    <section className="cartao atencao" aria-label="O que pede atenção">
      <h2 className="bloco__titulo">O que pede atenção</h2>
      <ul>
        {itens.map((i) => (
          <li key={i.texto} className={i.nivel}>
            <span className="atencao__icone" aria-hidden>{i.nivel === "alerta" ? "!" : "i"}</span>
            <span className="sr-only">{i.nivel === "alerta" ? "Alerta: " : "Aviso: "}</span>
            {i.texto}
          </li>
        ))}
      </ul>
    </section>
  );
}

function Operacao({ d }: { d: Dashboard }) {
  const o = d.operacao;
  const blocos = [
    { n: o.aguardando_pagamento, t: "Aguardando pagamento" },
    { n: o.a_separar, t: "A separar" },
    { n: o.em_separacao, t: "Em separação" },
    { n: o.prontos_para_envio, t: "Prontos para enviar" },
    { n: o.caixas_abertos, t: o.caixas_abertos === 1 ? "Caixa aberto" : "Caixas abertos" },
  ];
  return (
    <Bloco titulo="Operação agora" sub="Situação neste momento, não depende do período.">
      <div className="fluxo">
        {blocos.map((b) => (
          <div key={b.t} className="fluxo__etapa">
            <span className="fluxo__n num">{inteiro(b.n)}</span>
            <span className="small muted">{b.t}</span>
          </div>
        ))}
      </div>
      <p className="small muted">
        {o.tempo_medio_despacho_h === null || o.tempo_medio_despacho_h === undefined
          ? "Tempo médio até o despacho: sem pedidos despachados no período."
          : `Tempo médio do pedido até o despacho: ${tempo(o.tempo_medio_despacho_h)}.`}
      </p>
    </Bloco>
  );
}

const tempo = (h: number) => (h < 48 ? `${decimal(h)} h` : `${decimal(h / 24)} dias`);

function Estoque({ e }: { e: NonNullable<Dashboard["estoque"]> }) {
  return (
    <Bloco
      titulo="Estoque"
      sub={`Críticos: mais vendidos com menos de 14 dias de estoque no ritmo atual.`}
      tabela={
        e.criticos.length > 0 && (
          <Tabela
            colunas={["Produto", "Saldo", "Vendidos", "Dura"]}
            linhas={e.criticos.map((c) => [c.nome, decimal(c.saldo), decimal(c.vendidos_periodo), cobertura(c)])}
          />
        )
      }
    >
      <div className="fluxo">
        <div className="fluxo__etapa"><span className="fluxo__n num">{inteiro(e.variantes_ativas)}</span><span className="small muted">Itens ativos</span></div>
        <div className="fluxo__etapa"><span className="fluxo__n num">{inteiro(e.zeradas)}</span><span className="small muted">Zerados</span></div>
        <div className="fluxo__etapa"><span className={`fluxo__n num${e.negativas ? " ruim" : ""}`}>{inteiro(e.negativas)}</span><span className="small muted">Negativos</span></div>
        {e.valor_em_estoque && (
          <div className="fluxo__etapa"><span className="fluxo__n num">{moeda(e.valor_em_estoque)}</span><span className="small muted">Valor em estoque (custo)</span></div>
        )}
      </div>
      {e.criticos.length === 0 ? (
        <p className="small muted">Nenhum item crítico: os mais vendidos têm estoque para mais de 14 dias.</p>
      ) : (
        <ul className="criticos">
          {e.criticos.map((c) => (
            <li key={c.nome}>
              <span className="criticos__nome">{c.nome}</span>
              <span className={`selo-status ${Number(c.saldo) <= 0 ? "ruim" : "atencao"}`}>{cobertura(c)}</span>
              <span className="small muted">Saldo {decimal(c.saldo)} · {decimal(c.vendidos_periodo)} vendidos no período</span>
            </li>
          ))}
        </ul>
      )}
    </Bloco>
  );
}

function cobertura(c: NonNullable<Dashboard["estoque"]>["criticos"][number]): string {
  if (Number(c.saldo) <= 0) return "Esgotado";
  if (c.dias_de_cobertura === null || c.dias_de_cobertura === undefined) return "—";
  return c.dias_de_cobertura < 1 ? "Acaba hoje" : `Dura ~${decimal(c.dias_de_cobertura)} dias`;
}
