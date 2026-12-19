"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { type FormEvent, useCallback, useEffect, useMemo, useState } from "react";

import { Erro } from "@/components/Acesso";
import { LeitorCodigo } from "@/components/painel/LeitorCodigo";
import { usePode } from "@/components/Sessao";
import { api, type Esquemas, ErroApi, mensagemDe } from "@/lib/api";
import {
  adicionar,
  type Caixa,
  centavos,
  type Cotacao,
  deApi,
  descontoEmCentavos,
  descontoParaApi,
  FORMAS,
  itensParaApi,
  type LinhaCarrinho,
  type LinhaPagamento,
  moedaCentavos,
  mudarQuantidade,
  pagamentosParaApi,
  pagamentoVazio,
  paraApi,
  pecas,
  situacaoPagamento,
  textoErroPagamento,
  type TipoDesconto,
  unidadeInteira,
  type Venda,
} from "@/lib/caixa";
import { nomeOpcoes, novaChave } from "@/lib/estoque";
import { formatarDataHora } from "@/lib/formato";

type Achado = Esquemas["CodeLookupOut"];
type Saldo = Esquemas["BalanceOut"];

const GUARDA = "sysordem-pdv-carrinho";

/** ECO-PDV-01. Caixa no celular: abrir com o troco e vender rápido (ler, somar, receber, recibo). */
export default function CaixaPagina() {
  const pode = usePode("caixa.operar");
  const conferir = usePode("caixa.conferir");
  const [caixa, setCaixa] = useState<Caixa | null | undefined>(undefined);
  const [erro, setErro] = useState<string | null>(null);

  const carregar = useCallback(async () => {
    setErro(null);
    try {
      setCaixa(await api<Caixa | null>("GET", "/pos/session"));
    } catch (e) {
      setErro(mensagemDe(e));
    }
  }, []);

  useEffect(() => { if (pode) void carregar(); }, [carregar, pode]);

  if (!pode) {
    return (
      <section className="pagina">
        <h1 className="titulo-pagina">Caixa</h1>
        <div className="cartao"><p>Seu acesso não inclui o caixa. Peça ao dono da loja, se precisar vender no balcão.</p></div>
      </section>
    );
  }
  if (caixa === undefined) {
    return (
      <section className="pagina">
        <h1 className="titulo-pagina">Caixa</h1>
        <Erro texto={erro} />
        {erro ? <button type="button" className="botao" onClick={() => void carregar()}>Tentar de novo</button> : <p className="muted">Carregando…</p>}
      </section>
    );
  }
  if (caixa === null) {
    return (
      <section className="pagina">
        <h1 className="titulo-pagina">Caixa</h1>
        <AbrirCaixa onAberto={setCaixa} />
        {conferir && <Link href="/app/caixa/historico">Caixas anteriores</Link>}
      </section>
    );
  }

  return (
    <section className="pagina">
      <div className="pagina__topo">
        <h1 className="titulo-pagina">Caixa nº {caixa.number}</h1>
        <span className="etiqueta etiqueta--ok">Aberto</span>
      </div>
      <p className="small muted">
        Aberto em {formatarDataHora(caixa.opened_at)} · {caixa.sale_count} {caixa.sale_count === 1 ? "venda" : "vendas"}
      </p>
      <div className="atalhos">
        <Link className="botao" href="/app/caixa/movimento">Sangria ou suprimento</Link>
        <Link className="botao" href="/app/caixa/fechar">Fechar o caixa</Link>
        {conferir && <Link className="botao" href="/app/caixa/historico">Caixas anteriores</Link>}
      </div>
      <VendaRapida onCaixaMudou={() => void carregar()} />
    </section>
  );
}

