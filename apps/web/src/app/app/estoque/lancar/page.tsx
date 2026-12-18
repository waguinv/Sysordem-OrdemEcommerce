"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { type FormEvent, Suspense, useEffect, useMemo, useState } from "react";

import { Erro } from "@/components/Acesso";
import { usePode, useSessao } from "@/components/Sessao";
import { api, ErroApi, mensagemDe } from "@/lib/api";
import {
  diferencaContagem,
  LIMITE_ITENS_MOVIMENTO,
  type LinhaMovimento,
  linhaDeSaldo,
  montarMovimento,
  type Movimento,
  nomeItem,
  novaChave,
  quantidade,
  type Saldo,
  textoSaldoInsuficiente,
  type TipoLancamento,
  tiposPermitidos,
  UNIDADES_INTEIRAS,
} from "@/lib/estoque";

const TITULOS: Record<TipoLancamento, { botao: string; campo: string; ajuda: string }> = {
  entrada: {
    botao: "Entrada",
    campo: "Quantidade que entrou",
    ajuda: "Mercadoria que chegou do fornecedor ou da produção. Soma ao estoque.",
  },
  saida: {
    botao: "Saída",
    campo: "Quantidade que saiu",
    ajuda: "Perda, defeito, brinde ou uso interno. Tira do estoque e exige o motivo.",
  },
  ajuste: {
    botao: "Contagem",
    campo: "Quantidade contada",
    ajuda: "Digite o que você contou na prateleira: o sistema lança só a diferença.",
  },
};

/** ECO-EST-02. Lançar entrada, saída ou contagem de estoque. Lançamento não se edita: corrige-se com estorno. */
export default function Lancar() {
  return (
    <Suspense fallback={<p className="muted">Carregando…</p>}>
      <FormLancamento />
    </Suspense>
  );
}

function FormLancamento() {
  const router = useRouter();
  const params = useSearchParams();
  const sessao = useSessao();
  const verCusto = usePode("custos.ver");
  const permitidos = useMemo(() => tiposPermitidos((p) => sessao.permissoes.has(p)), [sessao.permissoes]);
  const pedido = params.get("tipo") as TipoLancamento | null;
  const [tipo, setTipo] = useState<TipoLancamento | null>(null);
  const [linhas, setLinhas] = useState<LinhaMovimento[]>([]);
  const [motivo, setMotivo] = useState("");
  const [erro, setErro] = useState<string | null>(null);
  const [enviando, setEnviando] = useState(false);

  useEffect(() => {
    if (tipo === null && permitidos.length) setTipo(pedido && permitidos.includes(pedido) ? pedido : permitidos[0]!);
  }, [tipo, pedido, permitidos]);

  // Mesma chave enquanto nada muda (um reenvio não lança duas vezes); conteúdo novo, chave nova.
  const assinatura = JSON.stringify([tipo, linhas, motivo]);
  const chave = useMemo(() => novaChave(), [assinatura]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!permitidos.length) {
    return (
      <section className="pagina">
        <Link className="voltar" href="/app/estoque">← Estoque</Link>
        <h1 className="titulo-pagina">Lançar no estoque</h1>
        <div className="cartao">
          <p>Seu acesso permite só consultar o estoque. Para lançar entradas ou ajustes, peça ao dono da empresa para liberar no seu perfil.</p>
        </div>
      </section>
    );
  }
  if (tipo === null) return <p className="muted">Carregando…</p>;

  const t = TITULOS[tipo];

  function muda(i: number, campo: "quantidade" | "custo", valor: string) {
    setLinhas((ls) => ls.map((l, j) => (j === i ? { ...l, [campo]: valor } : l)));
  }

  function adicionar(s: Saldo) {
    setErro(null);
    setLinhas((ls) => (ls.some((l) => l.variante === s.variant_id) ? ls : [...ls, linhaDeSaldo(s)]));
  }

  async function enviar(e: FormEvent) {
    e.preventDefault();
    if (!tipo) return;
    const r = montarMovimento(tipo, linhas, motivo);
    if ("problema" in r) {
      setErro(r.problema);
      return;
    }
    setErro(null);
    setEnviando(true);
    try {
      const m = await api<Movimento>("POST", "/stock/movements", r.corpo, { "Idempotency-Key": chave });
      router.push(`/app/estoque/movimentos/${m.id}?novo=1`);
    } catch (e) {
      if (e instanceof ErroApi && e.code === "saldo_insuficiente") setErro(textoSaldoInsuficiente(e.details, linhas) ?? e.message);
      else setErro(mensagemDe(e));
      setEnviando(false);
    }
  }

  return (
    <section className="pagina">
      <Link className="voltar" href="/app/estoque">← Estoque</Link>
      <h1 className="titulo-pagina">Lançar no estoque</h1>
      <form className="form" onSubmit={(e) => void enviar(e)}>
        {permitidos.length > 1 && (
          <fieldset className="campo">
            <legend className="rotulo">O que aconteceu</legend>
            <div className="chips">
              {permitidos.map((p) => (
                <button key={p} type="button" aria-pressed={tipo === p} onClick={() => { setTipo(p); setErro(null); }}>{TITULOS[p].botao}</button>
              ))}
            </div>
          </fieldset>
        )}
        <p className="small muted">{t.ajuda}</p>

        <BuscaVariante onEscolher={adicionar} jaAdicionadas={linhas.map((l) => l.variante)} cheio={linhas.length >= LIMITE_ITENS_MOVIMENTO} />

        {linhas.length > 0 && (
          <ul className="lista">
            {linhas.map((l, i) => {
              const inteiro = UNIDADES_INTEIRAS.has(l.unidade);
              const dif = tipo === "ajuste" ? diferencaContagem(l) : "";
              return (
                <li key={l.variante} className="linha-mov cartao">
                  <div className="linha-mov__topo">
                    <strong>{l.nome}</strong>
                    <span className="small muted">{l.sku} · na prateleira: {quantidade(l.fisico)}</span>
                  </div>
                  <div className="form__duas">
                    <div className="campo">
                      <label htmlFor={`q-${i}`}>{t.campo}</label>
                      <input
                        id={`q-${i}`}
                        inputMode={inteiro ? "numeric" : "decimal"}
                        value={l.quantidade}
                        onChange={(e) => muda(i, "quantidade", e.target.value)}
                        placeholder={tipo === "ajuste" ? quantidade(l.fisico) : inteiro ? "1" : "1,5"}
                        autoComplete="off"
                      />
                    </div>
                    {tipo === "entrada" && verCusto && (
                      <div className="campo">
                        <label htmlFor={`c-${i}`}>Custo por {inteiro ? "peça" : "unidade"} (R$)</label>
                        <input id={`c-${i}`} inputMode="decimal" value={l.custo} onChange={(e) => muda(i, "custo", e.target.value)} placeholder="opcional" autoComplete="off" />
                      </div>
                    )}
                  </div>
                  {dif && <p className="small">{dif === "0" ? "Sem diferença: nada será lançado para este item." : `Diferença: ${dif}`}</p>}
                  <button type="button" className="link-botao" onClick={() => setLinhas((ls) => ls.filter((_, j) => j !== i))}>Tirar da lista</button>
                </li>
              );
            })}
          </ul>
        )}

        <div className="campo">
          <label htmlFor="motivo">{tipo === "entrada" ? "Observação" : "Motivo"}</label>
          <input
            id="motivo"
            value={motivo}
            onChange={(e) => setMotivo(e.target.value)}
            maxLength={200}
            placeholder={tipo === "entrada" ? "Opcional: nota do fornecedor, lote…" : tipo === "saida" ? "Ex.: peça com defeito" : "Ex.: inventário de dezembro"}
            autoComplete="off"
          />
        </div>

        <div className="rodape-form">
          <Erro texto={erro} />
          <button type="submit" className="botao primario" disabled={enviando || linhas.length === 0}>
            {enviando ? "Lançando…" : `Lançar ${t.botao.toLowerCase()}${linhas.length ? ` (${linhas.length} ${linhas.length === 1 ? "item" : "itens"})` : ""}`}
          </button>
        </div>
      </form>
    </section>
  );
}

