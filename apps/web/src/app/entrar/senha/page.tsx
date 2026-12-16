"use client";

import Link from "next/link";
import { type FormEvent, useState } from "react";

import { Acesso, Erro } from "@/components/Acesso";
import { api, mensagemDe } from "@/lib/api";

/** ECO-ACE-02. A resposta é a mesma exista ou não a conta (não revela e-mails cadastrados). */
export default function EsqueciSenha() {
  const [enviado, setEnviado] = useState(false);
  const [erro, setErro] = useState<string | null>(null);
  const [enviando, setEnviando] = useState(false);

  async function pedir(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setErro(null);
    setEnviando(true);
    try {
      await api("POST", "/auth/password-reset", { email: String(new FormData(e.currentTarget).get("email")).trim() });
      setEnviado(true);
    } catch (err) {
      setErro(mensagemDe(err));
    } finally {
      setEnviando(false);
    }
  }

  return (
    <Acesso titulo="Esqueci a senha">
      {enviado ? (
        <p className="aviso ok" role="status">
          Se o e-mail tiver conta, enviamos um link para criar uma senha nova. Confira também a caixa de spam.
        </p>
      ) : (
        <form onSubmit={(e) => void pedir(e)}>
          <div className="campo">
            <label htmlFor="email">E-mail da conta</label>
            <input id="email" name="email" type="email" autoComplete="email" required autoFocus />
          </div>
          <Erro texto={erro} />
          <button className="botao primario" type="submit" disabled={enviando}>
            {enviando ? "Enviando…" : "Enviar link"}
          </button>
        </form>
      )}
      <Link href="/entrar">Voltar para entrar</Link>
    </Acesso>
  );
}
