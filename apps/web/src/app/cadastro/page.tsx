"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { type FormEvent, useState } from "react";

import { Acesso, Erro } from "@/components/Acesso";
import { api, ErroApi, mensagemDe } from "@/lib/api";

/**
 * ECO-ACE-05. Cadastro aberto (ADR-0043): cria a conta e já entra. A empresa vem em seguida, em
 * "Minhas empresas", com 14 dias de teste grátis (ADR-0040).
 */
export default function Cadastro() {
  const router = useRouter();
  const [erro, setErro] = useState<string | null>(null);
  const [jaTemConta, setJaTemConta] = useState(false);
  const [enviando, setEnviando] = useState(false);

  async function criar(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const senha = String(f.get("senha"));
    if (senha !== String(f.get("repetir"))) {
      setErro("As duas senhas não são iguais.");
      return;
    }
    setErro(null);
    setJaTemConta(false);
    setEnviando(true);
    try {
      await api("POST", "/auth/signup", {
        name: String(f.get("nome")).trim(),
        email: String(f.get("email")).trim(),
        password: senha,
      });
      router.replace("/app/empresas");
    } catch (err) {
      setJaTemConta(err instanceof ErroApi && err.code === "email_ja_cadastrado");
      setErro(mensagemDe(err));
    } finally {
      setEnviando(false);
    }
  }

  return (
    <Acesso titulo="Criar conta">
      <p className="muted">Teste grátis por 14 dias, sem cartão. Depois você cria a sua empresa.</p>
      <form onSubmit={(e) => void criar(e)}>
        <div className="campo">
          <label htmlFor="nome">Seu nome</label>
          <input id="nome" name="nome" autoComplete="name" maxLength={120} required autoFocus />
        </div>
        <div className="campo">
          <label htmlFor="email">E-mail</label>
          <input id="email" name="email" type="email" autoComplete="email" maxLength={320} required />
        </div>
        <div className="campo">
          <label htmlFor="senha">Senha</label>
          <input id="senha" name="senha" type="password" autoComplete="new-password" minLength={10} maxLength={256} required />
          <span className="ajuda">Pelo menos 10 caracteres.</span>
        </div>
        <div className="campo">
          <label htmlFor="repetir">Repita a senha</label>
          <input id="repetir" name="repetir" type="password" autoComplete="new-password" minLength={10} maxLength={256} required />
        </div>
        <Erro texto={erro} />
        {jaTemConta && (
          <p>
            <Link href="/entrar">Entrar</Link> · <Link href="/entrar/senha">Esqueci a senha</Link>
          </p>
        )}
        <button className="botao primario" type="submit" disabled={enviando}>
          {enviando ? "Criando…" : "Criar conta"}
        </button>
      </form>
      <Link href="/entrar">Já tenho conta</Link>
    </Acesso>
  );
}
