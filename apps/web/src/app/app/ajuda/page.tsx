"use client";

import Link from "next/link";
import { type FormEvent, useEffect, useState } from "react";

import { Erro } from "@/components/Acesso";
import { api, ErroApi, mensagemDe } from "@/lib/api";
import {
  type Canais,
  type Chamado,
  chamadoParaApi,
  type FormChamado,
  type LinkRemoto,
  type SituacaoRemoto,
  telaDeOrigem,
  textoRemoto,
} from "@/lib/suporte";
import { versaoCarregada } from "@/lib/versao";

const VAZIO: FormChamado = { aconteceu: "", fezOQue: "", esperava: "", urgente: false };

/**
 * ECO-SUP-01. Preciso de ajuda: abre um chamado na SysOrdem levando o código da tela de onde a pessoa
 * veio; WhatsApp do suporte sempre disponível; suporte remoto quando a plataforma oferece.
 */
export default function PrecisoDeAjuda() {
  const [canais, setCanais] = useState<Canais | null>(null);
  const [erroCanais, setErroCanais] = useState<string | null>(null);
  const [tela, setTela] = useState<ReturnType<typeof telaDeOrigem>>(null);
  const [form, setForm] = useState<FormChamado>(VAZIO);
  const [erro, setErro] = useState<string | null>(null);
  const [enviado, setEnviado] = useState<Chamado | null>(null);
  const [ocupado, setOcupado] = useState(false);

  useEffect(() => {
    setTela(telaDeOrigem(new URLSearchParams(window.location.search).get("de")));
    api<Canais>("GET", "/support/channels").then(setCanais, (e: unknown) => setErroCanais(mensagemDe(e)));
  }, []);

  const muda = <K extends keyof FormChamado>(k: K, v: FormChamado[K]) => {
    setForm((f) => ({ ...f, [k]: v }));
    setErro(null);
  };

  async function enviar(e: FormEvent) {
    e.preventDefault();
    const versao = (await versaoCarregada())?.versao ?? null;
    const r = chamadoParaApi(form, tela, versao);
    if ("erro" in r) {
      setErro(r.erro);
      return;
    }
    setOcupado(true);
    setErro(null);
    try {
      setEnviado(await api<Chamado>("POST", "/support/tickets", r.ok));
      setForm(VAZIO);
    } catch (x) {
      if (x instanceof ErroApi && x.code === "central_indisponivel") {
        setErro("O envio de chamados está fora do ar agora. Chame o suporte pelo WhatsApp.");
        setCanais((c) => (c ? { ...c, central_ready: false } : c));
      } else setErro(mensagemDe(x));
    } finally {
      setOcupado(false);
    }
  }

  const whatsapp = canais?.whatsapp_url ?? null;
  return (
    <section className="pagina">
      <div className="pagina__topo">
        <h1 className="titulo-pagina">Preciso de ajuda</h1>
        <Link href="/app/ajuda/chamados">Meus chamados</Link>
      </div>
      <Erro texto={erroCanais} />

      {enviado ? (
        <div className="cartao bloco-config" role="status">
          <p><strong>Chamado {enviado.protocol} aberto.</strong> A SysOrdem responde por aqui: quando chegar resposta, o botão Ajuda no topo acende.</p>
          <div className="atalhos">
            <Link className="botao primario" href={`/app/ajuda/chamados/${enviado.id}`}>Acompanhar o chamado</Link>
            <button type="button" className="botao" onClick={() => setEnviado(null)}>Abrir outro</button>
          </div>
        </div>
      ) : canais === null ? (
        !erroCanais && <p className="muted">Carregando…</p>
      ) : canais.central_ready ? (
        <form className="cartao form" onSubmit={(e) => void enviar(e)}>
          {tela && <p className="small muted">Tela: {tela.screen_code} · {tela.screen_name}</p>}
          <div className="campo">
            <label htmlFor="aconteceu">O que aconteceu?</label>
            <textarea id="aconteceu" rows={4} value={form.aconteceu} onChange={(e) => muda("aconteceu", e.target.value)} maxLength={4000} required />
          </div>
          <div className="campo">
            <label htmlFor="fez">O que você estava fazendo? (opcional)</label>
            <textarea id="fez" rows={2} value={form.fezOQue} onChange={(e) => muda("fezOQue", e.target.value)} maxLength={4000} />
          </div>
          <div className="campo">
            <label htmlFor="esperava">O que esperava que acontecesse? (opcional)</label>
            <textarea id="esperava" rows={2} value={form.esperava} onChange={(e) => muda("esperava", e.target.value)} maxLength={4000} />
          </div>
          <label className="caixa">
            <input type="checkbox" checked={form.urgente} onChange={(e) => muda("urgente", e.target.checked)} />
            É urgente: estou sem conseguir vender
          </label>
          <p className="small muted">
            Não escreva senhas nem dados de clientes. Vão para a SysOrdem só o seu nome e e-mail, a empresa, a tela e o relato.
          </p>
          <Erro texto={erro} />
          <button type="submit" className="botao primario" disabled={ocupado}>{ocupado ? "Enviando…" : "Enviar à SysOrdem"}</button>
        </form>
      ) : (
        <div className="cartao">
          <p>O envio de chamados por aqui ainda não está ligado. Fale com a SysOrdem pelo WhatsApp.</p>
          <Erro texto={erro} />
        </div>
      )}

      {whatsapp && (
        <div className="cartao bloco-config">
          <h2 className="subtitulo">WhatsApp do suporte</h2>
          <p className="small muted">A mensagem já vai com o nome da empresa e o seu.</p>
          <a className="botao" href={whatsapp} target="_blank" rel="noopener noreferrer">Chamar no WhatsApp</a>
        </div>
      )}
      {canais?.remote_ready && <SuporteRemoto />}
      {canais && !whatsapp && !canais.central_ready && (
        <p className="small muted">Nenhum canal de suporte configurado na plataforma ainda.</p>
      )}
    </section>
  );
}

