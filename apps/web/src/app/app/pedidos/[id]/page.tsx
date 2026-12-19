"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { type FormEvent, useCallback, useEffect, useState } from "react";

import { Erro } from "@/components/Acesso";
import { usePode } from "@/components/Sessao";
import { api, type Esquemas, ErroApi, mensagemDe } from "@/lib/api";
import { nomeSituacaoTarefa, passosComTarefa, type Tarefa } from "@/lib/expedicao";
import { formatarDataHora } from "@/lib/formato";
import { formatarFone } from "@/lib/loja";
import { moeda, nomeCanal, nomePagamento } from "@/lib/painel";
import {
  cancelarDevolveEstoque,
  type Cobranca,
  FORMAS_RECEBIDAS,
  type FormaRecebida,
  linhaEndereco,
  nomeCobranca,
  nomeSituacao,
  type Passo,
  type Pedido,
  podeDevolver,
  podeSerCancelado,
  proximosPassos,
  quantidade,
  tomSituacao,
  vencido,
} from "@/lib/pedidos";

type Mensagem = Esquemas["WhatsappMessageOut"];

/** "Pix" fica igual; "Cartão de crédito" vira "cartão de crédito" no meio da frase. */
const formaMinuscula = (nome: string) => (nome === "Pix" ? nome : nome.toLowerCase());

