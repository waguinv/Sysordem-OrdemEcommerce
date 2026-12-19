"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { type FormEvent, useCallback, useEffect, useState } from "react";

import { Erro } from "@/components/Acesso";
import { LeitorCodigo } from "@/components/painel/LeitorCodigo";
import { usePode, useSessao } from "@/components/Sessao";
import { api, ErroApi, mensagemDe } from "@/lib/api";
import {
  type ConfigExpedicao,
  faltaLer,
  feitoNaEtapa,
  type FormVolume,
  type ItemTarefa,
  MOTIVOS_FALTA,
  type MotivoFalta,
  nomeItemTarefa,
  nomeMotivoFalta,
  nomeSituacaoTarefa,
  posse,
  progresso,
  qtd,
  quantidadeLeitura,
  type Tarefa,
  tomTarefa,
  type VolumeApi,
  volumesParaApi,
  volumeVazio,
} from "@/lib/expedicao";
import { formatarDataHora } from "@/lib/formato";

/** ECO-EXP-02. Uma tarefa de expedição: separar, conferir, registrar falta, decidir e fechar os volumes. */
export default function TarefaExpedicao() {
  const { id } = useParams<{ id: string }>();
  const sessao = useSessao();
  const podeExpedir = usePode("pedidos.expedir");
  const podeDecidir = usePode("pedidos.cancelar");
  const [tarefa, setTarefa] = useState<Tarefa | null>(null);
  const [leituraObrigatoria, setLeituraObrigatoria] = useState(true);
  const [naoAchada, setNaoAchada] = useState(false);
  const [erro, setErro] = useState<string | null>(null);
  const [aviso, setAviso] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);
  const base = `/fulfillment/tasks/${encodeURIComponent(id)}`;

  const carregar = useCallback(async () => {
    try {
      const [t, c] = await Promise.all([
        api<Tarefa>("GET", base),
        api<ConfigExpedicao>("GET", "/fulfillment-settings").catch(() => null),
      ]);
      setTarefa(t);
      if (c) setLeituraObrigatoria(c.scan_required);
    } catch (e) {
      if (e instanceof ErroApi && (e.status === 404 || e.status === 422)) setNaoAchada(true);
      else setErro(mensagemDe(e));
    }
  }, [base]);

  useEffect(() => { if (podeExpedir) void carregar(); }, [carregar, podeExpedir]);

  /** Executa a ação, mostra a tarefa que o servidor devolveu e, se o estado mudou por fora, recarrega. */
  async function agir(caminho: string, corpo: unknown, sucesso: string | null): Promise<boolean> {
    setOcupado(true);
    setErro(null);
    setAviso(null);
    try {
      setTarefa(await api<Tarefa>("POST", `${base}${caminho}`, corpo));
      if (sucesso) setAviso(sucesso);
      return true;
    } catch (e) {
      setErro(mensagemDe(e));
      navigator.vibrate?.([80, 60, 80]);
      if (e instanceof ErroApi && e.status === 409 && e.code !== "item_errado" && e.code !== "quantidade_excedida") {
        await carregar();
      }
      return false;
    } finally {
      setOcupado(false);
    }
  }

  const voltar = <Link href="/app/expedicao">← Expedição</Link>;
  if (!podeExpedir) {
    return (
      <section className="pagina">
        {voltar}
        <div className="cartao"><p>Seu acesso não inclui a expedição.</p></div>
      </section>
    );
  }
  if (naoAchada) {
    return (
      <section className="pagina">
        {voltar}
        <div className="cartao cartao-vazio">
          <p>Tarefa não encontrada.</p>
          <Link className="botao" href="/app/expedicao">Ver a fila</Link>
        </div>
      </section>
    );
  }
  if (!tarefa) {
    return (
      <section className="pagina">
        {voltar}
        <Erro texto={erro} />
        {erro ? <button type="button" className="botao" onClick={() => void carregar()}>Tentar de novo</button> : <p className="muted">Carregando…</p>}
      </section>
    );
  }

  const minha = posse(tarefa, sessao.usuario.id);
  const lendo = minha === "comigo";
  const etapaSeparar = tarefa.status === "a_separar" || tarefa.status === "separando";
  const p = progresso(tarefa);

  return (
    <section className="pagina">
      {voltar}
      <div className="pagina__topo">
        <h1 className="titulo-pagina">Pedido nº {tarefa.order_number}</h1>
        <span className={`etiqueta etiqueta--${tomTarefa(tarefa.status)}`}>{nomeSituacaoTarefa(tarefa.status)}</span>
      </div>
      <p className="small muted">
        {tarefa.customer_name ?? "Sem cliente"} · {tarefa.delivery_method === "retirada" ? "Retirada na loja" : "Entrega"} ·{" "}
        <Link href={`/app/pedidos/${tarefa.order_id}`}>Ver o pedido</Link>
      </p>
      <Erro texto={erro} />
      {aviso && <p className="aviso ok" role="status">{aviso}</p>}

      {minha === "livre" && (
        <button
          type="button"
          className="botao primario"
          disabled={ocupado}
          onClick={() =>
            void agir(etapaSeparar ? "/start-picking" : "/start-checking", { take_over: false }, null)
          }
        >
          {etapaSeparar ? "Começar a separar" : "Começar a conferir"}
        </button>
      )}

      {minha === "outra" && (
        <div className="cartao bloco-config">
          <p>Outra pessoa está {tarefa.status === "separando" ? "separando" : "conferindo"} este pedido.</p>
          <button
            type="button"
            className="botao"
            disabled={ocupado}
            onClick={() => {
              if (window.confirm("Assumir a tarefa? A outra pessoa deixa de poder ler e isso fica registrado.")) {
                void agir(tarefa.status === "separando" ? "/start-picking" : "/start-checking", { take_over: true }, "Tarefa assumida.");
              }
            }}
          >
            Assumir a tarefa
          </button>
        </div>
      )}

      {lendo && (
        <Leitura
          etapa={tarefa.status === "separando" ? "separar" : "conferir"}
          ocupado={ocupado}
          onLer={(codigo, quantidade) => agir("/scans", { code: codigo, quantity: quantidade }, `Lido: ${codigo}`)}
        />
      )}

      {tarefa.status !== "cancelado" && (
        <p className="small" aria-live="polite">
          <strong>{qtd(p.feito)} de {qtd(p.total)}</strong> {p.total === 1 ? "peça" : "peças"}{" "}
          {tarefa.status === "a_conferir" || tarefa.status === "conferindo" ? "conferidas" : "separadas"}
          {tarefa.wrong_scans > 0 && ` · ${tarefa.wrong_scans} ${tarefa.wrong_scans === 1 ? "leitura errada" : "leituras erradas"}`}
        </p>
      )}

      <ul className="lista">
        {tarefa.items.map((i) => (
          <li key={i.id}>
            <LinhaItem
              item={i}
              situacao={tarefa.status}
              lendo={lendo}
              manual={!leituraObrigatoria}
              ocupado={ocupado}
              onConfirmar={(q) => agir(`/items/${i.id}/confirm`, { quantity: q }, "Item confirmado sem leitura.")}
              onFalta={(q, motivo, nota) =>
                agir("/shortages", { item_id: i.id, quantity: q, reason: motivo, note: nota || null }, "Falta registrada.")
              }
            />
          </li>
        ))}
      </ul>

      {lendo && tarefa.status === "separando" && (
        <button
          type="button"
          className="botao primario"
          disabled={ocupado || !p.completo}
          onClick={() => void agir("/finish-picking", undefined, "Separação terminada.")}
        >
          Terminar a separação
        </button>
      )}
      {lendo && tarefa.status === "separando" && !p.completo && (
        <p className="small muted">Leia todas as peças ou registre a falta para terminar.</p>
      )}

      {lendo && tarefa.status === "conferindo" && (
        <>
          <FecharVolumes
            completo={p.completo}
            ocupado={ocupado}
            onFechar={(volumes) => agir("/pack", { packages: volumes }, "Pedido embalado.")}
          />
          <DevolverSeparacao ocupado={ocupado} onDevolver={(motivo) => agir("/return-to-picking", { reason: motivo }, "Pedido voltou para a separação.")} />
        </>
      )}

      {tarefa.status === "com_falta" && (
        <Faltas tarefa={tarefa} podeDecidir={podeDecidir} ocupado={ocupado} onDecidir={(decisao, motivo) =>
          agir("/decision", { decision: decisao, reason: motivo }, decisao === "cancelar_pedido" ? "Pedido cancelado." : "O pedido volta para a separação quando as peças chegarem.")
        } />
      )}

      {tarefa.status === "embalado" && <Embalado tarefa={tarefa} />}

      {(tarefa.status === "despachado" || tarefa.status === "retirado") && tarefa.finished_at && (
        <p className="small muted">
          {tarefa.status === "retirado" ? "Retirado pelo cliente" : "Saiu no romaneio"} em {formatarDataHora(tarefa.finished_at)}.
        </p>
      )}
      {tarefa.status === "cancelado" && (
        <p className="small muted">Tarefa cancelada junto com o pedido (ou entregue no balcão antes de separar).</p>
      )}
    </section>
  );
}

