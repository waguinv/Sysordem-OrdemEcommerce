"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useState } from "react";

import { Erro } from "@/components/Acesso";
import { Conexao } from "@/components/painel/Conexao";
import { usePode } from "@/components/Sessao";
import { api, mensagemDe } from "@/lib/api";
import { type ContaPagamento, type ProvedorPagamento, retornoConexao } from "@/lib/configuracoes";

/** ECO-CFG-03. Conta de pagamentos (Mercado Pago): conectar, ver situação, desconectar. */
export default function ConfigPagamentos() {
  return (
    <Suspense fallback={<p className="muted">Carregando…</p>}>
      <Pagamentos />
    </Suspense>
  );
}

function Pagamentos() {
  const params = useSearchParams();
  const podeConectar = usePode("pagamentos.configurar");
  const [conta, setConta] = useState<ContaPagamento | null>(null);
  const [provedores, setProvedores] = useState<ProvedorPagamento[]>([]);
  const [erro, setErro] = useState<string | null>(null);
  const retorno = retornoConexao(params.get("mp"), params.get("motivo"));

  const carregar = useCallback(async () => {
    setErro(null);
    try {
      const [c, p] = await Promise.all([
        api<ContaPagamento>("GET", "/payments/account"),
        api<ProvedorPagamento[]>("GET", "/payments/providers"),
      ]);
      setConta(c);
      setProvedores(p);
    } catch (e) {
      setErro(mensagemDe(e));
    }
  }, []);

  useEffect(() => { void carregar(); }, [carregar]);

  return (
    <section className="pagina">
      <Link className="voltar" href="/app/configuracoes">← Configurações</Link>
      <h1 className="titulo-pagina">Pagamentos</h1>
      {retorno && <p className={`aviso ${retorno.ok ? "ok" : "erro"}`} role="status">{retorno.texto}</p>}
      <p className="small muted">
        Com o Mercado Pago conectado, a loja cobra por Pix e cartão e o pedido é confirmado sozinho quando o pagamento entra. O dinheiro cai
        direto na sua conta do Mercado Pago.
      </p>
      <Erro texto={erro} />
      {conta === null ? (
        !erro && <p className="muted">Carregando…</p>
      ) : (
        <Conexao
          base="/payments"
          conta={conta}
          provedores={provedores}
          podeConectar={podeConectar}
          semPlataforma="O pagamento online ainda está sendo liberado pela SysOrdem. Enquanto isso, os pedidos podem ser pagos na entrega ou combinados pelo WhatsApp."
          onMudou={() => void carregar()}
        />
      )}
    </section>
  );
}