function AbrirCaixa({ onAberto }: { onAberto: (c: Caixa) => void }) {
  const [troco, setTroco] = useState("");
  const [erro, setErro] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);

  async function abrir(e: FormEvent) {
    e.preventDefault();
    const c = troco.trim() ? centavos(troco) : 0;
    if (c === null) {
      setErro("Troco inicial: valor em reais, ex.: 50,00.");
      return;
    }
    setOcupado(true);
    setErro(null);
    try {
      onAberto(await api<Caixa>("POST", "/pos/session", { opening_amount: paraApi(c) }));
    } catch (x) {
      if (x instanceof ErroApi && x.status === 402) setErro("O caixa não faz parte do plano desta empresa. Fale com a SysOrdem para liberar.");
      else setErro(mensagemDe(x));
      // Outra pessoa abriu antes: mostra o caixa aberto.
      if (x instanceof ErroApi && x.code === "caixa_ja_aberto") {
        const atual = await api<Caixa | null>("GET", "/pos/session").catch(() => null);
        if (atual) onAberto(atual);
      }
    } finally {
      setOcupado(false);
    }
  }

  return (
    <form className="cartao form" onSubmit={(e) => void abrir(e)}>
      <p>O caixa está fechado. Para vender no balcão, abra o caixa com o dinheiro que está na gaveta.</p>
      <div className="campo campo--curto">
        <label htmlFor="troco">Troco inicial (R$)</label>
        <input id="troco" inputMode="decimal" value={troco} onChange={(e) => { setTroco(e.target.value); setErro(null); }} placeholder="0,00" maxLength={12} />
      </div>
      <Erro texto={erro} />
      <button type="submit" className="botao primario" disabled={ocupado}>{ocupado ? "Abrindo…" : "Abrir o caixa"}</button>
    </form>
  );
}

function lerCarrinho(): LinhaCarrinho[] {
  try {
    const v = JSON.parse(sessionStorage.getItem(GUARDA) ?? "[]");
    return Array.isArray(v) ? (v as LinhaCarrinho[]) : [];
  } catch {
    return [];
  }
}

