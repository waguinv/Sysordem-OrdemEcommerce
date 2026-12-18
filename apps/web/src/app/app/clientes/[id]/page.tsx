"use client";

import Link from "next/link";
import { useParams, useSearchParams } from "next/navigation";
import { type FormEvent, Suspense, useCallback, useEffect, useState } from "react";

import { Erro } from "@/components/Acesso";
import { FormCliente } from "@/components/painel/FormCliente";
import { usePode } from "@/components/Sessao";
import { api, ErroApi, mensagemDe } from "@/lib/api";
import {
  alteracoesCliente,
  type Cliente,
  clienteParaForm,
  type DadosCliente,
  formatarDocumento,
  formatarTelefone,
  linhaEndereco,
  linkWhatsapp,
  type ListaPreco,
  nomeDocumento,
  vazio,
} from "@/lib/cadastros";
import { formatarDataHora } from "@/lib/formato";

/** ECO-CLI-03. Cliente: dados, endereços, editar, inativar e anonimizar (pedido do titular, LGPD). */
export default function ClientePagina() {
  return (
    <Suspense fallback={<p className="muted">Carregando…</p>}>
      <DetalheCliente />
    </Suspense>
  );
}

function DetalheCliente() {
  const { id } = useParams<{ id: string }>();
  const params = useSearchParams();
  const podeEditar = usePode("clientes.editar");
  const podeAnonimizar = usePode("clientes.anonimizar");
  const verListas = usePode("catalogo.ver");
  const [cliente, setCliente] = useState<Cliente | null>(null);
  const [listas, setListas] = useState<ListaPreco[]>([]);
  const [erro, setErro] = useState<string | null>(null);
  const [naoAchou, setNaoAchou] = useState(false);
  const [editando, setEditando] = useState(false);
  const [aviso, setAviso] = useState<string | null>(params.get("novo") ? "Cliente cadastrado." : null);
  const [ocupado, setOcupado] = useState(false);

  const carregar = useCallback(async () => {
    setErro(null);
    try {
      setCliente(await api<Cliente>("GET", `/customers/${encodeURIComponent(id)}`));
    } catch (e) {
      if (e instanceof ErroApi && e.status === 404) setNaoAchou(true);
      else setErro(mensagemDe(e));
    }
  }, [id]);

  useEffect(() => { void carregar(); }, [carregar]);
  useEffect(() => {
    if (verListas) api<ListaPreco[]>("GET", "/price-lists").then(setListas, () => setListas([]));
  }, [verListas]);

  async function salvar(d: DadosCliente): Promise<string | null> {
    if (!cliente) return null;
    const mud = alteracoesCliente(cliente, d);
    if (vazio(mud)) {
      setEditando(false);
      return null;
    }
    try {
      setCliente(await api<Cliente>("PATCH", `/customers/${cliente.id}`, mud));
      setEditando(false);
      setAviso("Alterações salvas.");
      return null;
    } catch (e) {
      return mensagemDe(e);
    }
  }

  async function mudarSituacao(status: "ativo" | "inativo") {
    if (!cliente) return;
    setOcupado(true);
    setErro(null);
    try {
      setCliente(await api<Cliente>("PATCH", `/customers/${cliente.id}`, { status }));
      setAviso(status === "inativo" ? "Cliente inativado. Ele some da lista de ativos, mas os pedidos continuam." : "Cliente reativado.");
    } catch (e) {
      setErro(mensagemDe(e));
    } finally {
      setOcupado(false);
    }
  }

  if (naoAchou) {
    return (
      <section className="pagina">
        <Link className="voltar" href="/app/clientes">← Clientes</Link>
        <div className="cartao cartao-vazio">
          <p>Cliente não encontrado. Ele pode ter sido removido ou pertencer a outra empresa.</p>
          <Link className="botao" href="/app/clientes">Ver todos os clientes</Link>
        </div>
      </section>
    );
  }
  if (!cliente) {
    return (
      <section className="pagina">
        <Link className="voltar" href="/app/clientes">← Clientes</Link>
        <Erro texto={erro} />
        {erro ? <button type="button" className="botao" onClick={() => void carregar()}>Tentar de novo</button> : <p className="muted">Carregando…</p>}
      </section>
    );
  }

  const anonimizado = cliente.anonymized_at !== null;
  const whatsapp = cliente.phone_is_whatsapp ? linkWhatsapp(cliente.phone) : null;
  const lista = listas.find((l) => l.id === cliente.price_list_id);

  if (editando) {
    return (
      <section className="pagina">
        <button type="button" className="voltar" onClick={() => setEditando(false)}>← Cancelar edição</button>
        <h1 className="titulo-pagina">Editar cliente</h1>
        <FormCliente
          inicial={clienteParaForm(cliente)}
          tipoFixo
          documentoMascarado={cliente.document_masked ? cliente.document : null}
          listas={listas}
          rotulo="Salvar alterações"
          onSalvar={salvar}
        />
      </section>
    );
  }

  return (
    <section className="pagina">
      <Link className="voltar" href="/app/clientes">← Clientes</Link>
      <div className="pagina__topo">
        <h1 className="titulo-pagina">
          {cliente.trade_name ?? cliente.name}{" "}
          {cliente.status === "inativo" && <span className="etiqueta etiqueta--apagado">Inativo</span>}
        </h1>
        {podeEditar && !anonimizado && <button type="button" className="botao" onClick={() => { setAviso(null); setEditando(true); }}>Editar</button>}
      </div>
      {aviso && <p className="aviso ok" role="status">{aviso}</p>}
      <Erro texto={erro} />
      {anonimizado && (
        <p className="aviso alerta">
          Cadastro anonimizado em {formatarDataHora(cliente.anonymized_at!)} a pedido do titular (LGPD). Os dados pessoais foram apagados e não
          podem ser recuperados; os pedidos antigos continuam, sem nome nem contato.
        </p>
      )}

      <div className="cartao ficha">
        <dl className="ficha__dados">
          {cliente.trade_name && <><dt>Razão social</dt><dd>{cliente.name}</dd></>}
          <dt>Tipo</dt>
          <dd>{cliente.kind === "pj" ? "Empresa" : "Pessoa física"}</dd>
          <dt>{nomeDocumento(cliente.kind)}</dt>
          <dd>{cliente.document ? formatarDocumento(cliente.document) : "—"}</dd>
          <dt>Telefone</dt>
          <dd>{cliente.phone ? `${formatarTelefone(cliente.phone)}${cliente.phone_is_whatsapp ? " (WhatsApp)" : ""}` : "—"}</dd>
          <dt>E-mail</dt>
          <dd>{cliente.email ?? "—"}</dd>
          {cliente.price_list_id && <><dt>Lista de preço</dt><dd>{lista?.name ?? "Personalizada"}</dd></>}
          <dt>Ofertas</dt>
          <dd>
            {cliente.accepts_marketing ? "Aceita receber" : "Não aceita"}
            {cliente.marketing_consent_at && <span className="small muted"> (desde {formatarDataHora(cliente.marketing_consent_at)})</span>}
          </dd>
          {cliente.notes && <><dt>Observações</dt><dd className="ficha__texto">{cliente.notes}</dd></>}
        </dl>
        {whatsapp && (
          <a className="botao primario" href={whatsapp} target="_blank" rel="noopener noreferrer">Conversar no WhatsApp</a>
        )}
      </div>

      {!anonimizado && (
        <div className="bloco">
          <h2 className="bloco__titulo">Endereços</h2>
          {cliente.addresses.length === 0 ? (
            <p className="small muted">Nenhum endereço cadastrado.</p>
          ) : (
            <ul className="lista">
              {cliente.addresses.map((a) => (
                <li key={a.id} className="cartao small">
                  <strong>{a.label ?? "Endereço"}</strong>
                  {a.is_default && <span className="etiqueta"> Principal</span>}
                  <br />
                  {linhaEndereco(a)}
                </li>
              ))}
            </ul>
          )}
        </div>
      )}

      <div className="bloco">
        <Link className="botao" href={`/app/pedidos?q=${encodeURIComponent(cliente.name)}`}>Ver pedidos deste cliente</Link>
        {podeEditar && !anonimizado && (
          cliente.status === "ativo" ? (
            <button type="button" className="botao" disabled={ocupado} onClick={() => void mudarSituacao("inativo")}>Inativar cliente</button>
          ) : (
            <button type="button" className="botao" disabled={ocupado} onClick={() => void mudarSituacao("ativo")}>Reativar cliente</button>
          )
        )}
      </div>

      {podeAnonimizar && !anonimizado && (
        <Anonimizar
          onAnonimizar={async (motivo) => {
            try {
              setCliente(await api<Cliente>("POST", `/customers/${cliente.id}/anonymize`, { reason: motivo }));
              setAviso("Dados pessoais apagados.");
              return null;
            } catch (e) {
              return mensagemDe(e);
            }
          }}
        />
      )}
      <p className="small muted">Cadastrado em {formatarDataHora(cliente.created_at)} · alterado em {formatarDataHora(cliente.updated_at)}</p>
    </section>
  );
}

