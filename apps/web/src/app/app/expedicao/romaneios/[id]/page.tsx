"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { type FormEvent, useCallback, useEffect, useState } from "react";

import { Erro } from "@/components/Acesso";
import { LeitorCodigo } from "@/components/painel/LeitorCodigo";
import { usePode } from "@/components/Sessao";
import { api, ErroApi, mensagemDe } from "@/lib/api";
import { codigoVolume, nomeSituacaoRomaneio, type Romaneio, romaneioPronto, volumesFaltando } from "@/lib/expedicao";
import { formatarDataHora } from "@/lib/formato";

/** ECO-EXP-04. Um romaneio: ler os volumes, tirar pedido, confirmar a saída ou cancelar. */
export default function RomaneioDetalhe() {
  const { id } = useParams<{ id: string }>();
  const pode = usePode("pedidos.expedir");
  const [romaneio, setRomaneio] = useState<Romaneio | null>(null);
  const [naoAchado, setNaoAchado] = useState(false);
  const [erro, setErro] = useState<string | null>(null);
  const [aviso, setAviso] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);
  const base = `/fulfillment/manifests/${encodeURIComponent(id)}`;

  const carregar = useCallback(async () => {
    try {
      setRomaneio(await api<Romaneio>("GET", base));
    } catch (e) {
      if (e instanceof ErroApi && (e.status === 404 || e.status === 422)) setNaoAchado(true);
      else setErro(mensagemDe(e));
    }
  }, [base]);

  useEffect(() => { if (pode) void carregar(); }, [carregar, pode]);

  async function agir(metodo: "POST" | "DELETE", caminho: string, corpo: unknown, sucesso: string): Promise<boolean> {
    setOcupado(true);
    setErro(null);
    setAviso(null);
    try {
      setRomaneio(await api<Romaneio>(metodo, `${base}${caminho}`, corpo));
      setAviso(sucesso);
      return true;
    } catch (e) {
      setErro(mensagemDe(e));
      navigator.vibrate?.([80, 60, 80]);
      if (e instanceof ErroApi && e.code === "transicao_invalida") await carregar();
      return false;
    } finally {
      setOcupado(false);
    }
  }

  const voltar = <Link href="/app/expedicao/romaneios">← Romaneios</Link>;
  if (!pode) {
    return (
      <section className="pagina">
        {voltar}
        <div className="cartao"><p>Seu acesso não inclui a expedição.</p></div>
      </section>
    );
  }
  if (naoAchado) {
    return (
      <section className="pagina">
        {voltar}
        <div className="cartao cartao-vazio">
          <p>Romaneio não encontrado.</p>
          <Link className="botao" href="/app/expedicao/romaneios">Ver romaneios</Link>
        </div>
      </section>
    );
  }
  if (!romaneio) {
    return (
      <section className="pagina">
        {voltar}
        <Erro texto={erro} />
        {erro ? <button type="button" className="botao" onClick={() => void carregar()}>Tentar de novo</button> : <p className="muted">Carregando…</p>}
      </section>
    );
  }

  const aberto = romaneio.status === "aberto";
  const pronto = romaneioPronto(romaneio);

  return (
    <section className="pagina">
      {voltar}
      <div className="pagina__topo">
        <h1 className="titulo-pagina">{romaneio.carrier}</h1>
        <span className={`etiqueta ${aberto ? "etiqueta--alerta" : romaneio.status === "despachado" ? "etiqueta--ok" : "etiqueta--apagado"}`}>
          {nomeSituacaoRomaneio(romaneio.status)}
        </span>
      </div>
      <p className="small muted">
        Criado em {formatarDataHora(romaneio.created_at)}
        {romaneio.note ? ` · ${romaneio.note}` : ""}
        {romaneio.dispatched_at && ` · saiu em ${formatarDataHora(romaneio.dispatched_at)}`}
        {romaneio.received_by && `, recebido por ${romaneio.received_by}`}
        {romaneio.cancel_reason && ` · cancelado: ${romaneio.cancel_reason}`}
      </p>
      <Erro texto={erro} />
      {aviso && <p className="aviso ok" role="status">{aviso}</p>}

      {aberto && (
        <div className="cartao bloco-config">
          <LeitorCodigo
            rotulo="Código do volume"
            dica="Está na etiqueta do volume, ex.: 1042-2 (pedido 1042, volume 2)."
            placeholder="1042-2"
            maxLength={20}
            ocupado={ocupado}
            onLer={async (texto) => {
              const codigo = codigoVolume(texto);
              if (!codigo) {
                setAviso(null);
                setErro("Código de volume no formato número do pedido, traço e volume (ex.: 1042-2).");
                return false;
              }
              return agir("POST", "/scans", { code: codigo }, `Volume ${codigo} lido.`);
            }}
          />
        </div>
      )}

      <p className="small">
        <strong>{romaneio.orders_count}</strong> {romaneio.orders_count === 1 ? "pedido" : "pedidos"} ·{" "}
        <strong>{romaneio.packages_count}</strong> {romaneio.packages_count === 1 ? "volume lido" : "volumes lidos"}
      </p>
      {romaneio.orders.length === 0 ? (
        <div className="cartao"><p>{aberto ? "Leia a etiqueta do primeiro volume para começar." : "Nenhum pedido."}</p></div>
      ) : (
        <ul className="lista">
          {romaneio.orders.map((o) => {
            const faltam = volumesFaltando(o);
            return (
              <li key={o.order_id} className={`cartao linha-mov ${o.complete ? "linha-mov--ok" : ""}`}>
                <div className="linha-mov__topo">
                  <strong>Pedido nº {o.order_number}</strong>
                  <span className="small muted">{o.customer_name ?? "Sem cliente"}</span>
                </div>
                <span className="small">
                  {o.packages_scanned.length} de {o.packages_total} {o.packages_total === 1 ? "volume" : "volumes"}
                  {o.complete ? " ✓" : ` · falta ler: ${faltam.map((n) => `${o.order_number}-${n}`).join(", ")}`}
                </span>
                {aberto && (
                  <button
                    type="button"
                    className="link-botao"
                    disabled={ocupado}
                    onClick={() => {
                      if (window.confirm(`Tirar o pedido nº ${o.order_number} deste romaneio?`)) {
                        void agir("DELETE", `/orders/${o.order_id}`, undefined, `Pedido nº ${o.order_number} saiu do romaneio.`);
                      }
                    }}
                  >
                    Tirar do romaneio
                  </button>
                )}
              </li>
            );
          })}
        </ul>
      )}

      {aberto && (
        <>
          <ConfirmarSaida pronto={pronto} ocupado={ocupado} onSair={(quem) => agir("POST", "/dispatch", { received_by: quem || null }, "Saída confirmada: os pedidos estão despachados.")} />
          <CancelarRomaneio ocupado={ocupado} onCancelar={(motivo) => agir("POST", "/cancel", { reason: motivo }, "Romaneio cancelado. Os volumes podem entrar em outro.")} />
        </>
      )}
    </section>
  );
}

