"use client";

import { type FormEvent, useState } from "react";

import { Erro } from "@/components/Acesso";
import {
  type DadosCliente,
  type EnderecoForm,
  enderecoVazio,
  LIMITE_ENDERECOS,
  type ListaPreco,
  nomeDocumento,
  problemaEndereco,
  UFS,
} from "@/lib/cadastros";

interface Props {
  inicial: DadosCliente;
  /** Na edição o tipo de pessoa não muda (ele decide se o documento é CPF ou CNPJ). */
  tipoFixo?: boolean;
  /** Texto do CPF mascarado: quem não tem permissão vê assim e não altera. */
  documentoMascarado?: string | null;
  listas: ListaPreco[];
  rotulo: string;
  onSalvar: (d: DadosCliente) => Promise<string | null>;
}

/** Formulário de cliente (cadastro e edição). Só o nome é obrigatório: no balcão, nome e WhatsApp bastam. */
export function FormCliente({ inicial, tipoFixo, documentoMascarado, listas, rotulo, onSalvar }: Props) {
  const [d, setD] = useState<DadosCliente>(inicial);
  const [erro, setErro] = useState<string | null>(null);
  const [enviando, setEnviando] = useState(false);
  const muda = <K extends keyof DadosCliente>(k: K, v: DadosCliente[K]) => setD((a) => ({ ...a, [k]: v }));

  function mudaEndereco(chave: string, campo: keyof EnderecoForm, valor: string | boolean) {
    setD((a) => ({
      ...a,
      enderecos: a.enderecos.map((e) => {
        if (campo === "is_default") return { ...e, is_default: e.chave === chave };
        return e.chave === chave ? { ...e, [campo]: valor } : e;
      }),
    }));
  }

  async function enviar(e: FormEvent) {
    e.preventDefault();
    const ruim = d.enderecos.map((a, i) => [i, problemaEndereco(a)] as const).find(([, p]) => p);
    if (ruim) {
      setErro(`Endereço ${ruim[0] + 1}: ${ruim[1]}.`);
      return;
    }
    setErro(null);
    setEnviando(true);
    const falha = await onSalvar(d);
    setEnviando(false);
    if (falha) setErro(falha);
  }

  const doc = nomeDocumento(d.tipo);
  const ativas = listas.filter((l) => l.kind === "personalizada" && (l.status === "ativa" || l.id === inicial.lista));

  return (
    <form className="form" onSubmit={(e) => void enviar(e)}>
      {!tipoFixo && (
        <fieldset className="campo">
          <legend className="rotulo">Tipo</legend>
          <div className="chips">
            <button type="button" aria-pressed={d.tipo === "pf"} onClick={() => muda("tipo", "pf")}>Pessoa física</button>
            <button type="button" aria-pressed={d.tipo === "pj"} onClick={() => muda("tipo", "pj")}>Empresa (CNPJ)</button>
          </div>
        </fieldset>
      )}
      <div className="campo">
        <label htmlFor="nome">{d.tipo === "pj" ? "Razão social" : "Nome"}</label>
        <input id="nome" value={d.nome} onChange={(e) => muda("nome", e.target.value)} required minLength={2} maxLength={120} autoComplete="off" />
      </div>
      {d.tipo === "pj" && (
        <div className="campo">
          <label htmlFor="fantasia">Nome fantasia</label>
          <input id="fantasia" value={d.fantasia} onChange={(e) => muda("fantasia", e.target.value)} maxLength={120} autoComplete="off" />
        </div>
      )}
      <div className="form__duas">
        <div className="campo">
          <label htmlFor="telefone">Telefone com DDD</label>
          <input id="telefone" type="tel" inputMode="tel" value={d.telefone} onChange={(e) => muda("telefone", e.target.value)} maxLength={20} placeholder="(11) 98765-4321" autoComplete="off" />
        </div>
        <div className="campo">
          <label htmlFor="documento">{doc}</label>
          {documentoMascarado ? (
            <>
              <input id="documento" value={documentoMascarado} readOnly aria-describedby="documento-ajuda" />
              <span id="documento-ajuda" className="ajuda">Só o dono ou um administrador vê o {doc} inteiro e pode trocá-lo.</span>
            </>
          ) : (
            <input id="documento" inputMode={d.tipo === "pf" ? "numeric" : "text"} value={d.documento} onChange={(e) => muda("documento", e.target.value)} maxLength={20} placeholder="opcional" autoComplete="off" />
          )}
        </div>
      </div>
      <label className="caixa">
        <input type="checkbox" checked={d.whatsapp} onChange={(e) => muda("whatsapp", e.target.checked)} />
        Este telefone é WhatsApp
      </label>
      <div className="campo">
        <label htmlFor="email">E-mail</label>
        <input id="email" type="email" value={d.email} onChange={(e) => muda("email", e.target.value)} maxLength={320} placeholder="opcional" autoComplete="off" />
      </div>
      {ativas.length > 0 && (
        <div className="campo">
          <label htmlFor="lista">Lista de preço</label>
          <select id="lista" value={d.lista} onChange={(e) => muda("lista", e.target.value)}>
            <option value="">Preço normal da loja</option>
            {ativas.map((l) => <option key={l.id} value={l.id}>{l.name}{l.status === "inativa" ? " (desligada)" : ""}</option>)}
          </select>
        </div>
      )}
      <div className="campo">
        <label htmlFor="observacoes">Observações</label>
        <textarea id="observacoes" value={d.observacoes} onChange={(e) => muda("observacoes", e.target.value)} maxLength={1000} placeholder="Opcional: preferências, medidas, como prefere ser atendido…" />
      </div>
      <label className="caixa">
        <input type="checkbox" checked={d.ofertas} onChange={(e) => muda("ofertas", e.target.checked)} />
        O cliente aceitou receber ofertas e novidades
      </label>

      <div className="bloco">
        <h2 className="bloco__titulo">Endereços</h2>
        {d.enderecos.length === 0 && <p className="small muted">Nenhum endereço. Opcional: ajuda nas entregas.</p>}
        {d.enderecos.map((a, i) => (
          <fieldset key={a.chave} className="cartao endereco-form">
            <legend className="rotulo">Endereço {i + 1}</legend>
            <div className="form__duas">
              <div className="campo">
                <label htmlFor={`cep-${a.chave}`}>CEP</label>
                <input id={`cep-${a.chave}`} inputMode="numeric" value={a.zip_code} onChange={(e) => mudaEndereco(a.chave, "zip_code", e.target.value)} maxLength={10} required placeholder="01310-100" />
              </div>
              <div className="campo">
                <label htmlFor={`apelido-${a.chave}`}>Apelido</label>
                <input id={`apelido-${a.chave}`} value={a.label} onChange={(e) => mudaEndereco(a.chave, "label", e.target.value)} maxLength={30} placeholder="Casa, Loja…" />
              </div>
            </div>
            <div className="campo">
              <label htmlFor={`rua-${a.chave}`}>Rua</label>
              <input id={`rua-${a.chave}`} value={a.street} onChange={(e) => mudaEndereco(a.chave, "street", e.target.value)} maxLength={120} required />
            </div>
            <div className="form__duas">
              <div className="campo">
                <label htmlFor={`numero-${a.chave}`}>Número</label>
                <input id={`numero-${a.chave}`} value={a.number} onChange={(e) => mudaEndereco(a.chave, "number", e.target.value)} maxLength={10} required placeholder="S/N" />
              </div>
              <div className="campo">
                <label htmlFor={`compl-${a.chave}`}>Complemento</label>
                <input id={`compl-${a.chave}`} value={a.complement} onChange={(e) => mudaEndereco(a.chave, "complement", e.target.value)} maxLength={60} />
              </div>
            </div>
            <div className="campo">
              <label htmlFor={`bairro-${a.chave}`}>Bairro</label>
              <input id={`bairro-${a.chave}`} value={a.district} onChange={(e) => mudaEndereco(a.chave, "district", e.target.value)} maxLength={60} required />
            </div>
            <div className="form__duas">
              <div className="campo">
                <label htmlFor={`cidade-${a.chave}`}>Cidade</label>
                <input id={`cidade-${a.chave}`} value={a.city} onChange={(e) => mudaEndereco(a.chave, "city", e.target.value)} maxLength={60} required />
              </div>
              <div className="campo">
                <label htmlFor={`uf-${a.chave}`}>Estado</label>
                <select id={`uf-${a.chave}`} value={a.state} onChange={(e) => mudaEndereco(a.chave, "state", e.target.value)} required>
                  <option value="">—</option>
                  {UFS.map((uf) => <option key={uf} value={uf}>{uf}</option>)}
                </select>
              </div>
            </div>
            <div className="endereco-form__acoes">
              <label className="caixa">
                <input type="radio" name="principal" checked={a.is_default} onChange={() => mudaEndereco(a.chave, "is_default", true)} />
                Principal
              </label>
              <button type="button" className="botao botao--perigo" onClick={() => muda("enderecos", d.enderecos.filter((x) => x.chave !== a.chave))}>
                Remover endereço
              </button>
            </div>
          </fieldset>
        ))}
        {d.enderecos.length < LIMITE_ENDERECOS && (
          <button type="button" className="botao" onClick={() => muda("enderecos", [...d.enderecos, enderecoVazio(d.enderecos.length === 0)])}>
            Adicionar endereço
          </button>
        )}
      </div>

      <div className="rodape-form">
        <Erro texto={erro} />
        <button type="submit" className="botao primario" disabled={enviando}>{enviando ? "Salvando…" : rotulo}</button>
      </div>
    </form>
  );
}
