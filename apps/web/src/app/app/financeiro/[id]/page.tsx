"use client";

import Link from "next/link";
import { useParams, useSearchParams } from "next/navigation";
import { type FormEvent, Suspense, useCallback, useEffect, useMemo, useState } from "react";

import { Erro } from "@/components/Acesso";
import { usePode } from "@/components/Sessao";
import { api, ErroApi, mensagemDe } from "@/lib/api";
import { centavos, paraApi } from "@/lib/caixa";
import { novaChave } from "@/lib/estoque";
import {
  type Conta,
  FORMAS,
  type FormaPagamento,
  hojeISO,
  nomeForma,
  nomeTipo,
  type ParcelaDetalhe,
  situacao,
  textoParcela,
  verboBaixa,
} from "@/lib/financeiro";
import { formatarData, formatarDataHora } from "@/lib/formato";
import { moeda } from "@/lib/painel";

type Acao = { tipo: "baixa" | "vencimento"; parcela: string } | { tipo: "estorno"; pagamento: string } | { tipo: "cancelar" } | null;

/** ECO-FIN-03. Conta com parcelas: pagar ou receber, estornar, mudar vencimento e cancelar. */
export default function ContaPagina() {
  return (
    <Suspense fallback={<p className="muted">Carregando…</p>}>
      <Detalhe />
    </Suspense>
  );
}

function Detalhe() {
  const { id } = useParams<{ id: string }>();
  const params = useSearchParams();
  const ver = usePode("financeiro.ver");
  const lancar = usePode("financeiro.lancar");
  const estornar = usePode("financeiro.estornar");
  const [conta, setConta] = useState<Conta | null>(null);
  const [erro, setErro] = useState<string | null>(null);
  const [aviso, setAviso] = useState<string | null>(params.get("nova") ? "Conta lançada." : null);
  const [acao, setAcao] = useState<Acao>(null);

  const carregar = useCallback(async () => {
    try {
      setConta(await api<Conta>("GET", `/finance/entries/${encodeURIComponent(id)}`));
    } catch (e) {
      setErro(e instanceof ErroApi && e.status === 404 ? "Conta não encontrada." : mensagemDe(e));
    }
  }, [id]);

  useEffect(() => {
    if (ver) void carregar();
  }, [carregar, ver]);

  const voltarPara = `/app/financeiro${conta?.kind === "receber" ? "?tipo=receber" : ""}`;
  const voltar = <Link className="voltar" href={voltarPara}>← Financeiro</Link>;
  if (!ver) {
    return (
      <section className="pagina">
        <Link className="voltar" href="/app">← Início</Link>
        <div className="cartao"><p>O financeiro é só para o dono e os administradores da empresa.</p></div>
      </section>
    );
  }
  if (!conta) {
    return (
      <section className="pagina">
        {voltar}
        {erro ? <Erro texto={erro} /> : <p className="muted">Carregando…</p>}
      </section>
    );
  }

  const hoje = hojeISO();
  const cancelada = conta.cancelled_at !== null;
  const temPagamento = Number(conta.paid_amount) > 0;
  const feito = (texto: string, nova: Conta | null) => {
    setAviso(texto);
    setAcao(null);
    window.scrollTo({ top: 0, behavior: "smooth" }); // o aviso fica no topo
    if (nova) setConta(nova);
    else void carregar();
  };

  return (
    <section className="pagina">
      {voltar}
      <h1 className="titulo-pagina">{conta.description}</h1>
      {aviso && <p className="aviso ok" role="status">{aviso}</p>}
      <Erro texto={erro} />
      <div className="cartao detalhe-conta">
        <p>
          <span className="etiqueta">{nomeTipo(conta.kind)}</span>
          {cancelada && <> <span className="etiqueta">Cancelada</span></>}
        </p>
        <p className="kpi__valor num">{moeda(conta.total)}</p>
        <p className="small muted">
          {conta.kind === "pagar" ? "Pago" : "Recebido"}: {moeda(conta.paid_amount)}
          {conta.party_name ? ` · ${conta.party_name}` : ""}
          {conta.category_name ? ` · ${conta.category_name}` : ""}
          {conta.document ? ` · Doc. ${conta.document}` : ""}
        </p>
        {conta.notes && <p className="small">{conta.notes}</p>}
        <p className="small muted">
          Lançada em {formatarDataHora(conta.created_at)}{conta.created_by_name ? ` por ${conta.created_by_name}` : ""}.
          {cancelada && conta.cancel_reason ? ` Cancelada: ${conta.cancel_reason}.` : ""}
        </p>
      </div>

      <h2 className="bloco__titulo">Parcelas</h2>
      <ul className="lista">
        {conta.installments.map((p) => (
          <ParcelaItem
            key={p.id}
            parcela={p}
            hoje={hoje}
            tipo={conta.kind}
            podeLancar={lancar && !cancelada}
            podeEstornar={estornar}
            acao={acao}
            setAcao={setAcao}
            onFeito={(t) => feito(t, null)}
          />
        ))}
      </ul>

      {estornar && !cancelada && (
        acao?.tipo === "cancelar" ? (
          <Cancelar conta={conta} onFechar={() => setAcao(null)} onFeito={(c) => feito("Conta cancelada.", c)} />
        ) : temPagamento ? (
          <p className="small muted">Para cancelar esta conta, estorne antes os pagamentos lançados.</p>
        ) : (
          <button type="button" className="botao" onClick={() => setAcao({ tipo: "cancelar" })}>Cancelar conta</button>
        )
      )}
    </section>
  );
}

