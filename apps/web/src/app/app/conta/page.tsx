"use client";

import Link from "next/link";
import { type FormEvent, useCallback, useEffect, useMemo, useState } from "react";

import { Erro } from "@/components/Acesso";
import { useSessao } from "@/components/Sessao";
import { api, mensagemDe } from "@/lib/api";
import { type AtivacaoMfa, codigoMfa, nomePapel, segredoEmGrupos, type SituacaoMfa } from "@/lib/conta";
import { formatarDataHora } from "@/lib/formato";
import { caminhoQr, gerarQr } from "@/lib/qrcode";

const EVENTOS: Record<string, string> = {
  "mfa.ativada": "Verificação ligada",
  "mfa.desativada": "Verificação desligada",
  "mfa.codigos_gerados": "Códigos de recuperação gerados",
  "mfa.codigo_recuperacao_usado": "Código de recuperação usado para entrar",
};

/** ECO-CON-01. Minha conta: dados de acesso e verificação em duas etapas (aplicativo autenticador). */
export default function MinhaConta() {
  const sessao = useSessao();
  const [mfa, setMfa] = useState<SituacaoMfa | null>(null);
  const [erro, setErro] = useState<string | null>(null);
  const [codigos, setCodigos] = useState<string[] | null>(null);

  const carregar = useCallback(async () => {
    setErro(null);
    try {
      setMfa(await api<SituacaoMfa>("GET", "/me/mfa"));
    } catch (e) {
      setErro(mensagemDe(e));
    }
  }, []);

  useEffect(() => { void carregar(); }, [carregar]);

  return (
    <section className="pagina">
      <h1 className="titulo-pagina">Minha conta</h1>
      <div className="cartao bloco-config">
        <p><strong>{sessao.usuario.name}</strong><br /><span className="small muted">{sessao.usuario.email}</span></p>
        {sessao.empresa && (
          <p className="small">
            {sessao.empresa.name}: {sessao.papel ? nomePapel(sessao.papel) : "—"}
          </p>
        )}
        <div className="atalhos">
          <Link className="botao" href="/app/empresas">{sessao.empresas.length > 1 ? "Trocar de empresa" : "Minhas empresas"}</Link>
          {sessao.empresa && <Link className="botao" href="/app/plano">Plano contratado</Link>}
          <Link className="botao" href="/entrar/senha">Trocar a senha</Link>
        </div>
      </div>

      <h2 className="subtitulo">Verificação em duas etapas</h2>
      <Erro texto={erro} />
      {codigos ? (
        <CodigosRecuperacao codigos={codigos} onGuardei={() => { setCodigos(null); void carregar(); }} />
      ) : mfa === null ? (
        !erro && <p className="muted">Carregando…</p>
      ) : !mfa.available ? (
        <div className="cartao"><p>A verificação em duas etapas ainda não está disponível neste servidor. Fale com a SysOrdem pelo botão Ajuda.</p></div>
      ) : mfa.enabled ? (
        <Ligada mfa={mfa} onCodigos={setCodigos} onMudou={() => void carregar()} />
      ) : (
        <Ativar obrigatoria={mfa.required} onAtivada={setCodigos} />
      )}

      {mfa && mfa.recent_events.length > 0 && !codigos && (
        <div className="cartao">
          <h3 className="small"><strong>Últimos eventos</strong></h3>
          <ul className="lista small">
            {mfa.recent_events.map((e, i) => (
              <li key={i}>
                {EVENTOS[e.action] ?? e.action} · {formatarDataHora(e.occurred_at)}
                {e.this_session && " · nesta sessão"}
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}

function Ativar({ obrigatoria, onAtivada }: { obrigatoria: boolean; onAtivada: (c: string[]) => void }) {
  const [ativacao, setAtivacao] = useState<AtivacaoMfa | null>(null);
  const [codigo, setCodigo] = useState("");
  const [erro, setErro] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);
  const qr = useMemo(() => (ativacao ? caminhoQr(gerarQr(ativacao.otpauth_uri)) : null), [ativacao]);

  async function comecar() {
    setOcupado(true);
    setErro(null);
    try {
      setAtivacao(await api<AtivacaoMfa>("POST", "/me/mfa/setup"));
    } catch (e) {
      setErro(mensagemDe(e));
    } finally {
      setOcupado(false);
    }
  }

  async function confirmar(e: FormEvent) {
    e.preventDefault();
    const c = codigoMfa(codigo);
    if (!c || !/^\d{6}$/.test(c)) {
      setErro("Digite os 6 números que aparecem no aplicativo.");
      return;
    }
    setOcupado(true);
    setErro(null);
    try {
      const r = await api<{ codes: string[] }>("POST", "/me/mfa/confirm", { code: c });
      onAtivada(r.codes);
    } catch (x) {
      setErro(mensagemDe(x));
    } finally {
      setOcupado(false);
    }
  }

  if (!ativacao) {
    return (
      <div className="cartao bloco-config">
        <p>
          Além da senha, a entrada pede um código de 6 números do aplicativo autenticador do seu celular (Google Authenticator,
          Microsoft Authenticator ou outro). Protege a conta mesmo se alguém descobrir a senha.
        </p>
        {obrigatoria && (
          <p className="aviso alerta">Obrigatória para o seu papel: sem ela, ações como convidar pessoas e ligar a conta de recebimento ficam bloqueadas.</p>
        )}
        <Erro texto={erro} />
        <button type="button" className="botao primario" disabled={ocupado} onClick={() => void comecar()}>
          {ocupado ? "Preparando…" : "Ativar a verificação"}
        </button>
      </div>
    );
  }

  return (
    <form className="cartao form" onSubmit={(e) => void confirmar(e)}>
      <p><strong>1.</strong> No celular, abra o aplicativo autenticador e adicione a conta:</p>
      <a className="botao" href={ativacao.otpauth_uri}>Abrir no aplicativo (neste celular)</a>
      {qr && (
        <>
          <p className="small muted">No computador: leia este código com a câmera do aplicativo.</p>
          <svg className="qr" viewBox={`0 0 ${qr.lado} ${qr.lado}`} role="img" aria-label="QR Code para o aplicativo autenticador" shapeRendering="crispEdges">
            <rect width={qr.lado} height={qr.lado} fill="#fff" />
            <path d={qr.d} fill="#000" />
          </svg>
        </>
      )}
      <details>
        <summary>Prefiro digitar a chave</summary>
        <p className="small muted">Conta: {ativacao.account} · emissor: {ativacao.issuer} · por tempo (TOTP)</p>
        <p className="segredo">{segredoEmGrupos(ativacao.secret)}</p>
      </details>
      <p><strong>2.</strong> Digite o código de 6 números que aparece no aplicativo:</p>
      <div className="campo campo--curto">
        <label htmlFor="codigo-ativar">Código</label>
        <input id="codigo-ativar" inputMode="numeric" autoComplete="one-time-code" value={codigo} onChange={(e) => { setCodigo(e.target.value); setErro(null); }} maxLength={7} />
      </div>
      <p className="small muted">Ao ligar, as suas outras sessões abertas (outros aparelhos) são encerradas.</p>
      <Erro texto={erro} />
      <button type="submit" className="botao primario" disabled={ocupado}>{ocupado ? "Confirmando…" : "Ligar a verificação"}</button>
    </form>
  );
}

function CodigosRecuperacao({ codigos, onGuardei }: { codigos: string[]; onGuardei: () => void }) {
  const [copiado, setCopiado] = useState(false);
  async function copiar() {
    try {
      await navigator.clipboard.writeText(codigos.join("\n"));
      setCopiado(true);
    } catch {
      setCopiado(false);
    }
  }
  return (
    <div className="cartao bloco-config">
      <p className="aviso ok" role="status">Verificação em duas etapas ligada.</p>
      <p>
        <strong>Guarde estes códigos de recuperação</strong> num lugar seguro (papel ou gerenciador de senhas). Cada um serve uma vez
        para entrar se você perder o celular. Eles aparecem só agora.
      </p>
      <ul className="codigos-recuperacao">
        {codigos.map((c) => <li key={c}>{c}</li>)}
      </ul>
      <div className="atalhos">
        <button type="button" className="botao" onClick={() => void copiar()}>{copiado ? "Copiados" : "Copiar os códigos"}</button>
        <button type="button" className="botao" onClick={() => window.print()}>Imprimir</button>
        <button type="button" className="botao primario" onClick={onGuardei}>Já guardei</button>
      </div>
    </div>
  );
}

function Ligada({ mfa, onCodigos, onMudou }: { mfa: SituacaoMfa; onCodigos: (c: string[]) => void; onMudou: () => void }) {
  const [acao, setAcao] = useState<"codigos" | "desligar" | null>(null);
  const [codigo, setCodigo] = useState("");
  const [erro, setErro] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);

  async function enviar(e: FormEvent) {
    e.preventDefault();
    const c = codigoMfa(codigo);
    if (!c) {
      setErro("Digite o código de 6 números do aplicativo (ou um código de recuperação).");
      return;
    }
    if (acao === "desligar" && !window.confirm("Desligar a verificação em duas etapas? A conta fica protegida só pela senha.")) return;
    setOcupado(true);
    setErro(null);
    try {
      if (acao === "codigos") {
        const r = await api<{ codes: string[] }>("POST", "/me/mfa/recovery-codes", { code: c });
        onCodigos(r.codes);
      } else {
        await api("POST", "/me/mfa/disable", { code: c });
        onMudou();
      }
      setAcao(null);
      setCodigo("");
    } catch (x) {
      setErro(mensagemDe(x));
    } finally {
      setOcupado(false);
    }
  }

  return (
    <div className="cartao bloco-config">
      <p className="aviso ok">Ligada{mfa.enabled_at ? ` desde ${formatarDataHora(mfa.enabled_at)}` : ""}.</p>
      <p className="small">
        Códigos de recuperação restantes: <strong>{mfa.recovery_codes_left}</strong> de 10.
        {mfa.recovery_codes_left <= 3 && " Gere novos códigos."}
      </p>
      {!mfa.session_verified && (
        <p className="aviso alerta">Esta sessão entrou sem o código. Para ações sensíveis, saia e entre de novo com o código.</p>
      )}
      {acao === null ? (
        <div className="atalhos">
          <button type="button" className="botao" onClick={() => setAcao("codigos")}>Gerar novos códigos de recuperação</button>
          <button type="button" className="botao botao--perigo" onClick={() => setAcao("desligar")}>Desligar</button>
        </div>
      ) : (
        <form className="form" onSubmit={(e) => void enviar(e)}>
          <p className="small">
            {acao === "codigos"
              ? "Os 10 códigos atuais deixam de valer. Confirme com o código do aplicativo."
              : `Confirme com o código do aplicativo.${mfa.required ? " Para o seu papel ela é obrigatória: as ações sensíveis ficam bloqueadas até ligar de novo." : ""}`}
          </p>
          <div className="campo campo--curto">
            <label htmlFor="codigo-acao">Código</label>
            <input id="codigo-acao" autoComplete="one-time-code" value={codigo} onChange={(e) => { setCodigo(e.target.value); setErro(null); }} maxLength={11} />
          </div>
          <Erro texto={erro} />
          <div className="atalhos">
            <button type="submit" className={acao === "desligar" ? "botao botao--perigo" : "botao primario"} disabled={ocupado}>
              {acao === "codigos" ? "Gerar códigos" : "Desligar a verificação"}
            </button>
            <button type="button" className="link-botao" onClick={() => { setAcao(null); setErro(null); setCodigo(""); }}>Voltar</button>
          </div>
        </form>
      )}
    </div>
  );
}