function VendaRapida({ onCaixaMudou }: { onCaixaMudou: () => void }) {
  const router = useRouter();
  const [carrinho, setCarrinho] = useState<LinhaCarrinho[]>([]);
  const [cotacao, setCotacao] = useState<Cotacao | null>(null);
  const [erroCotacao, setErroCotacao] = useState<string | null>(null);
  const [tipoDesconto, setTipoDesconto] = useState<TipoDesconto>("percent");
  const [desconto, setDesconto] = useState("");
  const [pagamentos, setPagamentos] = useState<LinhaPagamento[]>([pagamentoVazio("pix")]);
  const [erro, setErro] = useState<string | null>(null);
  const [aviso, setAviso] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);

  // O carrinho sobrevive a recarregar a página (celular que bloqueou a tela, por exemplo).
  useEffect(() => setCarrinho(lerCarrinho()), []);
  useEffect(() => sessionStorage.setItem(GUARDA, JSON.stringify(carrinho)), [carrinho]);

  // Preço sempre do servidor: cota de novo a cada mudança do carrinho.
  useEffect(() => {
    if (carrinho.length === 0) {
      setCotacao(null);
      setErroCotacao(null);
      return;
    }
    let ativo = true;
    const t = setTimeout(() => {
      api<Cotacao>("POST", "/pricing/quote", { items: itensParaApi(carrinho) })
        .then((c) => { if (ativo) { setCotacao(c); setErroCotacao(null); } })
        .catch((e: unknown) => { if (ativo) setErroCotacao(mensagemDe(e)); });
    }, 250);
    return () => { ativo = false; clearTimeout(t); };
  }, [carrinho]);

  const subtotal = cotacao ? deApi(cotacao.subtotal) : 0;
  const valorDesconto = descontoEmCentavos(subtotal, tipoDesconto, desconto);
  const total = Math.max(0, subtotal - (valorDesconto ?? 0));
  const cotado = cotacao !== null && cotacao.items.length === carrinho.length && !erroCotacao;
  const situacao = situacaoPagamento(pagamentos, total);

  const corpo = useMemo(
    () => ({ items: itensParaApi(carrinho), discount: descontoParaApi(tipoDesconto, desconto), payments: pagamentos }),
    [carrinho, tipoDesconto, desconto, pagamentos],
  );
  // Mesma venda, mesma chave: tocar duas vezes em "Concluir" não vende duas vezes.
  const chave = useMemo(() => novaChave(), [JSON.stringify(corpo)]); // eslint-disable-line react-hooks/exhaustive-deps

  function incluir(item: Omit<LinhaCarrinho, "quantidade">) {
    setErro(null);
    setCarrinho((c) => adicionar(c, item));
    setAviso(`${item.nome}${item.opcoes ? ` · ${item.opcoes}` : ""} na venda.`);
  }

  async function lerCodigo(codigo: string): Promise<boolean> {
    try {
      const a = await api<Achado>("GET", `/catalog/codes/${encodeURIComponent(codigo.trim())}`);
      if (a.variant.status !== "ativo") {
        setErro(`${a.product_name} está inativo: ative no cadastro para vender.`);
        return false;
      }
      incluir({ variante: a.variant.id, nome: a.product_name, opcoes: nomeOpcoes(a.variant.options), codigo, unidade: a.unit });
      return true;
    } catch (e) {
      setAviso(null);
      setErro(e instanceof ErroApi && e.status === 404 ? `Código ${codigo} não encontrado no catálogo.` : mensagemDe(e));
      navigator.vibrate?.([80, 60, 80]);
      return false;
    }
  }

  function preencherFalta(i: number) {
    if (!cotado) {
      setErro("Aguarde o cálculo do total.");
      return; // sem o total, "o que falta" sairia R$ 0,00
    }
    setPagamentos((ps) => {
      const outras = ps.filter((_, j) => j !== i);
      const { falta } = situacaoPagamento(outras, total);
      return ps.map((p, j) => (j === i ? { ...p, valor: paraApi(falta).replace(".", ",") } : p));
    });
  }

  async function concluir() {
    setAviso(null);
    if (!cotado) {
      setErro(erroCotacao ?? "Aguarde o cálculo do total.");
      return;
    }
    if (valorDesconto === null) {
      setErro(tipoDesconto === "percent" ? "Desconto: de 0 a 100%." : "Desconto: valor em reais, ex.: 5,00.");
      return;
    }
    const r = pagamentosParaApi(pagamentos, total);
    if ("erro" in r) {
      setErro(r.erro);
      return;
    }
    setOcupado(true);
    setErro(null);
    try {
      const v = await api<Venda>("POST", "/pos/sales", { ...corpo, payments: r.ok, customer_id: null, notes: null }, { "Idempotency-Key": chave });
      setCarrinho([]);
      setDesconto("");
      setPagamentos([pagamentoVazio("pix")]);
      sessionStorage.removeItem(GUARDA);
      router.push(`/app/caixa/venda/${v.order.id}`);
    } catch (e) {
      if (e instanceof ErroApi) {
        const pagamento = textoErroPagamento(e.code, e.details);
        if (e.code === "saldo_insuficiente" && Array.isArray(e.details)) {
          const nomes = e.details.flatMap((d: { variant_id?: string; available?: string }) => {
            const l = carrinho.find((x) => x.variante === d.variant_id);
            return l ? [`${l.nome}${l.opcoes ? ` · ${l.opcoes}` : ""} (tem ${Number(d.available ?? 0).toLocaleString("pt-BR")})`] : [];
          });
          setErro(nomes.length ? `Sem estoque suficiente: ${nomes.join("; ")}.` : e.message);
        } else setErro(pagamento ?? e.message);
        if (e.code === "caixa_fechado") onCaixaMudou();
      } else setErro(mensagemDe(e));
    } finally {
      setOcupado(false);
    }
  }

  const precoDe = (v: string) => cotacao?.items.find((i) => i.variant_id === v);

  return (
    <>
      <div className="cartao bloco-config">
        <LeitorCodigo rotulo="Código da peça" dica="Leia a etiqueta ou digite o código de barras ou o código interno." onLer={lerCodigo} />
        <BuscaPorNome onEscolher={incluir} />
      </div>
      {aviso && <p className="aviso ok" role="status">{aviso}</p>}

      {carrinho.length === 0 ? (
        <div className="cartao"><p className="muted">Nenhuma peça na venda ainda.</p></div>
      ) : (
        <>
          <ul className="lista" aria-live="polite">
            {carrinho.map((l) => {
              const p = precoDe(l.variante);
              const passo = unidadeInteira(l.unidade) ? 1 : 0.1;
              return (
                <li key={l.variante} className="cartao linha-venda">
                  <div className="linha-venda__nome">
                    <strong>{l.nome}</strong>
                    <span className="small muted">
                      {l.opcoes}
                      {p && ` · ${moedaCentavos(deApi(p.unit_price))}${p.rule !== "varejo" ? ` (${p.rule === "atacado" ? "atacado" : "lista"})` : ""}`}
                    </span>
                  </div>
                  <div className="linha-venda__qtd">
                    <button type="button" className="botao" aria-label={`Tirar uma de ${l.nome}`} onClick={() => setCarrinho((c) => mudarQuantidade(c, l.variante, l.quantidade - passo))}>−</button>
                    <span className="num" aria-label="Quantidade">{l.quantidade.toLocaleString("pt-BR")}</span>
                    <button type="button" className="botao" aria-label={`Mais uma de ${l.nome}`} onClick={() => setCarrinho((c) => mudarQuantidade(c, l.variante, l.quantidade + passo))}>+</button>
                  </div>
                  <span className="num linha-venda__total">{p ? moedaCentavos(deApi(p.total)) : "…"}</span>
                </li>
              );
            })}
          </ul>
          <Erro texto={erroCotacao} />

          <div className="cartao form">
            <div className="totais">
              <span>{pecas(carrinho).toLocaleString("pt-BR")} {pecas(carrinho) === 1 ? "peça" : "peças"}</span>
              <span className="num">{cotacao ? moedaCentavos(subtotal) : "…"}</span>
            </div>
            {cotacao && deApi(cotacao.savings) > 0 && (
              <p className="small muted">Preço de atacado ou lista aplicado: economia de {moedaCentavos(deApi(cotacao.savings))}.</p>
            )}
            <details>
              <summary>Desconto{valorDesconto ? `: ${moedaCentavos(valorDesconto)}` : ""}</summary>
              <div className="form__duas">
                <div className="campo">
                  <label htmlFor="tipo-desconto">Tipo</label>
                  <select id="tipo-desconto" value={tipoDesconto} onChange={(e) => setTipoDesconto(e.target.value as TipoDesconto)}>
                    <option value="percent">Percentual (%)</option>
                    <option value="amount">Valor (R$)</option>
                  </select>
                </div>
                <div className="campo">
                  <label htmlFor="desconto">{tipoDesconto === "percent" ? "Desconto (%)" : "Desconto (R$)"}</label>
                  <input id="desconto" inputMode="decimal" value={desconto} onChange={(e) => { setDesconto(e.target.value); setErro(null); }} maxLength={10} />
                </div>
              </div>
              <p className="small muted">Acima do limite da equipe, só o dono ou um administrador consegue concluir.</p>
            </details>
            <div className="totais totais--grande">
              <span>Total</span>
              <strong className="num">{cotado ? moedaCentavos(total) : "…"}</strong>
            </div>
          </div>

          <div className="cartao form">
            <h2 className="subtitulo">Pagamento</h2>
            {pagamentos.map((p, i) => (
              <LinhaForma
                key={i}
                linha={p}
                podeTirar={pagamentos.length > 1}
                onMuda={(nova) => { setErro(null); setPagamentos((ps) => ps.map((x, j) => (j === i ? nova : x))); }}
                onTirar={() => setPagamentos((ps) => ps.filter((_, j) => j !== i))}
                onFalta={() => preencherFalta(i)}
              />
            ))}
            {pagamentos.length < 5 && (
              <button type="button" className="link-botao" onClick={() => setPagamentos((ps) => [...ps, pagamentoVazio(ps.some((x) => x.forma === "dinheiro") ? "pix" : "dinheiro")])}>
                + Outra forma de pagamento
              </button>
            )}
            {cotado && (
              <p className="small" aria-live="polite">
                {situacao.falta > 0 ? `Falta receber ${moedaCentavos(situacao.falta)}.` : situacao.troco > 0 ? <strong>Troco: {moedaCentavos(situacao.troco)}</strong> : "Pagamento completo."}
              </p>
            )}
            <Erro texto={erro} />
            <button type="button" className="botao primario" disabled={ocupado || !cotado} onClick={() => void concluir()}>
              {ocupado ? "Concluindo…" : `Concluir a venda${cotado ? ` · ${moedaCentavos(total)}` : ""}`}
            </button>
            <button
              type="button"
              className="link-botao"
              onClick={() => {
                if (window.confirm("Limpar a venda? As peças saem da lista.")) {
                  setCarrinho([]);
                  setDesconto("");
                  setPagamentos([pagamentoVazio("pix")]);
                  setErro(null);
                  setAviso(null);
                }
              }}
            >
              Limpar a venda
            </button>
          </div>
        </>
      )}
      {carrinho.length === 0 && <Erro texto={erro} />}
    </>
  );
}