function ConfirmarSaida(props: { pronto: boolean; ocupado: boolean; onSair: (quem: string) => Promise<boolean> }) {
  const [quem, setQuem] = useState("");
  const [erro, setErro] = useState<string | null>(null);
  function sair(e: FormEvent) {
    e.preventDefault();
    const q = quem.trim();
    if (q && q.length < 2) {
      setErro("Nome de quem recebeu: pelo menos 2 letras, ou deixe em branco.");
      return;
    }
    setErro(null);
    void props.onSair(q);
  }
  return (
    <form className="cartao form" onSubmit={sair}>
      <h2 className="subtitulo">Confirmar a saída</h2>
      <div className="campo">
        <label htmlFor="recebeu">Quem recebeu os volumes (opcional)</label>
        <input id="recebeu" value={quem} onChange={(e) => { setQuem(e.target.value); setErro(null); }} maxLength={80} />
      </div>
      <Erro texto={erro} />
      <button type="submit" className="botao primario" disabled={props.ocupado || !props.pronto}>Confirmar a saída</button>
      {!props.pronto && <p className="small muted">Leia todos os volumes de cada pedido antes de confirmar.</p>}
    </form>
  );
}

function CancelarRomaneio(props: { ocupado: boolean; onCancelar: (motivo: string) => Promise<boolean> }) {
  const [motivo, setMotivo] = useState("");
  const [erro, setErro] = useState<string | null>(null);
  return (
    <details className="cartao">
      <summary>Cancelar este romaneio</summary>
      <form
        className="form"
        onSubmit={(e) => {
          e.preventDefault();
          if (motivo.trim().length < 3) {
            setErro("Escreva o motivo (pelo menos 3 letras).");
            return;
          }
          setErro(null);
          void props.onCancelar(motivo.trim());
        }}
      >
        <p className="small muted">Os pedidos continuam embalados e podem entrar em outro romaneio.</p>
        <div className="campo">
          <label htmlFor="cancelar-motivo">Motivo</label>
          <input id="cancelar-motivo" value={motivo} onChange={(e) => { setMotivo(e.target.value); setErro(null); }} maxLength={200} />
        </div>
        <Erro texto={erro} />
        <button type="submit" className="botao botao--perigo" disabled={props.ocupado}>Cancelar o romaneio</button>
      </form>
    </details>
  );
}