/** Pedido do titular (LGPD): irreversível, por isso pede motivo e confirmação explícita. */
function Anonimizar({ onAnonimizar }: { onAnonimizar: (motivo: string) => Promise<string | null> }) {
  const [aberto, setAberto] = useState(false);
  const [motivo, setMotivo] = useState("");
  const [certeza, setCerteza] = useState(false);
  const [erro, setErro] = useState<string | null>(null);
  const [enviando, setEnviando] = useState(false);

  async function enviar(e: FormEvent) {
    e.preventDefault();
    setEnviando(true);
    setErro(await onAnonimizar(motivo.trim()));
    setEnviando(false);
  }

  if (!aberto) {
    return (
      <button type="button" className="botao botao--perigo" onClick={() => setAberto(true)}>
        Apagar dados pessoais (pedido do titular)
      </button>
    );
  }
  return (
    <form className="cartao form" onSubmit={(e) => void enviar(e)}>
      <h2 className="bloco__titulo">Apagar dados pessoais</h2>
      <p className="small">
        Use só quando o próprio cliente pedir (LGPD). Nome, documento, contatos, observações e endereços são apagados aqui e nos pedidos
        antigos. <strong>Não dá para desfazer.</strong> Pedidos entre fechados e despachados precisam terminar ou ser cancelados antes.
      </p>
      <div className="campo">
        <label htmlFor="motivo-lgpd">Como o cliente pediu</label>
        <input id="motivo-lgpd" value={motivo} onChange={(e) => setMotivo(e.target.value)} required minLength={3} maxLength={200} placeholder="Ex.: pediu por WhatsApp em 17/12/2026" />
      </div>
      <label className="caixa">
        <input type="checkbox" checked={certeza} onChange={(e) => setCerteza(e.target.checked)} />
        Entendo que os dados serão apagados para sempre
      </label>
      <Erro texto={erro} />
      <div className="acoes-linha">
        <button type="submit" className="botao botao--perigo" disabled={enviando || !certeza || motivo.trim().length < 3}>
          {enviando ? "Apagando…" : "Apagar dados pessoais"}
        </button>
        <button type="button" className="botao" onClick={() => setAberto(false)}>Voltar</button>
      </div>
    </form>
  );
}
