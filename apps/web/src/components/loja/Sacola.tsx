"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";

import { gravarSacola, lerSacolaGuardada } from "@/components/loja/ContadorSacola";
import { api, mensagemDe } from "@/lib/api";
import { alterarQuantidade, aplicarConferencia, chavePedidos, type Conferencia, inicial, type ItemSacola, lerPedidos, MAX_QUANTIDADE, type PedidoGuardado, reais } from "@/lib/loja";

type Estado =
  | { fase: "carregando" }
  | { fase: "vazia"; retirados: number }
  | { fase: "pronta"; conferencia: Conferencia; retirados: number; ajustados: number }
  | { fase: "erro"; mensagem: string };

/** Sacola (ECO-LOJ-03): guardada no aparelho; preço, estoque e subtotal conferidos no servidor. */
export function Sacola({ slug }: { slug: string }) {
  const [estado, setEstado] = useState<Estado>({ fase: "carregando" });
  const [ocupado, setOcupado] = useState(false);
  const sequencia = useRef(0);
  const base = `/${slug}`;

  const conferir = useCallback(
    async (itens: ItemSacola[]) => {
      const minha = ++sequencia.current;
      if (itens.length === 0) {
        gravarSacola(slug, []);
        setEstado({ fase: "vazia", retirados: 0 });
        return;
      }
      setOcupado(true);
      try {
        const c = await api<Conferencia>("POST", `/storefront/${encodeURIComponent(slug)}/cart/quote`, { items: itens });
        if (minha !== sequencia.current) return; // chegou uma conferência mais nova
        const corrigida = aplicarConferencia(itens, c);
        gravarSacola(slug, corrigida);
        const retirados = c.items.filter((l) => l.status === "indisponivel").length;
        const ajustados = c.items.filter((l) => l.status === "ajustado").length;
        setEstado(corrigida.length === 0 ? { fase: "vazia", retirados } : { fase: "pronta", conferencia: c, retirados, ajustados });
      } catch (e) {
        if (minha === sequencia.current) setEstado({ fase: "erro", mensagem: mensagemDe(e) });
      } finally {
        if (minha === sequencia.current) setOcupado(false);
      }
    },
    [slug],
  );

  useEffect(() => {
    // Lê o que está no aparelho só depois de montar (no servidor não há sacola).
    void conferir(lerSacolaGuardada(slug));
  }, [conferir, slug]);

  const mudar = (variante: string, quantidade: number) => void conferir(alterarQuantidade(lerSacolaGuardada(slug), variante, quantidade));

  if (estado.fase === "carregando") {
    return <p className="loja__carregando">Conferindo sua sacola…</p>;
  }
  if (estado.fase === "erro") {
    return (
      <div className="loja__vazio" role="alert">
        <p>{estado.mensagem}</p>
        <button type="button" className="loja__botao" onClick={() => void conferir(lerSacolaGuardada(slug))}>
          Tentar de novo
        </button>
      </div>
    );
  }
  if (estado.fase === "vazia") {
    return (
      <div className="loja__vazio">
        {estado.retirados > 0 ? (
          <p role="status">
            {estado.retirados === 1 ? "O item da sua sacola não está mais disponível." : "Os itens da sua sacola não estão mais disponíveis."}
          </p>
        ) : null}
        <p>Sua sacola está vazia.</p>
        <Link href={base} className="loja__botao">
          Ver produtos
        </Link>
        <MeusPedidos slug={slug} />
      </div>
    );
  }

  const { conferencia: c, retirados, ajustados } = estado;
  const linhas = c.items.filter((l) => l.status !== "indisponivel");
  return (
    <div className="sacola" aria-busy={ocupado}>
      {retirados > 0 || ajustados > 0 ? (
        <div className="sacola__aviso" role="status">
          {retirados > 0 ? <p>{retirados === 1 ? "1 item não está mais disponível e saiu da sacola." : `${retirados} itens não estão mais disponíveis e saíram da sacola.`}</p> : null}
          {ajustados > 0 ? <p>Ajustamos a quantidade ao que temos em estoque.</p> : null}
        </div>
      ) : null}
      <ul className="sacola__lista">
        {linhas.map((l) => {
          const maximo = Math.min(l.max_quantity ?? Math.max(10, l.quantity), MAX_QUANTIDADE);
          return (
            <li key={l.variant_id} className="sacola__item">
              <span className="sacola__foto" aria-hidden="true">
                {inicial(l.product_name ?? "")}
              </span>
              <div className="sacola__info">
                <Link href={`${base}/p/${l.product_code}`} className="sacola__nome">
                  {l.product_name}
                </Link>
                {l.options.length > 0 ? <span className="sacola__opcoes">{l.options.map((o) => `${o.attribute}: ${o.value}`).join(" · ")}</span> : null}
                <span className="sacola__unitario">
                  {reais(l.unit_price ?? "0")} cada{l.wholesale ? <span className="loja__selo">Preço de atacado</span> : null}
                </span>
                {l.status === "ajustado" ? <span className="sacola__ajuste">Só temos {l.max_quantity} em estoque.</span> : null}
                <div className="sacola__acoes">
                  <label>
                    <span className="loja__escondido">Quantidade de {l.product_name}</span>
                    <select value={l.quantity} disabled={ocupado} onChange={(e) => mudar(l.variant_id, Number(e.target.value))}>
                      {Array.from({ length: maximo }, (_, i) => i + 1).map((n) => (
                        <option key={n} value={n}>
                          {n}
                        </option>
                      ))}
                    </select>
                  </label>
                  <button type="button" className="loja__link sacola__remover" disabled={ocupado} onClick={() => mudar(l.variant_id, 0)}>
                    Remover<span className="loja__escondido"> {l.product_name}</span>
                  </button>
                </div>
              </div>
              <span className="sacola__total">{reais(l.line_total)}</span>
            </li>
          );
        })}
      </ul>
      <div className="sacola__resumo">
        <p className="sacola__subtotal">
          <span>
            Subtotal ({c.item_count} {c.item_count === 1 ? "peça" : "peças"})
          </span>
          <strong>{reais(c.subtotal)}</strong>
        </p>
        <p className="sacola__nota">Entrega e pagamento você escolhe na próxima etapa.</p>
        <Link href={`${base}/finalizar`} className="loja__botao" aria-disabled={ocupado}>
          Finalizar pedido
        </Link>
        <Link href={base} className="loja__botao loja__botao--contorno">
          Continuar comprando
        </Link>
      </div>
    </div>
  );
}

/** Os últimos pedidos feitos neste aparelho, para voltar à página de cada um. */
function MeusPedidos({ slug }: { slug: string }) {
  const [pedidos, setPedidos] = useState<PedidoGuardado[]>([]);
  useEffect(() => {
    try {
      setPedidos(lerPedidos(localStorage.getItem(chavePedidos(slug))));
    } catch {
      setPedidos([]);
    }
  }, [slug]);
  if (pedidos.length === 0) return null;
  return (
    <nav className="sacola__pedidos" aria-label="Seus pedidos neste aparelho">
      <p>Seus pedidos:</p>
      <ul>
        {pedidos.map((p) => (
          <li key={p.token}>
            <Link href={`/${slug}/pedido/${p.token}`} className="loja__link">
              Pedido nº {p.number}
            </Link>
          </li>
        ))}
      </ul>
    </nav>
  );
}