function ParcelaItem(props: {
  parcela: ParcelaDetalhe;
  hoje: string;
  tipo: Conta["kind"];
  podeLancar: boolean;
  podeEstornar: boolean;
  acao: Acao;
  setAcao: (a: Acao) => void;
  onFeito: (texto: string) => void;
}) {
  const { parcela: p, hoje, tipo, podeLancar, podeEstornar, acao, setAcao, onFeito } = props;
  const s = situacao(p, hoje);
  const aberta = p.status === "aberta";
  return (
    <li className="cartao linha-mov">
      <div className="linha-mov__topo">
        <strong>
          {textoParcela(p)} · {moeda(p.amount)} <span className={`etiqueta etiqueta--${s.tom}`}>{s.nome}</span>
        </strong>
        <span className="small muted">
          Vence {formatarData(p.due_date)}
          {aberta && Number(p.paid_amount) > 0 ? ` · falta ${moeda(p.remaining)}` : ""}
        </span>
      </div>
      {p.payments.length > 0 && (
        <ul className="small pagamentos">
          {p.payments.map((g) => (
            <li key={g.id}>
              {g.kind === "estorno" ? (
                <span>Estorno de {moeda(g.amount)} em {formatarData(g.paid_on)}: {g.reason}</span>
              ) : (
                <span className={g.reversed ? "riscado" : undefined}>
                  {tipo === "pagar" ? "Pago" : "Recebido"} {moeda(g.amount)} em {formatarData(g.paid_on)} · {nomeForma(g.method)}
                  {g.note ? ` · ${g.note}` : ""}
                  {g.created_by_name ? ` · ${g.created_by_name}` : ""}
                  {g.reversed ? " (estornado)" : ""}
                </span>
              )}
              {g.kind === "baixa" && !g.reversed && podeEstornar && !(acao?.tipo === "estorno" && acao.pagamento === g.id) && (
                <button type="button" className="link-botao" onClick={() => setAcao({ tipo: "estorno", pagamento: g.id })}>Estornar</button>
              )}
              {acao?.tipo === "estorno" && acao.pagamento === g.id && (
                <Estorno pagamento={g.id} onFechar={() => setAcao(null)} onFeito={() => onFeito("Pagamento estornado.")} />
              )}
            </li>
          ))}
        </ul>
      )}
      {aberta && podeLancar && (
        acao?.tipo === "baixa" && acao.parcela === p.id ? (
          <Baixa parcela={p} tipo={tipo} onFechar={() => setAcao(null)} onFeito={(t) => onFeito(t)} />
        ) : acao?.tipo === "vencimento" && acao.parcela === p.id ? (
          <Vencimento parcela={p} onFechar={() => setAcao(null)} onFeito={() => onFeito("Vencimento alterado.")} />
        ) : (
          <div className="acoes-linha">
            <button type="button" className="botao primario" onClick={() => setAcao({ tipo: "baixa", parcela: p.id })}>{verboBaixa(tipo)}</button>
            <button type="button" className="botao" onClick={() => setAcao({ tipo: "vencimento", parcela: p.id })}>Mudar vencimento</button>
          </div>
        )
      )}
    </li>
  );
}

