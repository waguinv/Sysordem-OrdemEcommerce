"use client";

import Link from "next/link";
import { type FormEvent, useCallback, useEffect, useState } from "react";

import { Erro } from "@/components/Acesso";
import { usePode, useSessao } from "@/components/Sessao";
import { api, type Empresa, mensagemDe } from "@/lib/api";
import { formatarTelefone, telefoneValido } from "@/lib/cadastros";
import type { Mensagens } from "@/lib/configuracoes";

/** ECO-CFG-02. Nome da empresa e WhatsApp da loja. */
export default function ConfigEmpresa() {
  const sessao = useSessao();
  const podeEditar = usePode("empresa.editar");
  const [nome, setNome] = useState(sessao.empresa?.name ?? "");
  const [msg, setMsg] = useState<Mensagens | null>(null);
  const [whats, setWhats] = useState("");
  const [erro, setErro] = useState<string | null>(null);
  const [aviso, setAviso] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);

  const carregar = useCallback(async () => {
    try {
      const m = await api<Mensagens>("GET", "/messaging-settings");
      setMsg(m);
      setWhats(formatarTelefone(m.whatsapp_number) ?? "");
    } catch (e) {
      setErro(mensagemDe(e));
    }
  }, []);

  useEffect(() => { void carregar(); }, [carregar]);

  async function salvar(e: FormEvent) {
    e.preventDefault();
    setAviso(null);
    if (nome.trim().length < 2) {
      setErro("O nome precisa de pelo menos 2 letras.");
      return;
    }
    if (whats.trim() && !telefoneValido(whats)) {
      setErro("WhatsApp inválido: use o DDD, por exemplo (11) 98765-4321.");
      return;
    }
    setErro(null);
    setOcupado(true);
    try {
      if (nome.trim() !== sessao.empresa?.name) {
        await api<Empresa>("PATCH", "/tenant", { name: nome.trim() });
        await sessao.recarregar();
      }
      const atual = msg?.whatsapp_number ?? null;
      const novo = whats.trim() ? whats.replace(/\D/g, "").replace(/^55(?=\d{10,11}$)/, "") : null;
      if (novo !== atual) setMsg(await api<Mensagens>("PATCH", "/messaging-settings", { whatsapp_number: whats.trim() || null }));
      setAviso("Dados salvos.");
    } catch (e) {
      setErro(mensagemDe(e));
    } finally {
      setOcupado(false);
    }
  }

  return (
    <section className="pagina">
      <Link className="voltar" href="/app/configuracoes">← Configurações</Link>
      <h1 className="titulo-pagina">Empresa e WhatsApp</h1>
      {aviso && <p className="aviso ok" role="status">{aviso}</p>}
      <form className="form" onSubmit={(e) => void salvar(e)}>
        <div className="campo">
          <label htmlFor="nome">Nome da empresa</label>
          <input id="nome" value={nome} onChange={(e) => setNome(e.target.value)} minLength={2} maxLength={120} disabled={!podeEditar} autoComplete="organization" />
        </div>
        <div className="campo">
          <span className="rotulo">Endereço da loja</span>
          <p className="small muted">lojavirtual.sysordemsistemas.com.br/{sessao.empresa?.slug} (não muda depois de criado)</p>
        </div>
        <div className="campo">
          <label htmlFor="whats">WhatsApp da loja</label>
          <input id="whats" type="tel" value={whats} onChange={(e) => setWhats(e.target.value)} placeholder="(11) 98765-4321" disabled={!podeEditar || msg === null} autoComplete="tel" />
          <p className="small muted">
            Aparece na loja para o cliente chamar e é usado nos botões &quot;Avisar no WhatsApp&quot; dos pedidos. A mensagem abre pronta no seu
            WhatsApp e você toca em enviar.
          </p>
        </div>
        {podeEditar ? (
          <div className="rodape-form">
            <Erro texto={erro} />
            <button type="submit" className="botao primario" disabled={ocupado}>{ocupado ? "Salvando…" : "Salvar"}</button>
          </div>
        ) : (
          <>
            <Erro texto={erro} />
            <p className="small muted">Só o dono ou um administrador muda estes dados.</p>
          </>
        )}
      </form>
    </section>
  );
}
