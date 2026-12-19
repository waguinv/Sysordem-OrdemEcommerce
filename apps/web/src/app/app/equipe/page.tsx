"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { type FormEvent, useCallback, useEffect, useState } from "react";

import { Erro } from "@/components/Acesso";
import { usePode, useSessao } from "@/components/Sessao";
import { api, ErroApi, mensagemDe } from "@/lib/api";
import { type Convite, emailValido, faltaMfa, type SituacaoMfa, type Membro, nomePapel, PAPEIS, type Papel, papeisQuePodeDar, podeMexerEm } from "@/lib/conta";
import { formatarData } from "@/lib/formato";

/** Erro de ação sensível com o caminho até o pré-requisito (verificação em duas etapas). */
function ErroComCaminho({ erro }: { erro: unknown }) {
  if (!erro) return null;
  const mfa = faltaMfa(erro);
  return (
    <div className="aviso erro" role="alert">
      {mensagemDe(erro)}
      {mfa === "ativar" && <> <Link href="/app/conta">Ir para Minha conta</Link></>}
      {mfa === "entrar_de_novo" && <> Use Sair, no topo, e entre de novo com o código.</>}
      {erro instanceof ErroApi && erro.status === 402 && <> <Link href="/app/plano">Ver o plano</Link></>}
    </div>
  );
}

