"use client";

import Link from "next/link";
import { Suspense } from "react";

import { ListaCadastros } from "@/components/painel/ListaCadastros";
import { usePode } from "@/components/Sessao";
import { formatarDocumento, formatarTelefone, type ResumoCliente } from "@/lib/cadastros";

/** ECO-CLI-01. Clientes da empresa por nome, com busca e filtro ativos/inativos. */
export default function Clientes() {
  const podeCadastrar = usePode("clientes.editar");
  return (
    <Suspense fallback={<p className="muted">Carregando…</p>}>
      <ListaCadastros<ResumoCliente>
        titulo="Clientes"
        recurso="/customers"
        base="/app/clientes"
        podeCadastrar={podeCadastrar}
        rotuloNovo="Novo cliente"
        info={(c) => [formatarTelefone(c.phone), c.email, formatarDocumento(c.document)].filter(Boolean).join(" · ") || "Sem contato"}
        vazio={
          <>
            <p>Nenhum cliente ainda. Quem compra na loja virtual entra aqui sozinho; no balcão, cadastre com nome e WhatsApp.</p>
            {podeCadastrar && <Link className="botao" href="/app/clientes/novo">Cadastrar o primeiro cliente</Link>}
          </>
        }
      />
    </Suspense>
  );
}
