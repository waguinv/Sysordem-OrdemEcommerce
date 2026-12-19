"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import { Erro } from "@/components/Acesso";
import { api, mensagemDe } from "@/lib/api";
import { nomeRecurso, type Plano, situacaoPlano, textoLimite, TODOS_RECURSOS, usoLimite } from "@/lib/conta";
import { formatarData } from "@/lib/formato";

/** ECO-PLA-01. Plano contratado: situação da assinatura, prazo, uso dos limites e recursos incluídos. */
export default function PlanoPagina() {
  const [plano, setPlano] = useState<Plano | null>(null);
  const [erro, setErro] = useState<string | null>(null);

  const carregar = useCallback(async () => {
    setErro(null);
    try {
      setPlano(await api<Plano>("GET", "/tenant/plan"));
    } catch (e) {
      setErro(mensagemDe(e));
    }
  }, []);

  useEffect(() => { void carregar(); }, [carregar]);

  if (!plano) {
    return (
      <section className="pagina">
        <h1 className="titulo-pagina">Plano contratado</h1>
        <Erro texto={erro} />
        {erro ? <button type="button" className="botao" onClick={() => void carregar()}>Tentar de novo</button> : <p className="muted">Carregando…</p>}
      </section>
    );
  }

  const s = situacaoPlano(plano);
  const prazo = plano.situation === "GRACE" ? plano.grace_until : plano.access_until;
  return (
    <section className="pagina">
      <h1 className="titulo-pagina">Plano {plano.plan_name}</h1>
      <p className={`aviso ${s.tom === "ok" ? "ok" : s.tom === "alerta" ? "alerta" : "erro"}`}>
        {s.texto}
        {prazo && ` Acesso até ${formatarData(prazo)}.`}
      </p>

      {plano.limits.length > 0 && (
        <div className="cartao bloco-config">
          <h2 className="subtitulo">Uso do plano</h2>
          {plano.limits.map((l) => {
            const uso = usoLimite(l);
            return (
              <div key={l.key} className="campo">
                <span className="small">{textoLimite(l)}</span>
                {uso !== null && (
                  <div className={`medidor${uso >= 90 ? " medidor--cheio" : ""}`} role="meter" aria-valuemin={0} aria-valuemax={100} aria-valuenow={uso} aria-label={textoLimite(l)}>
                    <span style={{ width: `${uso}%` }} />
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}

      <div className="cartao bloco-config">
        <h2 className="subtitulo">Recursos</h2>
        <ul className="lista small">
          {TODOS_RECURSOS.map((r) => (
            <li key={r}>{plano.features.includes(r) ? "✓ " : "— "}{nomeRecurso(r)}{!plano.features.includes(r) && " (fora do plano)"}</li>
          ))}
        </ul>
      </div>

      <div className="cartao bloco-config">
        <p className="small">Para mudar de plano, aumentar um limite ou regularizar a assinatura, fale com a SysOrdem.</p>
        <Link className="botao" href="/app/ajuda?de=%2Fapp%2Fplano">Falar com a SysOrdem</Link>
      </div>
    </section>
  );
}