function Leitura(props: {
  etapa: "separar" | "conferir";
  ocupado: boolean;
  onLer: (codigo: string, quantidade: string) => Promise<boolean>;
}) {
  const [quantidade, setQuantidade] = useState("1");
  const [erro, setErro] = useState<string | null>(null);
  return (
    <div className="cartao bloco-config">
      <LeitorCodigo
        rotulo={props.etapa === "separar" ? "Código da peça separada" : "Código da peça conferida"}
        dica="Código de barras, código interno ou SKU da etiqueta."
        ocupado={props.ocupado}
        onLer={async (codigo) => {
          const q = quantidadeLeitura(quantidade);
          if (!q) {
            setErro("Peças por leitura: número maior que zero.");
            return false;
          }
          setErro(null);
          const ok = await props.onLer(codigo, q);
          if (ok && q !== "1") setQuantidade("1");
          return ok;
        }}
      />
      <div className="campo campo--curto">
        <label htmlFor="pecas-leitura">Peças por leitura</label>
        <input id="pecas-leitura" inputMode="decimal" value={quantidade} onChange={(e) => setQuantidade(e.target.value)} maxLength={8} />
        <span className="ajuda">Leia uma peça por vez, ou digite quantas peças iguais está lendo de uma vez.</span>
      </div>
      <Erro texto={erro} />
    </div>
  );
}

