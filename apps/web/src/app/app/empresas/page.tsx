"use client";

import { useRouter } from "next/navigation";
import { type FormEvent, useState } from "react";

import { Erro } from "@/components/Acesso";
import { useSessao } from "@/components/Sessao";
import { api, type Empresa, mensagemDe } from "@/lib/api";
import { sugerirEndereco } from "@/lib/formato";

const PAPEL: Record<string, string> = { dono: "Dono", administrador: "Administrador", equipe: "Equipe" };

/** ECO-EMP-01. Escolher a empresa ativa ou criar uma (nasce no teste grátis de 14 dias, ADR-0040). */
export default function Empresas() {
  const router = useRouter();
  const { empresas, empresa: ativa, recarregar } = useSessao();
  const [criando, setCriando] = useState(empresas.length === 0);
  const [endereco, setEndereco] = useState("");
  const [enderecoEditado, setEnderecoEditado] = useState(false);
  const [erro, setErro] = useState<string | null>(null);
  const [enviando, setEnviando] = useState(false);

  async function escolher(e: Empresa) {
    setErro(null);
    try {
      await api("PUT", "/auth/active-tenant", { tenant_id: e.id });
      await recarregar();
      router.replace("/app");
    } catch (err) {
      setErro(mensagemDe(err));
    }
  }

  async function criar(ev: FormEvent<HTMLFormElement>) {
    ev.preventDefault();
    const f = new FormData(ev.currentTarget);
    setErro(null);
    setEnviando(true);
    try {
      await api<Empresa>("POST", "/tenants", { name: String(f.get("nome")).trim(), slug: endereco });
      await recarregar();
      router.replace("/app");
    } catch (err) {
      setErro(mensagemDe(err));
    } finally {
      setEnviando(false);
    }
  }

  return (
    <>
      <h1>Minhas empresas</h1>
      <Erro texto={erro} />
      {empresas.length > 0 && (
        <ul className="lista">
          {empresas.map((e) => (
            <li key={e.id}>
              <button type="button" className="botao" onClick={() => void escolher(e)} aria-current={e.id === ativa?.id}>
                <span>{e.name}</span>
                <span className="muted small">{e.id === ativa?.id ? "Em uso · " : ""}{PAPEL[e.role] ?? e.role}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
      {criando ? (
        <form className="cartao" onSubmit={(e) => void criar(e)} style={{ display: "flex", flexDirection: "column", gap: 12 }}>
          <h2>{empresas.length === 0 ? "Crie sua empresa" : "Nova empresa"}</h2>
          <p className="muted small">A empresa começa com 14 dias de teste grátis.</p>
          <div className="campo">
            <label htmlFor="nome">Nome da empresa</label>
            <input
              id="nome" name="nome" required minLength={2} maxLength={120} autoFocus
              onChange={(e) => { if (!enderecoEditado) setEndereco(sugerirEndereco(e.target.value)); }}
            />
          </div>
          <div className="campo">
            <label htmlFor="endereco">Endereço da loja</label>
            <input
              id="endereco" name="endereco" required minLength={3} maxLength={40} pattern="[a-z0-9]+(-[a-z0-9]+)*"
              value={endereco} onChange={(e) => { setEnderecoEditado(true); setEndereco(e.target.value.toLowerCase()); }}
              aria-describedby="endereco-ajuda"
            />
            <span className="ajuda" id="endereco-ajuda">
              Letras minúsculas, números e hífen. A loja fica em lojavirtual.sysordemsistemas.com.br/{endereco || "sua-loja"}
            </span>
          </div>
          <button className="botao primario" type="submit" disabled={enviando}>
            {enviando ? "Criando…" : "Criar empresa"}
          </button>
          {empresas.length > 0 && (
            <button type="button" className="link-botao" onClick={() => setCriando(false)}>Cancelar</button>
          )}
        </form>
      ) : (
        <button type="button" className="botao" onClick={() => setCriando(true)}>Criar outra empresa</button>
      )}
    </>
  );
}
