"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { type FormEvent, useEffect, useState } from "react";

import { Acesso, Erro } from "@/components/Acesso";
import { api, ErroApi, type Esquemas, mensagemDe } from "@/lib/api";
import { tokenDoFragmento } from "@/lib/formato";

type Convite = Esquemas["InviteLookupOut"];
const CHAVE = "eco.convite";

/**
 * ECO-ACE-04. Aberta pelo link do e-mail (`/convite#token=...`). O token fica na sessão do navegador
 * só enquanto a pessoa entra na conta, para voltar aqui e concluir.
 */
export default function AceitarConvite() {
  const router = useRouter();
  const [token, setToken] = useState<string | null | undefined>(undefined);
  const [convite, setConvite] = useState<Convite | null>(null);
  const [precisaEntrar, setPrecisaEntrar] = useState(false);
  const [erro, setErro] = useState<string | null>(null);
  const [enviando, setEnviando] = useState(false);

  useEffect(() => {
    const t = tokenDoFragmento(window.location.hash) ?? sessionStorage.getItem(CHAVE);
    if (t) {
      sessionStorage.setItem(CHAVE, t);
      history.replaceState(null, "", "/convite");
    }
    setToken(t);
    if (!t) return;
    api<Convite>("POST", "/invites/lookup", { token: t })
      .then(setConvite)
      .catch((e: unknown) => setErro(mensagemDe(e)));
  }, []);

  async function aceitar(e?: FormEvent<HTMLFormElement>) {
    e?.preventDefault();
    const f = e ? new FormData(e.currentTarget) : null;
    setErro(null);
    setEnviando(true);
    try {
      await api("POST", "/invites/accept", {
        token,
        name: f ? String(f.get("nome")).trim() : null,
        password: f ? String(f.get("senha")) : null,
      });
      sessionStorage.removeItem(CHAVE);
      router.replace("/app");
    } catch (err) {
      if (err instanceof ErroApi && err.code === "entre_para_aceitar") setPrecisaEntrar(true);
      else setErro(mensagemDe(err));
    } finally {
      setEnviando(false);
    }
  }

  if (token === undefined) return <Acesso titulo="Convite"><p className="muted">Carregando…</p></Acesso>;
  if (token === null) {
    return (
      <Acesso titulo="Convite">
        <p className="aviso erro" role="alert">Link incompleto. Abra de novo o link do e-mail do convite.</p>
        <Link href="/entrar">Ir para entrar</Link>
      </Acesso>
    );
  }
  return (
    <Acesso titulo={convite ? `Convite de ${convite.tenant_name}` : "Convite"}>
      {convite && (
        <p className="muted">
          Para <strong>{convite.email}</strong>.
        </p>
      )}
      <Erro texto={erro} />
      {precisaEntrar ? (
        <>
          <p className="aviso alerta">Este e-mail já tem conta. Entre com a sua senha para aceitar o convite.</p>
          <Link className="botao primario" href="/entrar?voltar=/convite">Entrar para aceitar</Link>
        </>
      ) : convite && !convite.account_exists ? (
        <form onSubmit={(e) => void aceitar(e)}>
          <div className="campo">
            <label htmlFor="nome">Seu nome</label>
            <input id="nome" name="nome" autoComplete="name" required maxLength={120} autoFocus />
          </div>
          <div className="campo">
            <label htmlFor="senha">Crie uma senha</label>
            <input id="senha" name="senha" type="password" autoComplete="new-password" minLength={10} maxLength={256} required />
            <span className="ajuda">Pelo menos 10 caracteres.</span>
          </div>
          <button className="botao primario" type="submit" disabled={enviando}>
            {enviando ? "Criando conta…" : "Criar conta e aceitar"}
          </button>
        </form>
      ) : convite ? (
        <button className="botao primario" type="button" disabled={enviando} onClick={() => void aceitar()}>
          {enviando ? "Aceitando…" : "Aceitar convite"}
        </button>
      ) : null}
      <Link href="/entrar">Ir para entrar</Link>
    </Acesso>
  );
}