function LinhaItem(props: {
  item: ItemTarefa;
  situacao: string;
  lendo: boolean;
  manual: boolean;
  ocupado: boolean;
  onConfirmar: (quantidade: string) => Promise<boolean>;
  onFalta: (quantidade: string, motivo: MotivoFalta, nota: string) => Promise<boolean>;
}) {
  const { item: i, situacao, lendo } = props;
  const [falta, setFalta] = useState(false);
  const resta = faltaLer(i, situacao);
  const feito = feitoNaEtapa(i, situacao);
  const codigos = [i.barcode, i.sku && `SKU ${i.sku}`, i.internal_code].filter(Boolean).join(" · ");
  return (
    <div className={`cartao linha-mov ${resta === 0 ? "linha-mov--ok" : ""}`}>
      <div className="linha-mov__topo">
        <strong>{nomeItemTarefa(i)}</strong>
        <span className="small muted">{codigos}</span>
      </div>
      <span className="small">
        {qtd(feito)} de {qtd(i.quantity)}
        {Number(i.short) > 0 && ` · falta registrada: ${qtd(i.short)}`}
        {resta === 0 && " ✓"}
      </span>
      {lendo && resta > 0 && props.manual && (
        <button type="button" className="botao" disabled={props.ocupado} onClick={() => void props.onConfirmar(String(resta))}>
          Confirmar {qtd(resta)} sem ler
        </button>
      )}
      {lendo && situacao === "separando" && resta > 0 && (
        falta ? (
          <FormFalta maximo={resta} ocupado={props.ocupado} onCancelar={() => setFalta(false)} onSalvar={async (q, m, n) => {
            const ok = await props.onFalta(q, m, n);
            if (ok) setFalta(false);
          }} />
        ) : (
          <button type="button" className="link-botao" onClick={() => setFalta(true)}>Registrar falta</button>
        )
      )}
    </div>
  );
}