function BuscaVariante({ onEscolher, jaAdicionadas, cheio }: { onEscolher: (s: Saldo) => void; jaAdicionadas: string[]; cheio: boolean }) {
  const [busca, setBusca] = useState("");
  const [achados, setAchados] = useState<Saldo[] | null>(null);
  const [erro, setErro] = useState<string | null>(null);

  useEffect(() => {
    const q = busca.trim();
    if (q.length < 2) {
      setAchados(null);
      return;
    }
    let vivo = true;
    const t = setTimeout(async () => {
      try {
        const r = await api<{ items: Saldo[] }>("GET", `/stock/balances?${new URLSearchParams({ q, limit: "10" })}`);
        if (vivo) {
          setAchados(r.items);
          setErro(null);
        }
      } catch (e) {
        if (vivo) setErro(mensagemDe(e));
      }
    }, 300);
    return () => {
      vivo = false;
      clearTimeout(t);
    };
  }, [busca]);

  return (
    <div className="campo">
      <label htmlFor="busca-item">Adicionar item</label>
      <input
        id="busca-item"
        type="search"
        value={busca}
        onChange={(e) => setBusca(e.target.value)}
        placeholder="Nome do produto, SKU ou código de barras"
        maxLength={100}
        autoComplete="off"
        disabled={cheio}
      />
      <Erro texto={erro} />
      {achados && achados.length === 0 && <p className="small muted">Nada encontrado.</p>}
      {achados && achados.length > 0 && (
        <ul className="achados" aria-live="polite">
          {achados.map((s) => {
            const ja = jaAdicionadas.includes(s.variant_id);
            return (
              <li key={s.variant_id}>
                <button type="button" disabled={ja} onClick={() => { onEscolher(s); setBusca(""); }}>
                  <span>{nomeItem(s)}</span>
                  <span className="small muted">{ja ? "já na lista" : `${s.sku} · ${quantidade(s.on_hand)} na prateleira`}</span>
                </button>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
