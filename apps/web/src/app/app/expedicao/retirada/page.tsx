"use client";

import Link from "next/link";
import { useState } from "react";

import { Erro } from "@/components/Acesso";
import { LeitorCodigo } from "@/components/painel/LeitorCodigo";
import { usePode } from "@/components/Sessao";
import { api, mensagemDe } from "@/lib/api";
import { codigoRetirada, type Tarefa } from "@/lib/expedicao";

/** ECO-EXP-05. Retirada no balcão: o cliente mostra o código de 6 dígitos e o pedido é entregue. */
export default function Retirada() {
  const pode = usePode("pedidos.expedir");
  const [erro, setErro] = useState<string | null>(null);
  const [entregue, setEntregue] = useState<Tarefa | null>(null);
  const [ocupado, setOcupado] = useState(false);

  async function entregar(texto: string): Promise<boolean> {
    const codigo = codigoRetirada(texto);
    setEntregue(null);
    if (!codigo) {
      setErro("O código de retirada tem 6 números.");
      return false;
    }
    setOcupado(true);
    setErro(null);
    try {
      setEntregue(await api<Tarefa>("POST", "/fulfillment/pickups", { code: codigo }));
      return true;
    } catch (e) {
      setErro(mensagemDe(e));
      return false;
    } finally {
      setOcupado(false);
    }
  }

  const voltar = <Link href="/app/expedicao">← Expedição</Link>;
  if (!pode) {
    return (
      <section className="pagina">
        {voltar}
        <div className="cartao"><p>Seu acesso não inclui a expedição.</p></div>
      </section>
    );
  }

  return (
    <section className="pagina">
      {voltar}
      <h1 className="titulo-pagina">Retirada no balcão</h1>
      <p className="small muted">
        Peça ao cliente o código de retirada que a loja enviou quando o pedido ficou pronto. Ao confirmar, o pedido fica
        como entregue.
      </p>
      <div className="cartao bloco-config">
        <LeitorCodigo
          rotulo="Código de retirada"
          inputMode="numeric"
          maxLength={9}
          placeholder="123 456"
          ocupado={ocupado}
          onLer={entregar}
        />
      </div>
      <Erro texto={erro} />
      {entregue && (
        <div className="aviso ok" role="status">
          <p>
            <strong>Pedido nº {entregue.order_number} entregue</strong>
            {entregue.customer_name ? ` para ${entregue.customer_name}` : ""}.
          </p>
          <p className="small">
            {entregue.packages.length} {entregue.packages.length === 1 ? "volume" : "volumes"}:{" "}
            {entregue.packages.map((v) => v.code).join(", ")}. Confira se está entregando todos.
          </p>
          <Link href={`/app/pedidos/${entregue.order_id}`}>Ver o pedido</Link>
        </div>
      )}
    </section>
  );
}
