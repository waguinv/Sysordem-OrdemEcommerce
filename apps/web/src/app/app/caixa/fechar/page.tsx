"use client";

import Link from "next/link";
import { type FormEvent, useCallback, useEffect, useState } from "react";

import { Erro } from "@/components/Acesso";
import { usePode } from "@/components/Sessao";
import { api, mensagemDe } from "@/lib/api";
import { type Caixa, centavos, deApi, moedaCentavos, paraApi, textoDiferenca } from "@/lib/caixa";
import { formatarDataHora } from "@/lib/formato";

/**
 * ECO-PDV-04. Fechar o caixa contando o dinheiro da gaveta. A equipe fecha sem ver o esperado
 * (fechamento cego); quem confere o caixa vê a diferença na hora.
 */
export default function FecharCaixa() {
  const pode = usePode("caixa.operar");
  const conferir = usePode("caixa.conferir");
  const [caixa, setCaixa] = useState<Caixa | null | undefined>(undefined);
  const [contado, setContado] = useState("");
  const [nota, setNota] = useState("");
  const [erro, setErro] = useState<string | null>(null);
  const [fechado, setFechado] = useState<Caixa | null>(null);
  const [ocupado, setOcupado] = useState(false);

  const carregar = useCallback(async () => {
    setErro(null);
    try {
      setCaixa(await api<Caixa | null>("GET", "/pos/session"));
    } catch (e) {
      setErro(mensagemDe(e));
    }
  }, []);

  useEffect(() => { if (pode) void carregar(); }, [carregar, pode]);

  async function fechar(e: FormEvent) {
    e.preventDefault();
    if (!caixa) return;
    const c = centavos(contado);
    if (c === null) {
      setErro("Dinheiro contado: valor em reais, ex.: 350,00 (zero se a gaveta está vazia).");
      return;
    }
    if (!window.confirm(`Fechar o caixa nº ${caixa.number} com ${moedaCentavos(c)} contados? Depois de fechado, nada muda.`)) return;
    setOcupado(true);
    setErro(null);
    try {
      setFechado(await api<Caixa>("POST", "/pos/session/close", { session_id: caixa.id, counted_cash: paraApi(c), note: nota.trim() || null }));
    } catch (x) {
      setErro(mensagemDe(x));
    } finally {
      setOcupado(false);
    }
  }

  const voltar = <Link href="/app/caixa">← Caixa</Link>;
  if (!pode) {
    return (
      <section className="pagina">
        {voltar}
        <div className="cartao"><p>Seu acesso não inclui o caixa.</p></div>
      </section>
    );
  }

  if (fechado) {
    const dif = textoDiferenca(fechado.difference);
    return (
      <section className="pagina">
        {voltar}
        <h1 className="titulo-pagina">Caixa nº {fechado.number} fechado</h1>
        <div className="cartao bloco-config">
          <p>Contado: <strong className="num">{moedaCentavos(deApi(fechado.counted_cash ?? "0"))}</strong></p>
          {fechado.expected_cash !== null && <p>Esperado: <span className="num">{moedaCentavos(deApi(fechado.expected_cash))}</span></p>}
          {dif ? <p className={deApi(fechado.difference ?? "0") === 0 ? "aviso ok" : "aviso alerta"}>{dif}</p> : <p className="small muted">O dono ou um administrador confere a diferença.</p>}
          <p className="small muted">{fechado.sale_count} {fechado.sale_count === 1 ? "venda" : "vendas"} neste caixa.</p>
        </div>
        <div className="atalhos">
          <Link className="botao primario" href="/app/caixa">Abrir outro caixa</Link>
          {conferir && <Link className="botao" href={`/app/caixa/historico/${fechado.id}`}>Ver o resumo</Link>}
        </div>
      </section>
    );
  }

  return (
    <section className="pagina">
      {voltar}
      <h1 className="titulo-pagina">Fechar o caixa</h1>
      {caixa === undefined ? (
        <>
          <Erro texto={erro} />
          {erro ? <button type="button" className="botao" onClick={() => void carregar()}>Tentar de novo</button> : <p className="muted">Carregando…</p>}
        </>
      ) : caixa === null ? (
        <div className="cartao cartao-vazio">
          <p>Não há caixa aberto.</p>
          <Link className="botao" href="/app/caixa">Ir para o caixa</Link>
        </div>
      ) : (
        <form className="cartao form" onSubmit={(e) => void fechar(e)}>
          <p>
            Caixa nº {caixa.number}, aberto em {formatarDataHora(caixa.opened_at)} com {moedaCentavos(deApi(caixa.opening_amount))} de troco ·{" "}
            {caixa.sale_count} {caixa.sale_count === 1 ? "venda" : "vendas"}.
          </p>
          {conferir && caixa.expected_cash !== null && (
            <p className="small muted">Esperado na gaveta agora: {moedaCentavos(deApi(caixa.expected_cash))}.</p>
          )}
          <div className="campo campo--curto">
            <label htmlFor="contado">Dinheiro contado na gaveta (R$)</label>
            <input id="contado" inputMode="decimal" value={contado} onChange={(e) => { setContado(e.target.value); setErro(null); }} placeholder="0,00" maxLength={12} />
            <span className="ajuda">Conte só o dinheiro em espécie. Pix e cartão não entram aqui.</span>
          </div>
          <div className="campo">
            <label htmlFor="nota">Observação (opcional)</label>
            <input id="nota" value={nota} onChange={(e) => setNota(e.target.value)} maxLength={200} />
          </div>
          <Erro texto={erro} />
          <button type="submit" className="botao primario" disabled={ocupado}>{ocupado ? "Fechando…" : "Fechar o caixa"}</button>
        </form>
      )}
    </section>
  );
}
