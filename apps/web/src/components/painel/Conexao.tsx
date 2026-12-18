"use client";

import { useState } from "react";

import { Erro } from "@/components/Acesso";
import { api, mensagemDe } from "@/lib/api";
import { SITUACAO_CONTA } from "@/lib/configuracoes";
import { formatarDataHora } from "@/lib/formato";

interface Conta {
  provider: string | null;
  status: "desconectada" | "conectada" | "expirada";
  account_label: string | null;
  live_mode: boolean | null;
  connected_at: string | null;
  configured: boolean;
}

interface Provedor {
  name: string;
  label: string;
}

interface Props {
  /** "/payments" ou "/shipping" */
  base: string;
  conta: Conta;
  provedores: Provedor[];
  podeConectar: boolean;
  /** texto quando a plataforma ainda não configurou nenhum provedor */
  semPlataforma: string;
  onMudou: () => void;
}

/** Conectar (OAuth no site do provedor), ver a situação e desconectar. Tokens nunca chegam à tela. */
export function Conexao({ base, conta, provedores, podeConectar, semPlataforma, onMudou }: Props) {
  const [erro, setErro] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);
  const [confirmar, setConfirmar] = useState(false);
  const nome = provedores.find((p) => p.name === conta.provider)?.label ?? conta.provider ?? "";

  async function conectar(provider: string) {
    setErro(null);
    setOcupado(true);
    try {
      const r = await api<{ authorization_url: string }>("POST", `${base}/account/connect`, { provider });
      window.location.assign(r.authorization_url);
    } catch (e) {
      setErro(mensagemDe(e));
      setOcupado(false);
    }
  }

  async function desconectar() {
    setErro(null);
    setOcupado(true);
    try {
      await api("DELETE", `${base}/account`);
      setConfirmar(false);
      onMudou();
    } catch (e) {
      setErro(mensagemDe(e));
    } finally {
      setOcupado(false);
    }
  }

  if (!conta.configured || provedores.length === 0) {
    return <div className="cartao ficha"><p className="small">{semPlataforma}</p></div>;
  }

  return (
    <div className="cartao ficha">
      <dl className="ficha__dados">
        <dt>Situação</dt>
        <dd>
          <span className={`etiqueta ${conta.status === "conectada" ? "etiqueta--ok" : conta.status === "expirada" ? "etiqueta--alerta" : "etiqueta--apagado"}`}>
            {SITUACAO_CONTA[conta.status]}
          </span>
        </dd>
        {conta.status !== "desconectada" && (
          <>
            <dt>Conta</dt><dd>{nome}{conta.account_label ? ` · ${conta.account_label}` : ""}</dd>
            {conta.connected_at && (<><dt>Desde</dt><dd>{formatarDataHora(conta.connected_at)}</dd></>)}
          </>
        )}
      </dl>
      {conta.live_mode === false && conta.status === "conectada" && (
        <p className="aviso alerta small">Ambiente de testes: nenhuma cobrança ou envio é de verdade.</p>
      )}
      <Erro texto={erro} />
      {podeConectar ? (
        <div className="acoes-linha">
          {(conta.status !== "conectada" ? provedores : provedores.filter((p) => p.name !== conta.provider)).map((p) => (
            <button key={p.name} type="button" className="botao primario" disabled={ocupado} onClick={() => void conectar(p.name)}>
              {conta.status === "desconectada" ? `Conectar ${p.label}` : conta.status === "expirada" ? `Conectar ${p.label} de novo` : `Trocar para ${p.label}`}
            </button>
          ))}
          {conta.status !== "desconectada" &&
            (confirmar ? (
              <>
                <button type="button" className="botao botao--perigo" disabled={ocupado} onClick={() => void desconectar()}>Confirmar desconexão</button>
                <button type="button" className="botao" onClick={() => setConfirmar(false)}>Cancelar</button>
              </>
            ) : (
              <button type="button" className="botao" onClick={() => setConfirmar(true)}>Desconectar</button>
            ))}
        </div>
      ) : (
        <p className="small muted">Só o dono da empresa conecta ou desconecta contas.</p>
      )}
      {podeConectar && conta.status === "desconectada" && (
        <p className="small muted">Você vai entrar no site do provedor com a sua conta e tocar em Autorizar. A SysOrdem não vê sua senha.</p>
      )}
    </div>
  );
}