function SuporteRemoto() {
  const [situacao, setSituacao] = useState<SituacaoRemoto | null>(null);
  const [link, setLink] = useState<LinkRemoto | null>(null);
  const [erro, setErro] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);

  // Consulta a situação enquanto a tela está à vista (aviso de "o técnico pediu acesso").
  useEffect(() => {
    const conferir = () => {
      if (document.visibilityState === "visible") {
        api<SituacaoRemoto>("GET", "/support/remote/status").then(setSituacao, () => undefined);
      }
    };
    conferir();
    const t = window.setInterval(conferir, 20000);
    document.addEventListener("visibilitychange", conferir);
    return () => { window.clearInterval(t); document.removeEventListener("visibilitychange", conferir); };
  }, []);

  async function iniciar() {
    // A aba abre no clique (senão o celular bloqueia) e recebe o endereço quando ele chega.
    const aba = window.open("", "_blank");
    setOcupado(true);
    setErro(null);
    try {
      const l = await api<LinkRemoto>("POST", "/support/remote");
      if (!/^https:\/\//.test(l.url)) throw new Error("endereço inválido");
      setLink(l);
      if (aba) {
        aba.opener = null;
        aba.location.href = l.url;
      }
    } catch (e) {
      aba?.close();
      setErro(e instanceof ErroApi && e.code === "remoto_indisponivel" ? "O suporte remoto não está disponível agora. Use o WhatsApp." : mensagemDe(e));
    } finally {
      setOcupado(false);
    }
  }

  const aviso = textoRemoto(situacao);
  return (
    <div className="cartao bloco-config">
      <h2 className="subtitulo">Suporte remoto</h2>
      <p className="small muted">
        O técnico da SysOrdem vê a sua tela para ajudar. Ele só entra com duas autorizações suas: na página do suporte e na
        janela do programa de acesso. Use no computador da loja.
      </p>
      {aviso && <p className={situacao?.authorization_pending ? "aviso alerta" : "aviso ok"} role="status">{aviso}</p>}
      <Erro texto={erro} />
      <button type="button" className="botao" disabled={ocupado} onClick={() => void iniciar()}>
        {ocupado ? "Abrindo…" : "Iniciar suporte remoto"}
      </button>
      {link && (
        <p className="small">
          Se a página não abriu, <a href={link.url} target="_blank" rel="noopener noreferrer">toque aqui</a>. O link vale só para
          esta vez (chamado {link.ticket_number}).
        </p>
      )}
    </div>
  );
}
