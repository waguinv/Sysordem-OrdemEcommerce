"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { type FormEvent, useState } from "react";

import { Acesso, Erro } from "@/components/Acesso";
import { api, type DesafioMfa, mensagemDe } from "@/lib/api";

/** Só caminhos internos ("/convite"); nunca outro site ("//x.com", "https://..."). */
function destinoSeguro(voltar: string | null): string {
  return voltar && /^\/[a-z0-9\-/]*$/.test(voltar) && !voltar.startsWith("//") ? voltar : "/app";
}

/** ECO-ACE-01. Senha e, se a pessoa ligou, o código de verificação em duas etapas (ADR-0039). */
export default function Entrar() {
  const router = useRouter();
  const [desafio, setDesafio] = useState<string | null>(null);
  const [erro, setErro] = useState<string | null>(null);
  const [enviando, setEnviando] = useState(false);

  async function entrar(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    setErro(null);
    setEnviando(true);
    try {
      if (desafio) {
        await api("POST", "/auth/mfa/verify", { challenge: desafio, code: String(f.get("codigo")).replace(/\s/g, "") });
      } else {
        const r = await api<{ mfa_required?: boolean } & Partial<DesafioMfa>>("POST", "/auth/login", {
          email: String(f.get("email")).trim(),
          password: String(f.get("senha")),
        });
        if (r.mfa_required && r.challenge) {
          setDesafio(r.challenge);
          return;
        }
      }
      router.replace(destinoSeguro(new URLSearchParams(window.location.search).get("voltar")));
    } catch (err) {
      setErro(mensagemDe(err));
    } finally {
      setEnviando(false);
    }
  }

  return (
    <Acesso titulo={desafio ? "Código de verificação" : "Entrar"}>
      <form onSubmit={(e) => void entrar(e)} noValidate={false}>
        {desafio ? (
          <div className="campo">
            <label htmlFor="codigo">Código do aplicativo autenticador</label>
            <input id="codigo" name="codigo" inputMode="numeric" autoComplete="one-time-code" required autoFocus maxLength={20} />
            <span className="ajuda">Ou um dos códigos de recuperação que você guardou.</span>
          </div>
        ) : (
          <>
            <div className="campo">
              <label htmlFor="email">E-mail</label>
              <input id="email" name="email" type="email" autoComplete="username" required autoFocus />
            </div>
            <div className="campo">
              <label htmlFor="senha">Senha</label>
              <input id="senha" name="senha" type="password" autoComplete="current-password" required />
            </div>
          </>
        )}
        <Erro texto={erro} />
        <button className="botao primario" type="submit" disabled={enviando}>
          {enviando ? "Entrando…" : desafio ? "Confirmar" : "Entrar"}
        </button>
      </form>
      {desafio ? (
        <button type="button" className="link-botao" onClick={() => { setDesafio(null); setErro(null); }}>
          Voltar para e-mail e senha
        </button>
      ) : (
        <p className="links-acesso">
          <Link href="/entrar/senha">Esqueci a senha</Link>
          <Link href="/cadastro">Criar conta</Link>
        </p>
      )}
    </Acesso>
  );
}
