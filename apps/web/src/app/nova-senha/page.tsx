"use client";

import Link from "next/link";
import { type FormEvent, useEffect, useState } from "react";

import { Acesso, Erro } from "@/components/Acesso";
import { api, mensagemDe } from "@/lib/api";
import { tokenDoFragmento } from "@/lib/formato";

/** ECO-ACE-03. Aberta pelo link do e-mail (`/nova-senha#token=...`). */
export default function NovaSenha() {
  const [token, setToken] = useState<string | null | undefined>(undefined);
  const [pronto, setPronto] = useState(false);
  const [erro, setErro] = useState<string | null>(null);
  const [enviando, setEnviando] = useState(false);

  useEffect(() => setToken(tokenDoFragmento(window.location.hash)), []);

  async function trocar(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const senha = String(f.get("senha"));
    if (senha !== String(f.get("repetir"))) {
      setErro("As duas senhas não são iguais.");
      return;
    }
    setErro(null);
    setEnviando(true);
    try {
      await api("POST", "/auth/password-reset/confirm", { token, new_password: senha });
      setPronto(true);
    } catch (err) {
      setErro(mensagemDe(err));
    } finally {
      setEnviando(false);
    }
  }

  if (token === undefined) return <Acesso titulo="Criar nova senha"><p className="muted">Carregando…</p></Acesso>;
  return (
    <Acesso titulo="Criar nova senha">
      {pronto ? (
        <p className="aviso ok" role="status">Senha trocada. Entre com a senha nova.</p>
      ) : token === null ? (
        <p className="aviso erro" role="alert">Link incompleto. Abra de novo o link do e-mail ou peça outro.</p>
      ) : (
        <form onSubmit={(e) => void trocar(e)}>
          <div className="campo">
            <label htmlFor="senha">Senha nova</label>
            <input id="senha" name="senha" type="password" autoComplete="new-password" minLength={10} maxLength={256} required autoFocus />
            <span className="ajuda">Pelo menos 10 caracteres.</span>
          </div>
          <div className="campo">
            <label htmlFor="repetir">Repita a senha</label>
            <input id="repetir" name="repetir" type="password" autoComplete="new-password" minLength={10} required />
          </div>
          <Erro texto={erro} />
          <button className="botao primario" type="submit" disabled={enviando}>
            {enviando ? "Salvando…" : "Salvar senha"}
          </button>
        </form>
      )}
      <Link href={token === null ? "/entrar/senha" : "/entrar"}>{token === null ? "Pedir outro link" : "Ir para entrar"}</Link>
    </Acesso>
  );
}
