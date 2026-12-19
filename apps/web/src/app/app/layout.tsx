"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { type ReactNode, useCallback, useEffect, useRef, useState } from "react";

import { AvisoVersao } from "@/components/AvisoVersao";
import { type Sessao, SessaoContexto } from "@/components/Sessao";
import { Selo } from "@/components/Selo";
import { api, type Empresa, ErroApi, type Esquemas, mensagemDe, type Usuario } from "@/lib/api";

const ITENS = [
  { href: "/app", nome: "Início", permissao: null },
  { href: "/app/caixa", nome: "Caixa", permissao: "caixa.operar" },
  { href: "/app/pedidos", nome: "Pedidos", permissao: "pedidos.ver" },
  { href: "/app/expedicao", nome: "Expedição", permissao: "pedidos.expedir" },
  { href: "/app/produtos", nome: "Produtos", permissao: "catalogo.ver" },
  { href: "/app/estoque", nome: "Estoque", permissao: "estoque.ver" },
  { href: "/app/precos", nome: "Preços", permissao: "catalogo.ver" },
  { href: "/app/financeiro", nome: "Financeiro", permissao: "financeiro.ver" },
  { href: "/app/clientes", nome: "Clientes", permissao: "clientes.ver" },
  { href: "/app/fornecedores", nome: "Fornecedores", permissao: "fornecedores.ver" },
  { href: "/app/marca", nome: "Marca", permissao: "marca.editar" },
  { href: "/app/equipe", nome: "Equipe", permissao: "membros.ver" },
  { href: "/app/configuracoes", nome: "Configurações", permissao: "empresa.ver" },
] as const;

function Menu({ caminho, permissoes }: { caminho: string; permissoes: ReadonlySet<string> }) {
  const itens = ITENS.filter((i) => i.permissao === null || permissoes.has(i.permissao));
  const nav = useRef<HTMLElement>(null);
  // No celular o menu rola de lado: traz a aba ativa para a vista (senão ela fica cortada na beirada).
  useEffect(() => {
    nav.current?.querySelector('[aria-current="page"]')?.scrollIntoView({ block: "nearest", inline: "nearest" });
  }, [caminho]);
  return (
    <nav ref={nav} className="menu" aria-label="Menu do painel">
      {itens.map((i) => {
        const ativo = i.href === "/app" ? caminho === "/app" : caminho.startsWith(i.href);
        return (
          <Link key={i.href} href={i.href} aria-current={ativo ? "page" : undefined}>
            {i.nome}
          </Link>
        );
      })}
    </nav>
  );
}

/**
 * Preciso de ajuda, sempre à mão no topo. Leva a tela de onde a pessoa veio (só a rota) e acende
 * quando a SysOrdem respondeu um chamado (confere ao abrir, a cada 5 minutos e ao voltar para a tela).
 */
function BotaoAjuda({ caminho }: { caminho: string }) {
  const [novidades, setNovidades] = useState(0);
  useEffect(() => {
    const conferir = () => {
      if (document.visibilityState !== "visible") return;
      api<{ count: number }>("GET", "/support/tickets/unread").then((r) => setNovidades(r.count), () => undefined);
    };
    conferir();
    const t = window.setInterval(conferir, 5 * 60 * 1000);
    document.addEventListener("visibilitychange", conferir);
    return () => { window.clearInterval(t); document.removeEventListener("visibilitychange", conferir); };
  }, [caminho]);
  const destino = novidades > 0 ? "/app/ajuda/chamados" : caminho.startsWith("/app/ajuda") ? "/app/ajuda" : `/app/ajuda?de=${encodeURIComponent(caminho)}`;
  return (
    <Link href={destino} className="topo__ajuda" aria-label={novidades > 0 ? `Ajuda: ${novidades} resposta(s) nova(s) do suporte` : "Preciso de ajuda"}>
      Ajuda{novidades > 0 && <span className="topo__novidade">{novidades}</span>}
    </Link>
  );
}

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
      const acesso = empresa ? await api<Esquemas["PermissionsOut"]>("GET", "/me/permissions") : null;
      setSessao({ usuario, empresa, empresas, permissoes: new Set<string>(acesso?.permissions ?? []), papel: acesso?.role ?? null });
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
            <Link href="/app/conta" className="topo__sub">{sessao.usuario.name}</Link>
          </div>
          {sessao.empresa && <BotaoAjuda caminho={caminho} />}
          {sessao.empresas.length > 1 && caminho !== "/app/empresas" && <Link href="/app/empresas">Empresas</Link>}
          <button type="button" onClick={() => void sair()}>Sair</button>
        </header>
        {sessao.empresa && <Menu caminho={caminho} permissoes={sessao.permissoes} />}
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