/** ECO-PED-02. Pedido com itens, valores, entrega, cliente, pagamentos e histórico, e as ações do momento. */
export default function PedidoDetalhe() {
  const { id } = useParams<{ id: string }>();
  const podeFechar = usePode("pedidos.criar");
  const podeConfirmar = usePode("pedidos.confirmar");
  const podeExpedir = usePode("pedidos.expedir");
  const podeCancelar = usePode("pedidos.cancelar");
  const [pedido, setPedido] = useState<Pedido | null>(null);
  const [cobrancas, setCobrancas] = useState<Cobranca[]>([]);
  const [whatsapp, setWhatsapp] = useState<Mensagem | null>(null);
  const [tarefa, setTarefa] = useState<Tarefa | null>(null);
  const [naoAchado, setNaoAchado] = useState(false);
  const [erro, setErro] = useState<string | null>(null);
  const [aviso, setAviso] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);

  const carregar = useCallback(async () => {
    setErro(null);
    try {
      const caminho = `/orders/${encodeURIComponent(id)}`;
      const [p, c] = await Promise.all([api<Pedido>("GET", caminho), api<Cobranca[]>("GET", `${caminho}/payments`)]);
      setPedido(p);
      setCobrancas(c);
      // A mensagem do WhatsApp muda com a situação; sem telefone do cliente, não há link.
      setWhatsapp(p.customer?.phone ? await api<Mensagem>("GET", `${caminho}/whatsapp`).catch(() => null) : null);
      // Pedido pago anda pela expedição (separar, conferir, romaneio): a tarefa diz onde ele está.
      const naExpedicao = podeExpedir && ["confirmado", "em_separacao", "embalado", "despachado"].includes(p.status);
      setTarefa(naExpedicao ? await api<Tarefa>("GET", `${caminho}/fulfillment`).catch(() => null) : null);
    } catch (e) {
      if (e instanceof ErroApi && (e.status === 404 || e.status === 422)) setNaoAchado(true);
      else setErro(mensagemDe(e));
    }
  }, [id, podeExpedir]);

  useEffect(() => { void carregar(); }, [carregar]);

  /** Executa uma ação, mostra o aviso e recarrega tudo (valores, histórico e mensagem). */
  async function agir(acao: () => Promise<unknown>, sucesso: string): Promise<boolean> {
    setOcupado(true);
    setErro(null);
    setAviso(null);
    try {
      await acao();
      setAviso(sucesso);
      await carregar();
      window.scrollTo({ top: 0, behavior: "smooth" });
      return true;
    } catch (e) {
      setErro(mensagemDe(e));
      // Estado mudou por fora (ex.: pagamento confirmado pelo banco, prazo vencido): mostra o atual.
      if (e instanceof ErroApi && e.status === 409) await carregar();
      return false;
    } finally {
      setOcupado(false);
    }
  }

  if (naoAchado) {
    return (
      <section className="pagina">
        <Link href="/app/pedidos">← Pedidos</Link>
        <div className="cartao cartao-vazio">
          <p>Pedido não encontrado.</p>
          <Link className="botao" href="/app/pedidos">Ver todos os pedidos</Link>
        </div>
      </section>
    );
  }
  if (!pedido) {
    return (
      <section className="pagina">
        <Link href="/app/pedidos">← Pedidos</Link>
        <Erro texto={erro} />
        {erro ? <button type="button" className="botao" onClick={() => void carregar()}>Tentar de novo</button> : <p className="muted">Carregando…</p>}
      </section>
    );
  }

  const base = `/orders/${pedido.id}`;
  const manuais = podeExpedir ? proximosPassos(pedido.status, pedido.delivery.method) : [];
  const passos = tarefa ? passosComTarefa(manuais, pedido.status) : manuais;
  const atrasado = vencido(pedido);

  return (
    <section className="pagina pedido-painel">
      <Link href="/app/pedidos">← Pedidos</Link>
      <div className="pagina__topo">
        <h1 className="titulo-pagina">Pedido nº {pedido.number}</h1>
        <span className={`etiqueta etiqueta--${tomSituacao(pedido.status)}`}>{nomeSituacao(pedido.status)}</span>
      </div>
      <p className="small muted">
        {nomeCanal(pedido.channel)} · feito em {formatarDataHora(pedido.created_at)}
        {pedido.payment_method ? ` · pago com ${formaMinuscula(nomePagamento(pedido.payment_method))}` : ""}
      </p>
      {aviso && <p className="aviso ok" role="status">{aviso}</p>}
      <Erro texto={erro} />

      <AcoesDoMomento
        pedido={pedido}
        atrasado={atrasado}
        ocupado={ocupado}
        podeFechar={podeFechar}
        podeConfirmar={podeConfirmar}
        passos={passos}
        tarefa={tarefa}
        whatsapp={whatsapp}
        onFechar={() => void agir(() => api("POST", `${base}/close`), "Pedido fechado: preço travado e estoque reservado.")}
        onConfirmar={(forma, nota) =>
          agir(() => api("POST", `${base}/confirm`, { payment_method: forma, note: nota || null }), "Pagamento registrado. O pedido foi para a separação.")
        }
        onPasso={(p) => void agir(() => api("POST", `${base}/status`, { to: p.para }), p.feito)}
      />

      <div className="cartao">
        <h2 className="subtitulo">Itens</h2>
        <ul className="pedido-painel__itens">
          {pedido.items.map((i) => (
            <li key={i.variant_id}>
              <span>
                {quantidade(i.quantity)}× {i.product_name}
                {i.options && <span className="small muted"> · {i.options}</span>}
                <span className="small muted"> · SKU {i.sku}</span>
                {i.rule !== "varejo" && <span className="etiqueta">{i.rule === "atacado" ? "Atacado" : "Tabela"}</span>}
              </span>
              <span className="num">{moeda(i.total)}</span>
            </li>
          ))}
        </ul>
        <dl className="pedido-painel__valores">
          <div><dt>Produtos</dt><dd className="num">{moeda(pedido.subtotal)}</dd></div>
          {Number(pedido.discount?.amount ?? 0) > 0 && (
            <div><dt>Desconto</dt><dd className="num">− {moeda(pedido.discount!.amount)}</dd></div>
          )}
          <div><dt>Entrega</dt><dd className="num">{Number(pedido.shipping_amount) > 0 ? moeda(pedido.shipping_amount) : "Grátis"}</dd></div>
          <div className="pedido-painel__total"><dt>Total</dt><dd className="num">{moeda(pedido.total)}</dd></div>
        </dl>
        {pedido.wholesale?.active && (
          <p className="small muted">
            {pedido.wholesale.reached
              ? "Preço de atacado aplicado."
              : `Faltam ${quantidade(pedido.wholesale.missing)} peças para o preço de atacado.`}
          </p>
        )}
      </div>

      <div className="pedido-painel__colunas">
        <div className="cartao">
          <h2 className="subtitulo">Entrega</h2>
          <p>{pedido.delivery.method === "retirada" ? "Retirada na loja" : "Entrega no endereço"}</p>
          {pedido.delivery.address && <p className="small">{linhaEndereco(pedido.delivery.address)}</p>}
        </div>
        <div className="cartao">
          <h2 className="subtitulo">Cliente</h2>
          {pedido.customer ? (
            <>
              <p>{pedido.customer.name}</p>
              <p className="small muted">
                {[pedido.customer.phone && formatarFone(pedido.customer.phone), pedido.customer.email, pedido.customer.document && `CPF ${pedido.customer.document}`]
                  .filter(Boolean)
                  .join(" · ") || "Sem contato informado"}
              </p>
            </>
          ) : (
            <p className="muted">Venda sem cliente identificado.</p>
          )}
        </div>
      </div>

      {pedido.notes && (
        <div className="cartao">
          <h2 className="subtitulo">Observação do pedido</h2>
          <p className="pedido-painel__nota">{pedido.notes}</p>
        </div>
      )}

      {cobrancas.length > 0 && (
        <div className="cartao">
          <h2 className="subtitulo">Pagamentos online</h2>
          <ul className="lista">
            {cobrancas.map((c) => (
              <li key={c.id} className="pedido-painel__cobranca">
                <span>
                  {c.method === "pix" ? "Pix" : `Cartão${c.card ? ` ${c.card.brand} em ${c.card.installments}x` : ""}`} · {nomeCobranca(c.status)}
                  {!c.live_mode && <span className="etiqueta etiqueta--alerta">Teste</span>}
                  <span className="small muted">
                    {" "}· {c.paid_at ? `pago em ${formatarDataHora(c.paid_at)}` : `gerado em ${formatarDataHora(c.created_at)}`}
                    {c.failure_reason ? ` · ${c.failure_reason}` : ""}
                  </span>
                </span>
                <span className="num">{moeda(c.amount)}</span>
                {podeCancelar && podeDevolver(pedido.status, c.status) && (
                  <PedirDevolucao
                    ocupado={ocupado}
                    onPedir={(motivo) => agir(() => api("POST", `${base}/payments/${c.id}/refund`, { reason: motivo }), "Devolução pedida ao Mercado Pago.")}
                  />
                )}
              </li>
            ))}
          </ul>
        </div>
      )}

      <div className="cartao">
        <h2 className="subtitulo">Histórico</h2>
        <ol className="pedido-painel__historico">
          {pedido.history.map((h, n) => (
            <li key={n}>
              <span className="small muted">{formatarDataHora(h.at)}</span>{" "}
              {h.from_status ? `${nomeSituacao(h.from_status)} → ` : ""}
              <strong>{nomeSituacao(h.to_status)}</strong>
              {h.by === null && <span className="small muted"> (pelo sistema)</span>}
              {h.reason && <span className="small"> · {h.reason}</span>}
            </li>
          ))}
        </ol>
      </div>

      {podeCancelar && podeSerCancelado(pedido.status) && (
        <Cancelar
          status={pedido.status}
          ocupado={ocupado}
          onCancelar={(motivo) => agir(() => api("POST", `${base}/cancel`, { reason: motivo }), "Pedido cancelado.")}
        />
      )}
    </section>
  );
}

