"use client";

import Link from "next/link";
import { type FormEvent, useEffect, useMemo, useState } from "react";

import { Erro } from "@/components/Acesso";
import { usePode } from "@/components/Sessao";
import { api, ErroApi, mensagemDe } from "@/lib/api";
import { type Caixa, centavos, deApi, moedaCentavos, type MovimentoCaixa, paraApi } from "@/lib/caixa";
import { novaChave } from "@/lib/estoque";

type Tipo = "sangria" | "suprimento";

/** ECO-PDV-03. Sangria (tirar dinheiro da gaveta) ou suprimento (colocar), sempre com motivo. */
export default function MovimentoCaixaPagina() {
  const pode = usePode("caixa.operar");
  const [tipo, setTipo] = useState<Tipo>("sangria");
  const [valor, setValor] = useState("");
  const [motivo, setMotivo] = useState("");
  const [erro, setErro] = useState<string | null>(null);
  const [aviso, setAviso] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);
  const [aberto, setAberto] = useState<boolean | null>(null);

  // Sem caixa aberto não há gaveta: mostra o caminho para abrir em vez do formulário.
  useEffect(() => {
    if (pode) api<Caixa | null>("GET", "/pos/session").then((c) => setAberto(c !== null), () => setAberto(true));
  }, [pode]);
  // Mesmo lançamento, mesma chave: o reenvio não lança duas vezes.
  const chave = useMemo(() => novaChave(), [tipo, valor, motivo]); // eslint-disable-line react-hooks/exhaustive-deps

  async function lancar(e: FormEvent) {
    e.preventDefault();
    setAviso(null);
    const c = centavos(valor);
    if (c === null || c <= 0) {
      setErro("Informe o valor em reais, ex.: 100,00.");
      return;
    }
    if (motivo.trim().length < 3) {
      setErro("Escreva o motivo (pelo menos 3 letras).");
      return;
    }
    setOcupado(true);
    setErro(null);
    try {
      const m = await api<MovimentoCaixa>(
        "POST",
        "/pos/session/movements",
        { kind: tipo, amount: paraApi(c), reason: motivo.trim() },
        { "Idempotency-Key": chave },
      );
      setAviso(`${tipo === "sangria" ? "Sangria" : "Suprimento"} de ${moedaCentavos(deApi(m.amount))} lançado.`);
      setValor("");
      setMotivo("");
    } catch (x) {
      setErro(x instanceof ErroApi && x.code === "caixa_fechado" ? "O caixa está fechado: abra o caixa antes." : mensagemDe(x));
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

  if (aberto === false) {
    return (
      <section className="pagina">
        {voltar}
        <h1 className="titulo-pagina">Sangria ou suprimento</h1>
        <div className="cartao cartao-vazio">
          <p>O caixa está fechado. Abra o caixa para lançar sangria ou suprimento.</p>
          <Link className="botao primario" href="/app/caixa">Abrir o caixa</Link>
        </div>
      </section>
    );
  }

  return (
    <section className="pagina">
      {voltar}
      <h1 className="titulo-pagina">Sangria ou suprimento</h1>
      {aviso && <p className="aviso ok" role="status">{aviso}</p>}
      <form className="cartao form" onSubmit={(e) => void lancar(e)}>
        <fieldset className="form">
          <legend className="small"><strong>O que vai fazer</strong></legend>
          <label className="caixa">
            <input type="radio" name="tipo" checked={tipo === "sangria"} onChange={() => setTipo("sangria")} />
            Sangria: tirar dinheiro da gaveta (ex.: levar ao banco)
          </label>
          <label className="caixa">
            <input type="radio" name="tipo" checked={tipo === "suprimento"} onChange={() => setTipo("suprimento")} />
            Suprimento: colocar dinheiro na gaveta (ex.: mais troco)
          </label>
        </fieldset>
        <div className="campo campo--curto">
          <label htmlFor="valor">Valor (R$)</label>
          <input id="valor" inputMode="decimal" value={valor} onChange={(e) => { setValor(e.target.value); setErro(null); }} placeholder="0,00" maxLength={12} />
        </div>
        <div className="campo">
          <label htmlFor="motivo">Motivo</label>
          <input id="motivo" value={motivo} onChange={(e) => { setMotivo(e.target.value); setErro(null); }} maxLength={200} />
        </div>
        <Erro texto={erro} />
        <button type="submit" className="botao primario" disabled={ocupado}>
          {ocupado ? "Lançando…" : tipo === "sangria" ? "Lançar sangria" : "Lançar suprimento"}
        </button>
      </form>
    </section>
  );
}
