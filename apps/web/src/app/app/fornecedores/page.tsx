"use client";

import Link from "next/link";
import { Suspense } from "react";

import { ListaCadastros } from "@/components/painel/ListaCadastros";
import { usePode } from "@/components/Sessao";
import { formatarDocumento, formatarTelefone, type ResumoFornecedor } from "@/lib/cadastros";

/** ECO-FOR-01. Fornecedores da empresa por nome, com busca e filtro ativos/inativos. */
export default function Fornecedores() {
  const podeCadastrar = usePode("fornecedores.editar");
  return (
    <Suspense fallback={<p className="muted">Carregando…</p>}>
      <ListaCadastros<ResumoFornecedor>
        titulo="Fornecedores"
        recurso="/suppliers"
        base="/app/fornecedores"
        podeCadastrar={podeCadastrar}
        rotuloNovo="Novo fornecedor"
        info={(f) => [formatarTelefone(f.phone), formatarDocumento(f.document)].filter(Boolean).join(" · ") || "Sem contato"}
        vazio={
          <>
            <p>Nenhum fornecedor ainda. Cadastre de quem você compra tecidos, aviamentos ou mercadoria pronta.</p>
            {podeCadastrar && <Link className="botao" href="/app/fornecedores/novo">Cadastrar o primeiro fornecedor</Link>}
          </>
        }
      />
    </Suspense>
  );
}
