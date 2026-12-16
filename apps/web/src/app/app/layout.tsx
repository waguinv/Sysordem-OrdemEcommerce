"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { type ReactNode, useCallback, useEffect, useState } from "react";

import { AvisoVersao } from "@/components/AvisoVersao";
import { type Sessao, SessaoContexto } from "@/components/Sessao";
import { Selo } from "@/components/Selo";
import { api, type Empresa, ErroApi, mensagemDe, type Usuario } from "@/lib/api";

/** Moldura do painel: confere a sessão, a empresa ativa e mostra topo, aviso de versão e selo. */
export default function Painel({ children }: { children: ReactNode }) {
  const router = useRouter();
  const caminho = usePathname();
  const [sessao, setSessao] = useState<Omit<Sessao, "recarregar"> | null>(null);
  const [erro, setErro] = useState<string | null>(null);

  const carregar = useCallback(async () => {
    try {
      const [usuario, empresas] = await Promise.all([
        api<Usuario>("GET", "/me"),
        api<Empresa[]>("GET", "/me/tenants"),
      ]);
      const empresa = empresas.find((e) => e.id === usuario.active_tenant_id) ?? null;
      setSessao({ usuario, empresa, empresas });
      setErro(null);
    } catch (e) {
      if (e instanceof ErroApi && e.status === 401) {
        router.replace(`/entrar?voltar=${encodeURIComponent(caminho)}`);
        return;
      }
      setErro(mensagemDe(e));
    }
  }, [router, caminho]);

  useEffect(() => { void carregar(); }, [carregar]);

  useEffect(() => {
    if (sessao && !sessao.empresa && caminho !== "/app/empresas") router.replace("/app/empresas");
  }, [sessao, caminho, router]);

  async function sair() {
    try {
      await api("POST", "/auth/logout");
    } finally {
      router.replace("/entrar");
    }
  }

  if (erro) {
    return (
      <main className="acesso">
        <div className="acesso__caixa">
          <p className="aviso erro" role="alert">{erro}</p>
          <button type="button" className="botao primario" onClick={() => void carregar()}>Tentar de novo</button>
          <Selo />
        </div>
      </main>
    );
  }
  if (!sessao) return <main className="acesso"><p className="muted">Carregando…</p></main>;

  return (
    <SessaoContexto.Provider value={{ ...sessao, recarregar: carregar }}>
      <div className="painel">
        <header className="topo">
          <div className="topo__texto">
            <Link href="/app" className="topo__empresa">
              {sessao.empresa?.name ?? "Ordem+ E-commerce"}
            </Link>
            <span className="topo__sub">{sessao.usuario.name}</span>
          </div>
          {sessao.empresas.length > 0 && caminho !== "/app/empresas" && <Link href="/app/empresas">Empresas</Link>}
          <button type="button" onClick={() => void sair()}>Sair</button>
        </header>
        <main className="conteudo">
          <AvisoVersao />
          {children}
        </main>
        <footer className="rodape">
          <Selo empresa={sessao.empresa?.slug ?? null} />
        </footer>
      </div>
    </SessaoContexto.Provider>
  );
}