function AcoesDoMomento(props: {
  pedido: Pedido;
  atrasado: boolean;
  ocupado: boolean;
  podeFechar: boolean;
  podeConfirmar: boolean;
  passos: ReturnType<typeof proximosPassos>;
  tarefa: Tarefa | null;
  whatsapp: Mensagem | null;
  onFechar: () => void;
  onConfirmar: (forma: FormaRecebida, nota: string) => Promise<boolean>;
  onPasso: (passo: Passo) => void;
}) {
  const { pedido, atrasado, ocupado, passos, tarefa, whatsapp } = props;
  const naFila = tarefa && !["despachado", "retirado", "cancelado"].includes(tarefa.status) ? tarefa : null;
  const [forma, setForma] = useState<FormaRecebida>("pix");
  const [nota, setNota] = useState("");
  const aguardando = pedido.status === "aguardando_pagamento";
  const temAlgo = (pedido.status === "rascunho" && props.podeFechar) || (aguardando && props.podeConfirmar) || passos.length > 0 || naFila || whatsapp;
  if (!temAlgo && !aguardando) return null;

  async function confirmar(e: FormEvent) {
    e.preventDefault();
    if (await props.onConfirmar(forma, nota.trim())) setNota("");
  }

  return (
    <div className="cartao pedido-painel__acoes">
      <h2 className="subtitulo">O que fazer agora</h2>
      {pedido.status === "rascunho" && props.podeFechar && (
        <>
          <p className="small">Orçamento: o preço ainda muda e o estoque não está reservado.</p>
          <button type="button" className="botao primario" disabled={ocupado} onClick={props.onFechar}>
            Fechar pedido e reservar estoque
          </button>
        </>
      )}
      {aguardando && (
        <p className={atrasado ? "aviso alerta" : "small"}>
          {atrasado
            ? "O prazo para pagar passou. O pedido será cancelado e o estoque volta para a loja."
            : pedido.expires_at
              ? `Aguardando pagamento até ${formatarDataHora(pedido.expires_at)}. Depois disso, o pedido é cancelado sozinho.`
              : "Aguardando pagamento."}
        </p>
      )}
      {aguardando && props.podeConfirmar && !atrasado && (
        <form className="pedido-painel__confirmar" onSubmit={(e) => void confirmar(e)}>
          <div className="campo">
            <label htmlFor="forma">Recebi o pagamento em</label>
            <select id="forma" value={forma} onChange={(e) => setForma(e.target.value as FormaRecebida)}>
              {FORMAS_RECEBIDAS.map((f) => (
                <option key={f.valor} value={f.valor}>{f.nome}</option>
              ))}
            </select>
          </div>
          <div className="campo">
            <label htmlFor="nota">Anotação <span className="ajuda">(opcional)</span></label>
            <input id="nota" value={nota} onChange={(e) => setNota(e.target.value)} maxLength={200} placeholder="Ex.: comprovante no WhatsApp às 14h" />
          </div>
          <button type="submit" className="botao primario" disabled={ocupado}>Confirmar pagamento recebido</button>
        </form>
      )}
      {naFila && (
        <>
          <p className="small">
            Na expedição: <strong>{nomeSituacaoTarefa(naFila.status)}</strong>
            {naFila.pickup_code && ` · código de retirada ${naFila.pickup_code}`}
          </p>
          <Link className="botao primario" href={`/app/expedicao/${naFila.id}`}>Abrir na expedição</Link>
        </>
      )}
      {passos.length > 0 && (
        <div className="pedido-painel__passos">
          {passos.map((p, n) => (
            <button key={p.para} type="button" className={n === 0 ? "botao primario" : "botao"} disabled={ocupado} onClick={() => props.onPasso(p)}>
              {p.rotulo}
            </button>
          ))}
        </div>
      )}
      {whatsapp && (
        <a className="botao" href={whatsapp.url} target="_blank" rel="noopener noreferrer">
          Falar com o cliente no WhatsApp
        </a>
      )}
    </div>
  );
}

