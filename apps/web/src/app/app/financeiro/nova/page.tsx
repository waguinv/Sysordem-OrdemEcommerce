"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { type FormEvent, Suspense, useEffect, useMemo, useState } from "react";

import { Erro } from "@/components/Acesso";
import { usePode } from "@/components/Sessao";
import { api, type Esquemas, mensagemDe } from "@/lib/api";
import { centavos } from "@/lib/caixa";
import { novaChave } from "@/lib/estoque";
import { type Categoria, type Conta, dividir, hojeISO, MAX_PARCELAS, nomeTipo, type Tipo } from "@/lib/financeiro";
import { formatarData } from "@/lib/formato";
import { moeda } from "@/lib/painel";

type Pessoa = { id: string; nome: string };
type PaginaPessoas = { items: (Esquemas["CustomerSummary"] | Esquemas["SupplierSummary"])[] };

/** ECO-FIN-02. Lançar conta a pagar ou a receber, à vista ou parcelada. */
export default function NovaConta() {
  return (
    <Suspense fallback={<p className="muted">Carregando…</p>}>
      <Formulario />
    </Suspense>
  );
}

function Formulario() {
  const pode = usePode("financeiro.lancar");
  const params = useSearchParams();
  const router = useRouter();
  const [tipo, setTipo] = useState<Tipo>(params.get("tipo") === "receber" ? "receber" : "pagar");
  const [descricao, setDescricao] = useState("");
  const [valor, setValor] = useState("");
  const [vezes, setVezes] = useState("1");
  const [vencimento, setVencimento] = useState(hojeISO());
  const [categorias, setCategorias] = useState<Categoria[]>([]);
  const [categoria, setCategoria] = useState("");
  const [novaCategoria, setNovaCategoria] = useState("");
  const [buscaPessoa, setBuscaPessoa] = useState("");
  const [achadas, setAchadas] = useState<Pessoa[]>([]);
  const [pessoa, setPessoa] = useState<Pessoa | null>(null);
  const [documento, setDocumento] = useState("");
  const [observacao, setObservacao] = useState("");
  const [erro, setErro] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);

  useEffect(() => {
    if (pode) api<Categoria[]>("GET", "/finance/categories").then(setCategorias, (e) => setErro(mensagemDe(e)));
  }, [pode]);

  // Trocar o tipo troca a lista de categorias e de pessoas (cliente ou fornecedor).
  useEffect(() => {
    setCategoria("");
    setPessoa(null);
    setBuscaPessoa("");
    setAchadas([]);
  }, [tipo]);

  const recursoPessoa = tipo === "pagar" ? "/suppliers" : "/customers";
  useEffect(() => {
    const q = buscaPessoa.trim();
    if (q.length < 2 || pessoa) {
      setAchadas([]);
      return;
    }
    const t = setTimeout(() => {
      api<PaginaPessoas>("GET", `${recursoPessoa}?${new URLSearchParams({ q, limit: "5" })}`).then(
        (r) => setAchadas(r.items.map((p) => ({ id: p.id, nome: "trade_name" in p && p.trade_name ? p.trade_name : p.name }))),
        () => setAchadas([]),
      );
    }, 300);
    return () => clearTimeout(t);
  }, [buscaPessoa, recursoPessoa, pessoa]);

  const total = centavos(valor);
  const n = Number(vezes);
  const parcelas = useMemo(() => (total && vencimento ? dividir(total, n, vencimento) : []), [total, n, vencimento]);
  const chave = useMemo(() => novaChave(), [tipo, descricao, valor, vezes, vencimento, categoria, pessoa, documento, observacao]); // eslint-disable-line react-hooks/exhaustive-deps
  const doTipo = categorias.filter((c) => c.kind === tipo);

  async function criarCategoria() {
    const nome = novaCategoria.trim();
    if (!nome) return;
    setErro(null);
    try {
      const c = await api<Categoria>("POST", "/finance/categories", { kind: tipo, name: nome });
      setCategorias((antes) => [...antes, c]);
      setCategoria(c.id);
      setNovaCategoria("");
    } catch (e) {
      setErro(mensagemDe(e));
    }
  }

  async function salvar(e: FormEvent) {
    e.preventDefault();
    if (descricao.trim().length === 0) {
      setErro("Escreva a descrição, ex.: Aluguel de janeiro.");
      return;
    }
    if (!total || total <= 0) {
      setErro("Informe o valor em reais, ex.: 1.200,00.");
      return;
    }
    if (parcelas.length === 0) {
      setErro(`Escolha de 1 a ${MAX_PARCELAS} parcelas, com pelo menos R$ 0,01 em cada.`);
      return;
    }
    setOcupado(true);
    setErro(null);
    try {
      const c = await api<Conta>(
        "POST",
        "/finance/entries",
        {
          kind: tipo,
          description: descricao.trim(),
          category_id: categoria || null,
          customer_id: tipo === "receber" ? (pessoa?.id ?? null) : null,
          supplier_id: tipo === "pagar" ? (pessoa?.id ?? null) : null,
          document: documento.trim() || null,
          notes: observacao.trim() || null,
          installments: parcelas,
        },
        { "Idempotency-Key": chave },
      );
      router.replace(`/app/financeiro/${c.id}?nova=1`);
    } catch (x) {
      setErro(mensagemDe(x));
      setOcupado(false);
    }
  }

  const voltar = <Link className="voltar" href={`/app/financeiro${tipo === "receber" ? "?tipo=receber" : ""}`}>← Financeiro</Link>;
  if (!pode) {
    return (
      <section className="pagina">
        {voltar}
        <div className="cartao"><p>Só o dono e os administradores lançam contas.</p></div>
      </section>
    );
  }

  const nomePessoa = tipo === "pagar" ? "Fornecedor" : "Cliente";
  return (
    <section className="pagina">
      {voltar}
      <h1 className="titulo-pagina">Nova conta</h1>
      <form className="form" onSubmit={(e) => void salvar(e)}>
        <div className="chips" role="group" aria-label="Tipo de conta">
          {(["pagar", "receber"] as const).map((t) => (
            <button key={t} type="button" aria-pressed={tipo === t} onClick={() => setTipo(t)}>{nomeTipo(t)}</button>
          ))}
        </div>
        <div className="campo">
          <label htmlFor="descricao">Descrição</label>
          <input id="descricao" value={descricao} onChange={(e) => setDescricao(e.target.value)} required maxLength={120}
            placeholder={tipo === "pagar" ? "Ex.: Aluguel de janeiro" : "Ex.: Venda fiada da Joana"} />
        </div>
        <div className="form__duas">
          <div className="campo">
            <label htmlFor="valor">Valor total (R$)</label>
            <input id="valor" inputMode="decimal" value={valor} onChange={(e) => setValor(e.target.value)} required placeholder="1.200,00" />
          </div>
          <div className="campo">
            <label htmlFor="vezes">Parcelas</label>
            <select id="vezes" value={vezes} onChange={(e) => setVezes(e.target.value)}>
              {Array.from({ length: MAX_PARCELAS }, (_, i) => i + 1).map((v) => (
                <option key={v} value={v}>{v === 1 ? "À vista (1x)" : `${v}x`}</option>
              ))}
            </select>
          </div>
        </div>
        <div className="campo">
          <label htmlFor="vencimento">{n > 1 ? "1º vencimento" : "Vencimento"}</label>
          <input id="vencimento" type="date" value={vencimento} onChange={(e) => setVencimento(e.target.value)} required />
        </div>
        {n > 1 && parcelas.length > 0 && (
          <ul className="small muted parcelas-previa" aria-label="Parcelas">
            {parcelas.map((p, i) => (
              <li key={p.due_date + i}>{i + 1}ª · {formatarData(p.due_date)} · {moeda(p.amount)}</li>
            ))}
          </ul>
        )}
        <div className="campo">
          <label htmlFor="categoria">Categoria</label>
          <select id="categoria" value={categoria} onChange={(e) => setCategoria(e.target.value)}>
            <option value="">Sem categoria</option>
            {doTipo.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
          </select>
        </div>
        <div className="campo-linha">
          <div className="campo">
            <label htmlFor="nova-categoria">Criar categoria</label>
            <input id="nova-categoria" value={novaCategoria} onChange={(e) => setNovaCategoria(e.target.value)} maxLength={60}
              placeholder={tipo === "pagar" ? "Ex.: Aluguel, Fornecedores" : "Ex.: Vendas a prazo"} />
          </div>
          <button type="button" className="botao" disabled={!novaCategoria.trim()} onClick={() => void criarCategoria()}>Criar</button>
        </div>
        <div className="campo">
          <label htmlFor="pessoa">{nomePessoa} (opcional)</label>
          {pessoa ? (
            <p className="campo-linha">
              <strong>{pessoa.nome}</strong>
              <button type="button" className="botao" onClick={() => { setPessoa(null); setBuscaPessoa(""); }}>Trocar</button>
            </p>
          ) : (
            <>
              <input id="pessoa" type="search" value={buscaPessoa} onChange={(e) => setBuscaPessoa(e.target.value)} maxLength={100}
                placeholder={`Buscar ${nomePessoa.toLowerCase()} pelo nome`} autoComplete="off" />
              {achadas.length > 0 && (
                <ul className="lista">
                  {achadas.map((p) => (
                    <li key={p.id}><button type="button" className="botao" onClick={() => setPessoa(p)}>{p.nome}</button></li>
                  ))}
                </ul>
              )}
            </>
          )}
        </div>
        <div className="campo">
          <label htmlFor="documento">Documento (opcional)</label>
          <input id="documento" value={documento} onChange={(e) => setDocumento(e.target.value)} maxLength={40} placeholder="Nº da nota, boleto ou recibo" />
        </div>
        <div className="campo">
          <label htmlFor="observacao">Observação (opcional)</label>
          <textarea id="observacao" value={observacao} onChange={(e) => setObservacao(e.target.value)} maxLength={500} />
        </div>
        <div className="rodape-form">
          <Erro texto={erro} />
          {total !== null && total > 0 && parcelas.length > 0 && (
            <p className="small muted" role="status">
              {nomeTipo(tipo)}: {moeda(valor ? total / 100 : 0)}{n > 1 ? ` em ${n} parcelas` : ""}, 1º vencimento em {formatarData(vencimento)}.
            </p>
          )}
          <button className="botao primario" type="submit" disabled={ocupado}>{ocupado ? "Salvando…" : "Salvar conta"}</button>
        </div>
      </form>
    </section>
  );
}