function FormFalta(props: {
  maximo: number;
  ocupado: boolean;
  onCancelar: () => void;
  onSalvar: (quantidade: string, motivo: MotivoFalta, nota: string) => Promise<void>;
}) {
  const [quantidade, setQuantidade] = useState(String(props.maximo));
  const [motivo, setMotivo] = useState<MotivoFalta>("sem_saldo");
  const [nota, setNota] = useState("");
  const [erro, setErro] = useState<string | null>(null);

  function salvar(e: FormEvent) {
    e.preventDefault();
    const q = quantidadeLeitura(quantidade);
    if (!q || Number(q) > props.maximo) {
      setErro(`Quantidade de 1 a ${qtd(props.maximo)}.`);
      return;
    }
    setErro(null);
    void props.onSalvar(q, motivo, nota.trim());
  }

  return (
    <form className="form" onSubmit={salvar}>
      <div className="form__duas">
        <div className="campo">
          <label htmlFor="falta-qtd">Quantas faltaram</label>
          <input id="falta-qtd" inputMode="decimal" value={quantidade} onChange={(e) => setQuantidade(e.target.value)} maxLength={8} />
        </div>
        <div className="campo">
          <label htmlFor="falta-motivo">Motivo</label>
          <select id="falta-motivo" value={motivo} onChange={(e) => setMotivo(e.target.value as MotivoFalta)}>
            {MOTIVOS_FALTA.map((m) => <option key={m.valor} value={m.valor}>{m.nome}</option>)}
          </select>
        </div>
      </div>
      <div className="campo">
        <label htmlFor="falta-nota">Observação (opcional)</label>
        <input id="falta-nota" value={nota} onChange={(e) => setNota(e.target.value)} maxLength={200} />
      </div>
      <Erro texto={erro} />
      <p className="small muted">O estoque não muda agora: o dono ou um administrador decide depois.</p>
      <div className="atalhos">
        <button type="submit" className="botao primario" disabled={props.ocupado}>Registrar falta</button>
        <button type="button" className="botao" onClick={props.onCancelar}>Cancelar</button>
      </div>
    </form>
  );
}

