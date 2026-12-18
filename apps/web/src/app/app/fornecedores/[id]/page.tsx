"use client";

import Link from "next/link";
import { useParams, useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useState } from "react";

import { Erro } from "@/components/Acesso";
import { FormFornecedor } from "@/components/painel/FormFornecedor";
import { usePode } from "@/components/Sessao";
import { api, ErroApi, mensagemDe } from "@/lib/api";
import {
  alteracoesFornecedor,
  type DadosFornecedor,
  formatarDocumento,
  formatarTelefone,
  type Fornecedor,
  fornecedorParaForm,
  linkWhatsapp,
  nomeDocumento,
  vazio,
} from "@/lib/cadastros";
import { formatarDataHora } from "@/lib/formato";

/** ECO-FOR-03. Fornecedor: dados, editar e inativar (fornecedor não se apaga). */
export default function FornecedorPagina() {
  return (
    <Suspense fallback={<p className="muted">Carregando…</p>}>
      <DetalheFornecedor />
    </Suspense>
  );
}

function DetalheFornecedor() {
  const { id } = useParams<{ id: string }>();
  const params = useSearchParams();
  const podeEditar = usePode("fornecedores.editar");
  const [fornecedor, setFornecedor] = useState<Fornecedor | null>(null);
  const [erro, setErro] = useState<string | null>(null);
  const [naoAchou, setNaoAchou] = useState(false);
  const [editando, setEditando] = useState(false);
  const [aviso, setAviso] = useState<string | null>(params.get("novo") ? "Fornecedor cadastrado." : null);
  const [ocupado, setOcupado] = useState(false);

  const carregar = useCallback(async () => {
    setErro(null);
    try {
      setFornecedor(await api<Fornecedor>("GET", `/suppliers/${encodeURIComponent(id)}`));
    } catch (e) {
      if (e instanceof ErroApi && e.status === 404) setNaoAchou(true);
      else setErro(mensagemDe(e));
    }
  }, [id]);

  useEffect(() => { void carregar(); }, [carregar]);

  async function salvar(d: DadosFornecedor): Promise<string | null> {
    if (!fornecedor) return null;
    const mud = alteracoesFornecedor(fornecedor, d);
    if (vazio(mud)) {
      setEditando(false);
      return null;
    }
    try {
      setFornecedor(await api<Fornecedor>("PATCH", `/suppliers/${fornecedor.id}`, mud));
      setEditando(false);
      setAviso("Alterações salvas.");
      return null;
    } catch (e) {
      return mensagemDe(e);
    }
  }

  async function mudarSituacao(status: "ativo" | "inativo") {
    if (!fornecedor) return;
    setOcupado(true);
    setErro(null);
    try {
      setFornecedor(await api<Fornecedor>("PATCH", `/suppliers/${fornecedor.id}`, { status }));
      setAviso(status === "inativo" ? "Fornecedor inativado. Ele some da lista de ativos." : "Fornecedor reativado.");
    } catch (e) {
      setErro(mensagemDe(e));
    } finally {
      setOcupado(false);
    }
  }

  if (naoAchou) {
    return (
      <section className="pagina">
        <Link className="voltar" href="/app/fornecedores">← Fornecedores</Link>
        <div className="cartao cartao-vazio">
          <p>Fornecedor não encontrado. Ele pode pertencer a outra empresa.</p>
          <Link className="botao" href="/app/fornecedores">Ver todos os fornecedores</Link>
        </div>
      </section>
    );
  }
  if (!fornecedor) {
    return (
      <section className="pagina">
        <Link className="voltar" href="/app/fornecedores">← Fornecedores</Link>
        <Erro texto={erro} />
        {erro ? <button type="button" className="botao" onClick={() => void carregar()}>Tentar de novo</button> : <p className="muted">Carregando…</p>}
      </section>
    );
  }

  if (editando) {
    return (
      <section className="pagina">
        <button type="button" className="voltar" onClick={() => setEditando(false)}>← Cancelar edição</button>
        <h1 className="titulo-pagina">Editar fornecedor</h1>
        <FormFornecedor inicial={fornecedorParaForm(fornecedor)} tipoFixo rotulo="Salvar alterações" onSalvar={salvar} />
      </section>
    );
  }

  const whatsapp = linkWhatsapp(fornecedor.phone);
  return (
    <section className="pagina">
      <Link className="voltar" href="/app/fornecedores">← Fornecedores</Link>
      <div className="pagina__topo">
        <h1 className="titulo-pagina">
          {fornecedor.trade_name ?? fornecedor.name}{" "}
          {fornecedor.status === "inativo" && <span className="etiqueta etiqueta--apagado">Inativo</span>}
        </h1>
        {podeEditar && <button type="button" className="botao" onClick={() => { setAviso(null); setEditando(true); }}>Editar</button>}
      </div>
      {aviso && <p className="aviso ok" role="status">{aviso}</p>}
      <Erro texto={erro} />
      <div className="cartao ficha">
        <dl className="ficha__dados">
          {fornecedor.trade_name && <><dt>Razão social</dt><dd>{fornecedor.name}</dd></>}
          <dt>{nomeDocumento(fornecedor.kind)}</dt>
          <dd>{fornecedor.document ? formatarDocumento(fornecedor.document) : "—"}</dd>
          <dt>Contato</dt>
          <dd>{fornecedor.contact_name ?? "—"}</dd>
          <dt>Telefone</dt>
          <dd>{fornecedor.phone ? formatarTelefone(fornecedor.phone) : "—"}</dd>
          <dt>E-mail</dt>
          <dd>{fornecedor.email ?? "—"}</dd>
          {fornecedor.notes && <><dt>Observações</dt><dd className="ficha__texto">{fornecedor.notes}</dd></>}
        </dl>
        {whatsapp && <a className="botao" href={whatsapp} target="_blank" rel="noopener noreferrer">Abrir no WhatsApp</a>}
      </div>
      {podeEditar && (
        <div className="bloco">
          {fornecedor.status === "ativo" ? (
            <button type="button" className="botao" disabled={ocupado} onClick={() => void mudarSituacao("inativo")}>Inativar fornecedor</button>
          ) : (
            <button type="button" className="botao" disabled={ocupado} onClick={() => void mudarSituacao("ativo")}>Reativar fornecedor</button>
          )}
        </div>
      )}
      <p className="small muted">Cadastrado em {formatarDataHora(fornecedor.created_at)} · alterado em {formatarDataHora(fornecedor.updated_at)}</p>
    </section>
  );
}