function Baixa({ parcela, tipo, onFechar, onFeito }: { parcela: ParcelaDetalhe; tipo: Conta["kind"]; onFechar: () => void; onFeito: (t: string) => void }) {
  const [valor, setValor] = useState(parcela.remaining.replace(".", ","));
  const [data, setData] = useState(hojeISO());
  const [forma, setForma] = useState<FormaPagamento>("pix");
  const [nota, setNota] = useState("");
  const [erro, setErro] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);
  const chave = useMemo(() => novaChave(), [valor, data, forma, nota]); // eslint-disable-line react-hooks/exhaustive-deps

  async function enviar(e: FormEvent) {
    e.preventDefault();
    const c = centavos(valor);
    if (c === null || c <= 0) {
      setErro("Informe o valor, ex.: 150,00.");
      return;
    }
    setOcupado(true);
    setErro(null);
    try {
      await api(
        "POST",
        `/finance/installments/${encodeURIComponent(parcela.id)}/payments`,
        { amount: paraApi(c), paid_on: data, method: forma, note: nota.trim() || null },
        { "Idempotency-Key": chave },
      );
      onFeito(`${tipo === "pagar" ? "Pagamento" : "Recebimento"} de ${moeda(paraApi(c))} lançado.`);
    } catch (x) {
      setErro(mensagemDe(x));
      setOcupado(false);
    }
  }

  return (
    <form className="form form--dentro" onSubmit={(e) => void enviar(e)}>
      <div className="form__duas">
        <div className="campo">
          <label htmlFor={`valor-${parcela.id}`}>Valor (R$)</label>
          <input id={`valor-${parcela.id}`} inputMode="decimal" value={valor} onChange={(e) => setValor(e.target.value)} required />
        </div>
        <div className="campo">
          <label htmlFor={`data-${parcela.id}`}>Data</label>
          <input id={`data-${parcela.id}`} type="date" value={data} max={hojeISO()} onChange={(e) => setData(e.target.value)} required />
        </div>
      </div>
      <div className="campo">
        <label htmlFor={`forma-${parcela.id}`}>Forma</label>
        <select id={`forma-${parcela.id}`} value={forma} onChange={(e) => setForma(e.target.value as FormaPagamento)}>
          {FORMAS.map((f) => <option key={f.valor} value={f.valor}>{f.nome}</option>)}
        </select>
      </div>
      <div className="campo">
        <label htmlFor={`nota-${parcela.id}`}>Observação (opcional)</label>
        <input id={`nota-${parcela.id}`} value={nota} onChange={(e) => setNota(e.target.value)} maxLength={200} />
      </div>
      <p className="small muted">Pode ser só uma parte; falta {moeda(parcela.remaining)}.</p>
      <Erro texto={erro} />
      <div className="acoes-linha">
        <button type="submit" className="botao primario" disabled={ocupado}>{ocupado ? "Salvando…" : `Confirmar ${tipo === "pagar" ? "pagamento" : "recebimento"}`}</button>
        <button type="button" className="botao" onClick={onFechar}>Voltar</button>
      </div>
    </form>
  );
}

function Vencimento({ parcela, onFechar, onFeito }: { parcela: ParcelaDetalhe; onFechar: () => void; onFeito: () => void }) {
  const [data, setData] = useState(parcela.due_date);
  const [erro, setErro] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);

  async function enviar(e: FormEvent) {
    e.preventDefault();
    setOcupado(true);
    setErro(null);
    try {
      await api("PATCH", `/finance/installments/${encodeURIComponent(parcela.id)}`, { due_date: data });
      onFeito();
    } catch (x) {
      setErro(mensagemDe(x));
      setOcupado(false);
    }
  }

  return (
    <form className="form form--dentro" onSubmit={(e) => void enviar(e)}>
      <div className="campo">
        <label htmlFor={`venc-${parcela.id}`}>Novo vencimento</label>
        <input id={`venc-${parcela.id}`} type="date" value={data} onChange={(e) => setData(e.target.value)} required />
      </div>
      <Erro texto={erro} />
      <div className="acoes-linha">
        <button type="submit" className="botao primario" disabled={ocupado || data === parcela.due_date}>{ocupado ? "Salvando…" : "Salvar vencimento"}</button>
        <button type="button" className="botao" onClick={onFechar}>Voltar</button>
      </div>
    </form>
  );
}

function Motivo({ titulo, botao, rota, onFechar, onFeito }: { titulo: string; botao: string; rota: string; onFechar: () => void; onFeito: (r: unknown) => void }) {
  const [motivo, setMotivo] = useState("");
  const [erro, setErro] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);

  async function enviar(e: FormEvent) {
    e.preventDefault();
    if (motivo.trim().length < 3) {
      setErro("Escreva o motivo (pelo menos 3 letras).");
      return;
    }
    setOcupado(true);
    setErro(null);
    try {
      onFeito(await api("POST", rota, { reason: motivo.trim() }));
    } catch (x) {
      setErro(mensagemDe(x));
      setOcupado(false);
    }
  }

  return (
    <form className="form form--dentro" onSubmit={(e) => void enviar(e)}>
      <div className="campo">
        <label htmlFor={`motivo-${rota}`}>{titulo}</label>
        <input id={`motivo-${rota}`} value={motivo} onChange={(e) => setMotivo(e.target.value)} maxLength={200} required autoFocus />
      </div>
      <Erro texto={erro} />
      <div className="acoes-linha">
        <button type="submit" className="botao primario" disabled={ocupado}>{ocupado ? "Salvando…" : botao}</button>
        <button type="button" className="botao" onClick={onFechar}>Voltar</button>
      </div>
    </form>
  );
}

function Estorno({ pagamento, onFechar, onFeito }: { pagamento: string; onFechar: () => void; onFeito: () => void }) {
  return (
    <Motivo
      titulo="Motivo do estorno"
      botao="Confirmar estorno"
      rota={`/finance/payments/${encodeURIComponent(pagamento)}/reverse`}
      onFechar={onFechar}
      onFeito={onFeito}
    />
  );
}

function Cancelar({ conta, onFechar, onFeito }: { conta: Conta; onFechar: () => void; onFeito: (c: Conta) => void }) {
  return (
    <div className="cartao">
      <p className="small">A conta e as parcelas continuam no histórico, marcadas como canceladas.</p>
      <Motivo
        titulo="Motivo do cancelamento"
        botao="Cancelar conta"
        rota={`/finance/entries/${encodeURIComponent(conta.id)}/cancel`}
        onFechar={onFechar}
        onFeito={(r) => onFeito(r as Conta)}
      />
    </div>
  );
}
