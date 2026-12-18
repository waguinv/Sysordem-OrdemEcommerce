"use client";

import Link from "next/link";
import { useParams, useSearchParams } from "next/navigation";
import { type FormEvent, Suspense, useCallback, useEffect, useState } from "react";

import { Erro } from "@/components/Acesso";
import { usePode } from "@/components/Sessao";
import { api, ErroApi, mensagemDe } from "@/lib/api";
import { type Movimento, NOMES_MOVIMENTO, podeEstornar, quantidade } from "@/lib/estoque";
import { formatarDataHora } from "@/lib/formato";
import { moeda } from "@/lib/painel";

/** ECO-EST-04. Um movimento do estoque com seus itens; estornar quando foi lançado errado. */
export default function MovimentoPagina() {
  return (
    <Suspense fallback={<p className="muted">Carregando…</p>}>
      <DetalheMovimento />
    </Suspense>
  );
}

function DetalheMovimento() {
  const { id } = useParams<{ id: string }>();
  const params = useSearchParams();
  const podeAjustar = usePode("estoque.ajustar");
  const [m, setM] = useState<Movimento | null>(null);
  const [erro, setErro] = useState<string | null>(null);
  const [naoAchou, setNaoAchou] = useState(false);
  const [aviso, setAviso] = useState<string | null>(params.get("novo") ? "Lançamento feito. O saldo já foi atualizado." : null);

  const carregar = useCallback(async () => {
    setErro(null);
    try {
      setM(await api<Movimento>("GET", `/stock/movements/${encodeURIComponent(id)}`));
    } catch (e) {
      if (e instanceof ErroApi && e.status === 404) setNaoAchou(true);
      else setErro(mensagemDe(e));
    }
  }, [id]);

  useEffect(() => { void carregar(); }, [carregar]);

  if (naoAchou) {
    return (
      <section className="pagina">
        <Link className="voltar" href="/app/estoque/movimentos">← Histórico</Link>
        <div className="cartao nao-encontrado"><p>Movimento não encontrado.</p></div>
      </section>
    );
  }
  if (!m) return erro ? <Erro texto={erro} /> : <p className="muted">Carregando…</p>;

  const temCusto = m.items.some((i) => i.unit_cost !== null);

  return (
    <section className="pagina">
      <Link className="voltar" href="/app/estoque/movimentos">← Histórico</Link>
      <h1 className="titulo-pagina">{NOMES_MOVIMENTO[m.type]}</h1>
      {aviso && <p className="aviso ok" role="status">{aviso}</p>}
      <div className="ficha cartao">
        <dl className="ficha__dados">
          <dt>Quando</dt><dd>{formatarDataHora(m.created_at)}</dd>
          <dt>Depósito</dt><dd>{m.warehouse.name}</dd>
          {m.reason && (<><dt>Motivo</dt><dd>{m.reason}</dd></>)}
          {m.source_type === "pedido" && m.source_id && (
            <><dt>Origem</dt><dd><Link href={`/app/pedidos/${m.source_id}`}>Ver pedido</Link></dd></>
          )}
          {m.reverses_id && (
            <><dt>Estorna</dt><dd><Link href={`/app/estoque/movimentos/${m.reverses_id}`}>o lançamento original</Link></dd></>
          )}
          {m.reversed_by_id && (
            <><dt>Situação</dt><dd>Estornado — <Link href={`/app/estoque/movimentos/${m.reversed_by_id}`}>ver estorno</Link></dd></>
          )}
        </dl>
      </div>

      <h2 className="subtitulo">Itens</h2>
      {m.items.length === 0 ? (
        <p className="small muted">A contagem bateu com o saldo: nada foi lançado.</p>
      ) : (
        <div className="tabela-rolagem">
          <table className="tabela">
            <thead>
              <tr>
                <th>Item</th>
                <th className="num">Quantidade</th>
                {temCusto && <th className="num">Custo</th>}
                <th className="num">Ficou</th>
              </tr>
            </thead>
            <tbody>
              {m.items.map((i) => {
                const q = Number(i.quantity);
                return (
                  <tr key={i.variant_id}>
                    <td>{i.product_name}<br /><span className="small muted">{i.sku}</span></td>
                    <td className="num">{q > 0 ? `+${quantidade(q)}` : quantidade(q)}</td>
                    {temCusto && <td className="num">{i.unit_cost ? moeda(i.unit_cost) : "—"}</td>}
                    <td className="num">{quantidade(i.on_hand_after)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      {podeAjustar && podeEstornar(m) && <Estornar id={m.id} onFeito={(novo) => { setAviso("Estorno lançado: o saldo voltou ao que era."); setM({ ...m, reversed_by_id: novo }); }} />}
      {m.type === "venda" && <p className="small muted">Saída por venda volta pelo cancelamento ou pela devolução do pedido.</p>}
    </section>
  );
}

function Estornar({ id, onFeito }: { id: string; onFeito: (idEstorno: string) => void }) {
  const [aberto, setAberto] = useState(false);
  const [motivo, setMotivo] = useState("");
  const [erro, setErro] = useState<string | null>(null);
  const [enviando, setEnviando] = useState(false);

  async function enviar(e: FormEvent) {
    e.preventDefault();
    if (motivo.trim().length < 3) {
      setErro("Diga o motivo do estorno (ex.: lançado em dobro).");
      return;
    }
    setErro(null);
    setEnviando(true);
    try {
      const r = await api<Movimento>("POST", `/stock/movements/${encodeURIComponent(id)}/reverse`, { reason: motivo.trim() });
      onFeito(r.id);
      setAberto(false);
    } catch (e) {
      setErro(mensagemDe(e));
    } finally {
      setEnviando(false);
    }
  }

  if (!aberto) {
    return <button type="button" className="botao" onClick={() => setAberto(true)}>Estornar este lançamento</button>;
  }
  return (
    <form className="form cartao ficha" onSubmit={(e) => void enviar(e)}>
      <h2 className="subtitulo">Estornar</h2>
      <p className="small">O estorno lança o contrário deste movimento. O original continua no histórico, marcado como estornado. Cada lançamento se estorna uma vez só.</p>
      <div className="campo">
        <label htmlFor="motivo-estorno">Motivo</label>
        <input id="motivo-estorno" value={motivo} onChange={(e) => setMotivo(e.target.value)} maxLength={200} placeholder="Ex.: lançado em dobro" autoComplete="off" />
      </div>
      <Erro texto={erro} />
      <div className="acoes-linha">
        <button type="submit" className="botao primario" disabled={enviando}>{enviando ? "Estornando…" : "Confirmar estorno"}</button>
        <button type="button" className="botao" onClick={() => setAberto(false)}>Cancelar</button>
      </div>
    </form>
  );
}