function Cancelar({ status, ocupado, onCancelar }: { status: string; ocupado: boolean; onCancelar: (motivo: string) => Promise<boolean> }) {
  const [aberto, setAberto] = useState(false);
  const [motivo, setMotivo] = useState("");

  async function enviar(e: FormEvent) {
    e.preventDefault();
    if (await onCancelar(motivo.trim())) {
      setAberto(false);
      setMotivo("");
    }
  }

  if (!aberto) {
    return (
      <button type="button" className="botao botao--perigo" onClick={() => setAberto(true)}>
        Cancelar pedido
      </button>
    );
  }
  return (
    <form className="cartao pedido-painel__cancelar" onSubmit={(e) => void enviar(e)}>
      <h2 className="subtitulo">Cancelar pedido</h2>
      <p className="small">
        {cancelarDevolveEstoque(status)
          ? "Os produtos voltam para o estoque. Se foi pago online, a devolução do dinheiro é pedida ao Mercado Pago."
          : "A reserva dos produtos é liberada."}{" "}
        Não dá para desfazer.
      </p>
      <div className="campo">
        <label htmlFor="motivo">Motivo</label>
        <textarea id="motivo" value={motivo} onChange={(e) => setMotivo(e.target.value)} required minLength={3} maxLength={200} />
      </div>
      <div className="pedido-painel__passos">
        <button type="submit" className="botao botao--perigo" disabled={ocupado || motivo.trim().length < 3}>
          Confirmar cancelamento
        </button>
        <button type="button" className="botao" onClick={() => setAberto(false)}>Voltar</button>
      </div>
    </form>
  );
}

function PedirDevolucao({ ocupado, onPedir }: { ocupado: boolean; onPedir: (motivo: string) => Promise<boolean> }) {
  const [aberto, setAberto] = useState(false);
  const [motivo, setMotivo] = useState("");
  if (!aberto) {
    return (
      <button type="button" className="botao" onClick={() => setAberto(true)}>
        Pedir devolução de novo
      </button>
    );
  }
  return (
    <form
      className="pedido-painel__devolucao"
      onSubmit={(e) => {
        e.preventDefault();
        void onPedir(motivo.trim()).then((ok) => ok && setAberto(false));
      }}
    >
      <div className="campo">
        <label htmlFor="motivo-devolucao">Motivo da devolução</label>
        <input id="motivo-devolucao" value={motivo} onChange={(e) => setMotivo(e.target.value)} required minLength={3} maxLength={200} />
      </div>
      <button type="submit" className="botao" disabled={ocupado || motivo.trim().length < 3}>Pedir devolução</button>
    </form>
  );
}
