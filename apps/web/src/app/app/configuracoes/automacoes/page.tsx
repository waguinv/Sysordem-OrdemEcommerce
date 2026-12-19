"use client";

import Link from "next/link";
import { type FormEvent, useCallback, useEffect, useState } from "react";

import { Erro } from "@/components/Acesso";
import { usePode } from "@/components/Sessao";
import { api, ErroApi, mensagemDe } from "@/lib/api";
import {
  type Automacoes,
  automacoesParaForm,
  EVENTOS_CONFIGURAVEIS,
  type EventoAutomacao,
  type FormAutomacoes,
  formParaAutomacoes,
  NOMES_EVENTO,
} from "@/lib/configuracoes";
import { formatarDataHora } from "@/lib/formato";

const AJUDA: Record<(typeof EVENTOS_CONFIGURAVEIS)[number], string> = {
  "pedido.novo": "Chegou um pedido.",
  "pagamento.confirmado": "Um pagamento foi aprovado.",
  "estoque.baixo": "Um item ficou com pouco estoque.",
  "resumo.diario": "Vendas e pedidos do dia, uma vez por dia.",
};

const SITUACAO: Record<EventoAutomacao["status"], string> = { pendente: "Na fila", entregue: "Enviado", falhou: "Falhou" };

/** ECO-CFG-07. Avisos automáticos por e-mail (via n8n da plataforma) e o registro do que foi enviado. */
export default function ConfigAutomacoes() {
  const podeEditar = usePode("empresa.editar");
  const [cfg, setCfg] = useState<Automacoes | null>(null);
  const [f, setF] = useState<FormAutomacoes | null>(null);
  const [eventos, setEventos] = useState<EventoAutomacao[] | null>(null);
  const [erro, setErro] = useState<string | null>(null);
  const [erroSalvar, setErroSalvar] = useState<string | null>(null);
  const [aviso, setAviso] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);

  const carregarEventos = useCallback(async () => {
    try {
      setEventos((await api<{ items: EventoAutomacao[] }>("GET", "/automation-events?limit=10")).items);
    } catch {
      setEventos([]);
    }
  }, []);

  const carregar = useCallback(async () => {
    try {
      const a = await api<Automacoes>("GET", "/automation-settings");
      setCfg(a);
      setF(automacoesParaForm(a));
      void carregarEventos();
    } catch (e) {
      setErro(mensagemDe(e));
    }
  }, [carregarEventos]);

  useEffect(() => { void carregar(); }, [carregar]);

  const muda = <K extends keyof FormAutomacoes>(k: K, v: FormAutomacoes[K]) => {
    setAviso(null);
    setErroSalvar(null);
    setF((x) => (x ? { ...x, [k]: v } : x));
  };

  async function salvar(e: FormEvent) {
    e.preventDefault();
    if (!f) return;
    const r = formParaAutomacoes(f);
    if ("problema" in r) {
      setErroSalvar(r.problema);
      return;
    }
    setErroSalvar(null);
    setOcupado(true);
    try {
      const a = await api<Automacoes>("PUT", "/automation-settings", r.corpo);
      setCfg(a);
      setF(automacoesParaForm(a));
      setAviso(a.enabled ? "Avisos ligados." : "Salvo. Os avisos estão desligados.");
    } catch (x) {
      setErroSalvar(x instanceof ErroApi && x.status === 402 ? "Seu plano não inclui avisos automáticos, ou a mensalidade está em aberto. Fale com a SysOrdem." : mensagemDe(x));
    } finally {
      setOcupado(false);
    }
  }

  async function testar() {
    setErroSalvar(null);
    setOcupado(true);
    try {
      await api("POST", "/automation-settings/test");
      setAviso("Aviso de teste na fila. Ele sai em instantes para o e-mail informado.");
      void carregarEventos();
    } catch (x) {
      setErroSalvar(mensagemDe(x));
    } finally {
      setOcupado(false);
    }
  }

  return (
    <section className="pagina">
      <Link className="voltar" href="/app/configuracoes">← Configurações</Link>
      <h1 className="titulo-pagina">Avisos automáticos</h1>
      {aviso && <p className="aviso ok" role="status">{aviso}</p>}
      {!f || !cfg ? (
        erro ? <Erro texto={erro} /> : <p className="muted">Carregando…</p>
      ) : (
        <>
          {!cfg.platform_ready && (
            <p className="aviso alerta small">Os avisos ainda estão sendo liberados pela SysOrdem: você pode deixar tudo pronto, mas nada é enviado por enquanto.</p>
          )}
          <form className="form" onSubmit={(e) => void salvar(e)}>
            <fieldset className="form" disabled={!podeEditar}>
              <label className="caixa">
                <input type="checkbox" checked={f.ligado} onChange={(e) => muda("ligado", e.target.checked)} />
                <strong>Avisos ligados</strong>
              </label>
              <div className="campo">
                <label htmlFor="email">E-mail que recebe os avisos</label>
                <input id="email" type="email" value={f.email} onChange={(e) => muda("email", e.target.value)} placeholder="voce@exemplo.com" maxLength={254} autoComplete="email" />
              </div>
              <fieldset className="campo">
                <legend className="rotulo">Quais avisos</legend>
                {EVENTOS_CONFIGURAVEIS.map((ev) => (
                  <label key={ev} className="caixa">
                    <input
                      type="checkbox"
                      checked={f.eventos.includes(ev)}
                      onChange={(e) => muda("eventos", e.target.checked ? [...f.eventos, ev] : f.eventos.filter((x) => x !== ev))}
                    />
                    <span>{NOMES_EVENTO[ev]} <span className="small muted">· {AJUDA[ev]}</span></span>
                  </label>
                ))}
              </fieldset>
              <div className="form__duas">
                <div className="campo">
                  <label htmlFor="limite">Estoque baixo: avisar com até</label>
                  <input id="limite" inputMode="numeric" value={f.limite} onChange={(e) => muda("limite", e.target.value)} />
                </div>
                <div className="campo">
                  <label htmlFor="hora">Resumo do dia às (hora)</label>
                  <input id="hora" inputMode="numeric" value={f.hora} onChange={(e) => muda("hora", e.target.value)} />
                </div>
              </div>
            </fieldset>
            {podeEditar ? (
              <div className="rodape-form">
                <Erro texto={erroSalvar} />
                <button type="submit" className="botao primario" disabled={ocupado}>{ocupado ? "Salvando…" : "Salvar"}</button>
                {cfg.enabled && cfg.platform_ready && (
                  <button type="button" className="botao" disabled={ocupado} onClick={() => void testar()}>Enviar aviso de teste</button>
                )}
              </div>
            ) : (
              <p className="small muted">Só o dono ou um administrador muda os avisos.</p>
            )}
          </form>

          <h2 className="subtitulo">Últimos avisos</h2>
          {eventos === null ? (
            <p className="muted">Carregando…</p>
          ) : eventos.length === 0 ? (
            <p className="small muted">Nenhum aviso enviado ainda.</p>
          ) : (
            <ul className="lista">
              {eventos.map((ev) => (
                <li key={ev.id} className="cartao item-cadastro">
                  <span className="item-cadastro__titulo">
                    {NOMES_EVENTO[ev.type]}
                    <span className={`etiqueta ${ev.status === "entregue" ? "etiqueta--ok" : ev.status === "falhou" ? "etiqueta--alerta" : "etiqueta--apagado"}`}>{SITUACAO[ev.status]}</span>
                  </span>
                  <span className="small muted">
                    {formatarDataHora(ev.created_at)}
                    {ev.status !== "entregue" && ev.attempts > 0 && ` · ${ev.attempts} tentativa(s)`}
                    {ev.last_error && ` · ${ev.last_error}`}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </>
      )}
    </section>
  );
}