function FecharVolumes(props: {
  completo: boolean;
  ocupado: boolean;
  onFechar: (volumes: VolumeApi[]) => Promise<boolean>;
}) {
  const [volumes, setVolumes] = useState<FormVolume[]>([volumeVazio()]);
  const [erro, setErro] = useState<string | null>(null);

  function quantos(n: number) {
    setErro(null);
    setVolumes((v) => Array.from({ length: n }, (_, i) => v[i] ?? volumeVazio()));
  }
  function muda(i: number, campo: keyof FormVolume, valor: string) {
    setErro(null);
    setVolumes((v) => v.map((x, j) => (j === i ? { ...x, [campo]: valor } : x)));
  }
  function fechar(e: FormEvent) {
    e.preventDefault();
    const r = volumesParaApi(volumes);
    if ("erro" in r) {
      setErro(r.erro);
      return;
    }
    void props.onFechar(r.ok);
  }

  return (
    <form className="cartao form" onSubmit={fechar}>
      <h2 className="subtitulo">Fechar os volumes</h2>
      <div className="campo campo--curto">
        <label htmlFor="volumes">Quantos volumes (caixas ou pacotes)</label>
        <select id="volumes" value={volumes.length} onChange={(e) => quantos(Number(e.target.value))}>
          {Array.from({ length: 20 }, (_, i) => i + 1).map((n) => <option key={n} value={n}>{n}</option>)}
        </select>
      </div>
      <details>
        <summary>Peso e medidas (opcional, ajudam a cotar o frete)</summary>
        {volumes.map((v, i) => (
          <fieldset key={i} className="form">
            <legend className="small">Volume {i + 1}</legend>
            <div className="form__duas">
              <Campo id={`v${i}-peso`} rotulo="Peso (g)" valor={v.peso} onMuda={(x) => muda(i, "peso", x)} />
              <Campo id={`v${i}-alt`} rotulo="Altura (cm)" valor={v.altura} onMuda={(x) => muda(i, "altura", x)} />
              <Campo id={`v${i}-larg`} rotulo="Largura (cm)" valor={v.largura} onMuda={(x) => muda(i, "largura", x)} />
              <Campo id={`v${i}-comp`} rotulo="Comprimento (cm)" valor={v.comprimento} onMuda={(x) => muda(i, "comprimento", x)} />
            </div>
          </fieldset>
        ))}
      </details>
      <Erro texto={erro} />
      <button type="submit" className="botao primario" disabled={props.ocupado || !props.completo}>
        Fechar {volumes.length} {volumes.length === 1 ? "volume" : "volumes"}
      </button>
      {!props.completo && <p className="small muted">Confira todas as peças antes de fechar.</p>}
    </form>
  );
}

function Campo(props: { id: string; rotulo: string; valor: string; onMuda: (v: string) => void }) {
  return (
    <div className="campo">
      <label htmlFor={props.id}>{props.rotulo}</label>
      <input id={props.id} inputMode="numeric" value={props.valor} onChange={(e) => props.onMuda(e.target.value)} maxLength={7} />
    </div>
  );
}

function DevolverSeparacao(props: { ocupado: boolean; onDevolver: (motivo: string) => Promise<boolean> }) {
  const [motivo, setMotivo] = useState("");
  const [erro, setErro] = useState<string | null>(null);
  return (
    <details className="cartao">
      <summary>Achou peça errada? Devolver à separação</summary>
      <form
        className="form"
        onSubmit={(e) => {
          e.preventDefault();
          if (motivo.trim().length < 3) {
            setErro("Escreva o motivo (pelo menos 3 letras).");
            return;
          }
          setErro(null);
          void props.onDevolver(motivo.trim());
        }}
      >
        <p className="small muted">Zera o que foi separado e conferido: o pedido volta para o começo da separação.</p>
        <div className="campo">
          <label htmlFor="devolver-motivo">Motivo</label>
          <input id="devolver-motivo" value={motivo} onChange={(e) => { setMotivo(e.target.value); setErro(null); }} maxLength={200} />
        </div>
        <Erro texto={erro} />
        <button type="submit" className="botao botao--perigo" disabled={props.ocupado}>Devolver à separação</button>
      </form>
    </details>
  );
}