/** ECO-EQU-01. Pessoas da empresa, papéis e convites por e-mail. */
export default function Equipe() {
  const sessao = useSessao();
  const router = useRouter();
  const pode = usePode("membros.ver");
  const gerenciar = usePode("membros.gerenciar");
  const [membros, setMembros] = useState<Membro[] | null>(null);
  const [convites, setConvites] = useState<Convite[]>([]);
  const [erro, setErro] = useState<unknown>(null);
  const [aviso, setAviso] = useState<string | null>(null);
  const [mfa, setMfa] = useState<SituacaoMfa | null>(null);

  const carregar = useCallback(async () => {
    try {
      const [m, c] = await Promise.all([api<Membro[]>("GET", "/tenant/members"), api<Convite[]>("GET", "/tenant/invites")]);
      setMembros(m);
      setConvites(c);
    } catch (e) {
      setErro(e);
    }
  }, []);

  useEffect(() => { if (pode) void carregar(); }, [carregar, pode]);
  // Convidar e trocar papéis exigem a verificação em duas etapas: avisa antes, com o caminho.
  useEffect(() => { if (gerenciar) api<SituacaoMfa>("GET", "/me/mfa").then(setMfa, () => undefined); }, [gerenciar]);

  async function acao(fn: () => Promise<unknown>, ok: string) {
    setErro(null);
    setAviso(null);
    try {
      await fn();
      setAviso(ok);
      await carregar();
      return true;
    } catch (e) {
      setErro(e);
      return false;
    }
  }

  if (!pode) {
    return (
      <section className="pagina">
        <h1 className="titulo-pagina">Equipe</h1>
        <div className="cartao"><p>Só o dono e os administradores veem a equipe.</p></div>
      </section>
    );
  }

  const eu = sessao.usuario.id;
  const papeis = papeisQuePodeDar(sessao.papel);
  const donos = membros?.filter((m) => m.role === "dono").length ?? 0;
  const souUnicoDono = sessao.papel === "dono" && donos <= 1;
  const precisaMfa = mfa?.available && mfa.required ? (!mfa.enabled ? "ativar" : !mfa.session_verified ? "entrar_de_novo" : null) : null;
  return (
    <section className="pagina">
      <h1 className="titulo-pagina">Equipe e convites</h1>
      {aviso && <p className="aviso ok" role="status">{aviso}</p>}
      <ErroComCaminho erro={erro} />
      <details className="cartao">
        <summary>O que cada papel faz</summary>
        <dl className="small">
          {PAPEIS.map((p) => <div key={p.valor}><dt><strong>{p.nome}</strong></dt><dd>{p.texto}</dd></div>)}
        </dl>
      </details>

      {gerenciar && precisaMfa && (
        <p className="aviso alerta">
          Para convidar pessoas, trocar papéis ou tirar alguém da empresa, {precisaMfa === "ativar" ? "ative" : "entre de novo usando"} a
          verificação em duas etapas.{" "}
          {precisaMfa === "ativar" ? <Link href="/app/conta">Ir para Minha conta</Link> : "Use Sair, no topo, e entre com o código."}
        </p>
      )}
      {gerenciar && <Convidar papeis={papeis} onConvidar={(email, papel) => acao(() => api("POST", "/tenant/invites", { email, role: papel }), `Convite enviado para ${email}. O link vale 7 dias.`)} />}

      {convites.length > 0 && (
        <>
          <h2 className="subtitulo">Convites pendentes</h2>
          <ul className="lista">
            {convites.map((c) => (
              <li key={c.id} className="cartao linha-mov">
                <div className="linha-mov__topo">
                  <strong>{c.email}</strong>
                  <span className="small muted">
                    {nomePapel(c.role)} · vence em {formatarData(c.expires_at)}
                    {!c.email_sent && " · e-mail não saiu: convide de novo"}
                  </span>
                </div>
                {gerenciar && (c.role !== "dono" || sessao.papel === "dono") && (
                  <button
                    type="button"
                    className="link-botao"
                    onClick={() => {
                      if (window.confirm(`Cancelar o convite de ${c.email}? O link deixa de valer.`)) {
                        void acao(() => api("DELETE", `/tenant/invites/${c.id}`), "Convite cancelado.");
                      }
                    }}
                  >
                    Cancelar convite
                  </button>
                )}
              </li>
            ))}
          </ul>
        </>
      )}

      <h2 className="subtitulo">Pessoas</h2>
      {membros === null ? (
        !erro && <p className="muted">Carregando…</p>
      ) : (
        <ul className="lista">
          {membros.map((m) => (
            <li key={m.user_id} className="cartao linha-mov">
              <div className="linha-mov__topo">
                <strong>{m.name}{m.user_id === eu && " (você)"}</strong>
                <span className="small muted">{m.email} · desde {formatarData(m.joined_at)}</span>
              </div>
              {gerenciar && m.user_id !== eu && podeMexerEm(sessao.papel, m.role) ? (
                <div className="form__duas">
                  <div className="campo">
                    <label>
                      Papel
                      <select
                        value={m.role}
                        onChange={(e) => {
                          const novo = e.target.value as Papel;
                          if (window.confirm(`Mudar ${m.name} para ${nomePapel(novo)}?`)) {
                            void acao(() => api("PATCH", `/tenant/members/${m.user_id}`, { role: novo }), `${m.name} agora é ${nomePapel(novo)}.`);
                          }
                        }}
                      >
                        {papeis.map((p) => <option key={p} value={p}>{nomePapel(p)}</option>)}
                      </select>
                    </label>
                  </div>
                  <button
                    type="button"
                    className="link-botao"
                    onClick={() => {
                      if (window.confirm(`Tirar ${m.name} da empresa? A pessoa perde o acesso na hora.`)) {
                        void acao(() => api("DELETE", `/tenant/members/${m.user_id}`), `${m.name} saiu da empresa.`);
                      }
                    }}
                  >
                    Tirar da empresa
                  </button>
                </div>
              ) : (
                <span className="etiqueta">{nomePapel(m.role)}</span>
              )}
              {m.user_id === eu && !souUnicoDono && (
                <button
                  type="button"
                  className="link-botao"
                  onClick={async () => {
                    if (!window.confirm(`Sair da empresa ${sessao.empresa?.name ?? ""}? Você perde o acesso a ela.`)) return;
                    const ok = await acao(() => api("DELETE", `/tenant/members/${eu}`), "Você saiu da empresa.");
                    if (ok) { await sessao.recarregar(); router.replace("/app/empresas"); }
                  }}
                >
                  Sair desta empresa
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function Convidar({ papeis, onConvidar }: { papeis: Papel[]; onConvidar: (email: string, papel: Papel) => Promise<boolean> }) {
  const [email, setEmail] = useState("");
  const [papel, setPapel] = useState<Papel>("equipe");
  const [erro, setErro] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);

  async function enviar(e: FormEvent) {
    e.preventDefault();
    if (!emailValido(email)) {
      setErro("Informe um e-mail válido, ex.: ana@minhaloja.com.br.");
      return;
    }
    setOcupado(true);
    setErro(null);
    if (await onConvidar(email.trim().toLowerCase(), papel)) setEmail("");
    setOcupado(false);
  }

  return (
    <form className="cartao form" onSubmit={(e) => void enviar(e)}>
      <h2 className="subtitulo">Convidar alguém</h2>
      <div className="form__duas">
        <div className="campo">
          <label htmlFor="email-convite">E-mail</label>
          <input id="email-convite" type="email" inputMode="email" autoComplete="off" value={email} onChange={(e) => { setEmail(e.target.value); setErro(null); }} maxLength={254} />
        </div>
        <div className="campo">
          <label htmlFor="papel-convite">Papel</label>
          <select id="papel-convite" value={papel} onChange={(e) => setPapel(e.target.value as Papel)}>
            {papeis.map((p) => <option key={p} value={p}>{nomePapel(p)}</option>)}
          </select>
        </div>
      </div>
      <p className="small muted">A pessoa recebe um link por e-mail, válido por 7 dias. Convites pendentes contam no limite de pessoas do plano.</p>
      {erro && <p className="aviso erro" role="alert">{erro}</p>}
      <button type="submit" className="botao primario" disabled={ocupado}>{ocupado ? "Enviando…" : "Enviar convite"}</button>
    </form>
  );
}