function LinhaForma(props: {
  linha: LinhaPagamento;
  podeTirar: boolean;
  onMuda: (l: LinhaPagamento) => void;
  onTirar: () => void;
  onFalta: () => void;
}) {
  const { linha: l } = props;
  const cartao = l.forma === "cartao_credito" || l.forma === "cartao_debito";
  const muda = <K extends keyof LinhaPagamento>(k: K, v: LinhaPagamento[K]) => props.onMuda({ ...l, [k]: v });
  return (
    <fieldset className="forma-pagamento">
      <div className="form__duas">
        <div className="campo">
          <label>
            Forma
            <select value={l.forma} onChange={(e) => muda("forma", e.target.value as LinhaPagamento["forma"])}>
              {FORMAS.map((f) => <option key={f.valor} value={f.valor}>{f.nome}</option>)}
            </select>
          </label>
        </div>
        <div className="campo">
          <label>
            {l.forma === "dinheiro" ? "Recebido (R$)" : "Valor (R$)"}
            <input inputMode="decimal" value={l.valor} onChange={(e) => muda("valor", e.target.value)} placeholder="0,00" maxLength={12} />
          </label>
        </div>
      </div>
      <div className="atalhos">
        <button type="button" className="link-botao" onClick={props.onFalta}>Valor que falta</button>
        {props.podeTirar && <button type="button" className="link-botao" onClick={props.onTirar}>Tirar esta forma</button>}
      </div>
      {cartao && (
        <details>
          <summary>Dados do comprovante (opcional)</summary>
          <div className="form__duas">
            {l.forma === "cartao_credito" && (
              <div className="campo">
                <label>
                  Parcelas
                  <select value={l.parcelas} onChange={(e) => muda("parcelas", e.target.value)}>
                    {Array.from({ length: 12 }, (_, i) => String(i + 1)).map((n) => <option key={n} value={n}>{n}x</option>)}
                  </select>
                </label>
              </div>
            )}
            <div className="campo">
              <label>
                NSU
                <input value={l.nsu} onChange={(e) => muda("nsu", e.target.value)} maxLength={20} autoComplete="off" />
              </label>
            </div>
            <div className="campo">
              <label>
                Autorização
                <input value={l.autorizacao} onChange={(e) => muda("autorizacao", e.target.value)} maxLength={20} autoComplete="off" />
              </label>
            </div>
          </div>
        </details>
      )}
      {l.forma === "outro" && (
        <div className="campo">
          <label>
            Qual (opcional)
            <input value={l.nota} onChange={(e) => muda("nota", e.target.value)} maxLength={200} placeholder="Ex.: vale-presente" />
          </label>
        </div>
      )}
    </fieldset>
  );
}