function Faltas(props: {
  tarefa: Tarefa;
  podeDecidir: boolean;
  ocupado: boolean;
  onDecidir: (decisao: "aguardar_reposicao" | "cancelar_pedido", motivo: string) => Promise<boolean>;
}) {
  const [decisao, setDecisao] = useState<"aguardar_reposicao" | "cancelar_pedido">("aguardar_reposicao");
  const [motivo, setMotivo] = useState("");
  const [erro, setErro] = useState<string | null>(null);
  const abertas = props.tarefa.shortages.filter((f) => f.status === "aberta");
  const nome = (itemId: string) => {
    const i = props.tarefa.items.find((x) => x.id === itemId);
    return i ? nomeItemTarefa(i) : "Item";
  };

  function decidir(e: FormEvent) {
    e.preventDefault();
    if (motivo.trim().length < 3) {
      setErro("Escreva o motivo da decisão (pelo menos 3 letras).");
      return;
    }
    if (decisao === "cancelar_pedido" && !window.confirm("Cancelar o pedido? O pagamento online é devolvido ao cliente e as peças que faltaram saem do estoque.")) {
      return;
    }
    setErro(null);
    void props.onDecidir(decisao, motivo.trim());
  }

  return (
    <div className="cartao bloco-config">
      <h2 className="subtitulo">Faltou peça</h2>
      <ul className="small">
        {abertas.map((f) => (
          <li key={f.id}>
            {nome(f.item_id)}: {qtd(f.quantity)} · {nomeMotivoFalta(f.reason)}{f.note ? ` (${f.note})` : ""}
          </li>
        ))}
      </ul>
      {props.podeDecidir ? (
        <form className="form" onSubmit={decidir}>
          <fieldset className="form">
            <legend className="small"><strong>O que fazer</strong></legend>
            <label className="caixa">
              <input type="radio" name="decisao" checked={decisao === "aguardar_reposicao"} onChange={() => setDecisao("aguardar_reposicao")} />
              Esperar a peça chegar e separar de novo
            </label>
            <label className="caixa">
              <input type="radio" name="decisao" checked={decisao === "cancelar_pedido"} onChange={() => setDecisao("cancelar_pedido")} />
              Cancelar o pedido e devolver o pagamento
            </label>
          </fieldset>
          <div className="campo">
            <label htmlFor="decisao-motivo">Motivo</label>
            <input id="decisao-motivo" value={motivo} onChange={(e) => { setMotivo(e.target.value); setErro(null); }} maxLength={200} />
          </div>
          <Erro texto={erro} />
          <button type="submit" className={`botao ${decisao === "cancelar_pedido" ? "botao--perigo" : "primario"}`} disabled={props.ocupado}>
            {decisao === "cancelar_pedido" ? "Cancelar o pedido" : "Esperar a reposição"}
          </button>
        </form>
      ) : (
        <p className="small muted">O dono ou um administrador da loja decide se espera a peça ou cancela o pedido.</p>
      )}
    </div>
  );
}

function Embalado({ tarefa }: { tarefa: Tarefa }) {
  const retirada = tarefa.delivery_method === "retirada";
  return (
    <div className="cartao bloco-config">
      <h2 className="subtitulo">{tarefa.packages.length === 1 ? "1 volume" : `${tarefa.packages.length} volumes`}</h2>
      <Link className="botao" href={`/app/expedicao/${tarefa.id}/etiquetas`}>Imprimir etiquetas dos volumes</Link>
      <ul className="small">
        {tarefa.packages.map((v) => (
          <li key={v.code}>
            Volume {v.number}/{v.total}: <strong className="num">{v.code}</strong>
            {v.weight_grams ? ` · ${v.weight_grams} g` : ""}
          </li>
        ))}
      </ul>
      {retirada ? (
        tarefa.pickup_code ? (
          <>
            <p>Código de retirada para enviar ao cliente:</p>
            <p className="codigo-retirada num">{tarefa.pickup_code.slice(0, 3)} {tarefa.pickup_code.slice(3)}</p>
            <p className="small muted">No balcão, digite o código em Retirada no balcão para entregar o pedido.</p>
            <Link className="botao" href="/app/expedicao/retirada">Retirada no balcão</Link>
          </>
        ) : (
          <p className="small muted">Pedido pronto para retirada.</p>
        )
      ) : (
        <>
          <p className="small muted">
            {tarefa.manifest_id ? "Os volumes já estão num romaneio aberto." : "Leia os volumes num romaneio para registrar a saída com o entregador ou a transportadora."}
          </p>
          <Link className="botao" href={tarefa.manifest_id ? `/app/expedicao/romaneios/${tarefa.manifest_id}` : "/app/expedicao/romaneios"}>
            {tarefa.manifest_id ? "Abrir o romaneio" : "Romaneios de saída"}
          </Link>
        </>
      )}
    </div>
  );
}
