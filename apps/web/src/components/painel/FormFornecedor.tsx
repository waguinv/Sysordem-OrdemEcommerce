"use client";

import { type FormEvent, useState } from "react";

import { Erro } from "@/components/Acesso";
import { type DadosFornecedor, nomeDocumento, problemaFornecedor } from "@/lib/cadastros";

interface Props {
  inicial: DadosFornecedor;
  tipoFixo?: boolean;
  rotulo: string;
  onSalvar: (d: DadosFornecedor) => Promise<string | null>;
}

/** Formulário de fornecedor (cadastro e edição). Só o nome é obrigatório. */
export function FormFornecedor({ inicial, tipoFixo, rotulo, onSalvar }: Props) {
  const [d, setD] = useState<DadosFornecedor>(inicial);
  const [erro, setErro] = useState<string | null>(null);
  const [enviando, setEnviando] = useState(false);
  const muda = <K extends keyof DadosFornecedor>(k: K, v: DadosFornecedor[K]) => setD((a) => ({ ...a, [k]: v }));

  async function enviar(e: FormEvent) {
    e.preventDefault();
    const problema = problemaFornecedor(d);
    if (problema) {
      setErro(problema);
      return;
    }
    setErro(null);
    setEnviando(true);
    const falha = await onSalvar(d);
    setEnviando(false);
    if (falha) setErro(falha);
  }

  return (
    <form className="form" onSubmit={(e) => void enviar(e)}>
      {!tipoFixo && (
        <fieldset className="campo">
          <legend className="rotulo">Tipo</legend>
          <div className="chips">
            <button type="button" aria-pressed={d.tipo === "pj"} onClick={() => muda("tipo", "pj")}>Empresa (CNPJ)</button>
            <button type="button" aria-pressed={d.tipo === "pf"} onClick={() => muda("tipo", "pf")}>Pessoa física</button>
          </div>
        </fieldset>
      )}
      <div className="campo">
        <label htmlFor="nome">{d.tipo === "pj" ? "Razão social" : "Nome"}</label>
        <input id="nome" value={d.nome} onChange={(e) => muda("nome", e.target.value)} required minLength={2} maxLength={120} autoComplete="off" />
      </div>
      <div className="form__duas">
        <div className="campo">
          <label htmlFor="fantasia">Nome fantasia</label>
          <input id="fantasia" value={d.fantasia} onChange={(e) => muda("fantasia", e.target.value)} maxLength={120} autoComplete="off" />
        </div>
        <div className="campo">
          <label htmlFor="documento">{nomeDocumento(d.tipo)}</label>
          <input id="documento" inputMode={d.tipo === "pf" ? "numeric" : "text"} value={d.documento} onChange={(e) => muda("documento", e.target.value)} maxLength={20} placeholder="opcional" autoComplete="off" />
        </div>
      </div>
      <div className="form__duas">
        <div className="campo">
          <label htmlFor="contato">Pessoa de contato</label>
          <input id="contato" value={d.contato} onChange={(e) => muda("contato", e.target.value)} maxLength={80} placeholder="Vendedor, representante…" autoComplete="off" />
        </div>
        <div className="campo">
          <label htmlFor="telefone">Telefone com DDD</label>
          <input id="telefone" type="tel" inputMode="tel" value={d.telefone} onChange={(e) => muda("telefone", e.target.value)} maxLength={20} placeholder="(11) 3456-7890" autoComplete="off" />
        </div>
      </div>
      <div className="campo">
        <label htmlFor="email">E-mail</label>
        <input id="email" type="email" value={d.email} onChange={(e) => muda("email", e.target.value)} maxLength={320} placeholder="opcional" autoComplete="off" />
      </div>
      <div className="campo">
        <label htmlFor="observacoes">Observações</label>
        <textarea id="observacoes" value={d.observacoes} onChange={(e) => muda("observacoes", e.target.value)} maxLength={1000} placeholder="Opcional: prazos, condições, pedido mínimo…" />
      </div>
      <div className="rodape-form">
        <Erro texto={erro} />
        <button type="submit" className="botao primario" disabled={enviando}>{enviando ? "Salvando…" : rotulo}</button>
      </div>
    </form>
  );
}
