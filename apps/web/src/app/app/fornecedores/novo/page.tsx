"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { FormFornecedor } from "@/components/painel/FormFornecedor";
import { usePode } from "@/components/Sessao";
import { api, ErroApi, mensagemDe } from "@/lib/api";
import { type DadosFornecedor, type Fornecedor, idDuplicado, novoFornecedorParaApi } from "@/lib/cadastros";

const INICIAL: DadosFornecedor = {
  tipo: "pj",
  nome: "",
  fantasia: "",
  documento: "",
  contato: "",
  email: "",
  telefone: "",
  observacoes: "",
};

/** ECO-FOR-02. Cadastro de fornecedor. */
export default function NovoFornecedor() {
  const router = useRouter();
  const podeEditar = usePode("fornecedores.editar");
  const [duplicado, setDuplicado] = useState<string | null>(null);

  async function salvar(d: DadosFornecedor): Promise<string | null> {
    setDuplicado(null);
    try {
      const f = await api<Fornecedor>("POST", "/suppliers", novoFornecedorParaApi(d));
      router.replace(`/app/fornecedores/${f.id}?novo=1`);
      return null;
    } catch (e) {
      if (e instanceof ErroApi) setDuplicado(idDuplicado(e.code, e.details));
      return mensagemDe(e);
    }
  }

  if (!podeEditar) {
    return (
      <section className="pagina">
        <Link className="voltar" href="/app/fornecedores">← Fornecedores</Link>
        <p className="aviso alerta">Seu papel nesta empresa não permite cadastrar fornecedores. Peça ao dono ou a um administrador.</p>
      </section>
    );
  }

  return (
    <section className="pagina">
      <Link className="voltar" href="/app/fornecedores">← Fornecedores</Link>
      <h1 className="titulo-pagina">Novo fornecedor</h1>
      {duplicado && (
        <p className="aviso alerta" role="status">
          Esse documento já está cadastrado. <Link href={`/app/fornecedores/${duplicado}`}>Abrir o cadastro existente</Link>
        </p>
      )}
      <FormFornecedor inicial={INICIAL} rotulo="Cadastrar fornecedor" onSalvar={salvar} />
    </section>
  );
}
