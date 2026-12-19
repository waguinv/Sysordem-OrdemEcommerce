"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useState } from "react";

import { Erro } from "@/components/Acesso";
import { usePode } from "@/components/Sessao";
import { api, mensagemDe } from "@/lib/api";
import { type Etapa, ETAPAS, nomeSituacaoTarefa, type ResumoTarefa, tomTarefa } from "@/lib/expedicao";
import { formatarDataHora } from "@/lib/formato";

/** ECO-EXP-01. Fila da expedição por etapa: retirada primeiro, depois o pedido pago há mais tempo. */
export default function Expedicao() {
  return (
    <Suspense fallback={<p className="muted">Carregando…</p>}>
      <Fila />
    </Suspense>
  );
}

function Fila() {
  const router = useRouter();
  const params = useSearchParams();
  const pode = usePode("pedidos.expedir");
  const etapa = (ETAPAS.find((e) => e.valor === params.get("etapa"))?.valor ?? "separar") as Etapa;
  const [tarefas, setTarefas] = useState<ResumoTarefa[] | null>(null);
  const [erro, setErro] = useState<string | null>(null);

  const carregar = useCallback(async () => {
    setErro(null);
    setTarefas(null);
    try {
      setTarefas(await api<ResumoTarefa[]>("GET", `/fulfillment/tasks?stage=${etapa}`));
    } catch (e) {
      setErro(mensagemDe(e));
    }
  }, [etapa]);

  useEffect(() => { if (pode) void carregar(); }, [carregar, pode]);

  if (!pode) {
    return (
      <section className="pagina">
        <h1 className="titulo-pagina">Expedição</h1>
        <div className="cartao"><p>Seu acesso não inclui a expedição. Peça ao dono da loja, se precisar separar pedidos.</p></div>
      </section>
    );
  }

  const info = ETAPAS.find((e) => e.valor === etapa)!;
  return (
    <section className="pagina">
      <div className="pagina__topo">
        <h1 className="titulo-pagina">Expedição</h1>
      </div>
      <div className="atalhos">
        <Link className="botao" href="/app/expedicao/romaneios">Romaneios de saída</Link>
        <Link className="botao" href="/app/expedicao/retirada">Retirada no balcão</Link>
      </div>
      <nav className="segmentos" aria-label="Etapas da expedição">
        {ETAPAS.map((e) => (
          <button
            key={e.valor}
            type="button"
            aria-pressed={e.valor === etapa}
            onClick={() => router.replace(`/app/expedicao?etapa=${e.valor}`, { scroll: false })}
          >
            {e.nome}
          </button>
        ))}
      </nav>
      <Erro texto={erro} />
      {erro && <button type="button" className="botao" onClick={() => void carregar()}>Tentar de novo</button>}
      {tarefas === null ? (
        !erro && <p className="muted">Carregando…</p>
      ) : tarefas.length === 0 ? (
        <div className="cartao cartao-vazio">
          <p>{info.vazio}</p>
          <Link className="botao" href="/app/pedidos">Ver pedidos</Link>
        </div>
      ) : (
        <ul className="lista" aria-live="polite">
          {tarefas.map((t) => (
            <li key={t.id}>
              <Link className="item-pedido cartao" href={`/app/expedicao/${t.id}`}>
                <span className="item-pedido__titulo">
                  Pedido nº {t.order_number}
                  <span className={`etiqueta etiqueta--${tomTarefa(t.status)}`}>{nomeSituacaoTarefa(t.status)}</span>
                  {t.delivery_method === "retirada" && <span className="etiqueta etiqueta--alerta">Retirada</span>}
                </span>
                <span className="item-pedido__info small muted">
                  {t.customer_name ?? "Sem cliente"} · {t.items_count} {t.items_count === 1 ? "peça" : "peças"} · pago em{" "}
                  {formatarDataHora(t.confirmed_at)}
                </span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