function BuscaPorNome({ onEscolher }: { onEscolher: (i: Omit<LinhaCarrinho, "quantidade">) => void }) {
  const podeVerEstoque = usePode("estoque.ver");
  const [busca, setBusca] = useState("");
  const [achados, setAchados] = useState<Saldo[]>([]);

  useEffect(() => {
    const q = busca.trim();
    if (q.length < 2 || !podeVerEstoque) {
      setAchados([]);
      return;
    }
    let ativo = true;
    const t = setTimeout(() => {
      const p = new URLSearchParams({ q, only_available: "true", limit: "8" });
      api<{ items: Saldo[] }>("GET", `/stock/balances?${p}`)
        .then((r) => { if (ativo) setAchados(r.items); })
        .catch(() => { if (ativo) setAchados([]); });
    }, 300);
    return () => { ativo = false; clearTimeout(t); };
  }, [busca, podeVerEstoque]);

  if (!podeVerEstoque) return null;
  return (
    <div className="campo">
      <label htmlFor="busca-peca">Ou procure pelo nome</label>
      <input id="busca-peca" type="search" value={busca} onChange={(e) => setBusca(e.target.value)} placeholder="Ex.: vestido azul" autoComplete="off" maxLength={100} />
      {achados.length > 0 && (
        <ul className="achados">
          {achados.map((s) => (
            <li key={s.variant_id}>
              <button
                type="button"
                onClick={() => {
                  onEscolher({ variante: s.variant_id, nome: s.product_name, opcoes: nomeOpcoes(s.options), codigo: s.sku, unidade: s.unit });
                  setBusca("");
                }}
              >
                <span>{s.product_name}{s.options.length ? ` · ${nomeOpcoes(s.options)}` : ""}</span>
                <span className="small muted">tem {Number(s.available).toLocaleString("pt-BR")}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
