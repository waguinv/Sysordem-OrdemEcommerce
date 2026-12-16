"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { type FormEvent, useCallback, useEffect, useState } from "react";

import { Erro } from "@/components/Acesso";
import { usePode } from "@/components/Sessao";
import { api, type Esquemas, mensagemDe } from "@/lib/api";
import { combinacoes, LIMITE_ATRIBUTOS, LIMITE_VARIANTES, UNIDADES, valorParaApi } from "@/lib/catalogo";

type Atributo = Esquemas["AttributeOut"];
type Categoria = Esquemas["CategoryOut"];
type Modelo = Esquemas["SegmentTemplateOut"];
type Produto = Esquemas["ProductOut"];

/** ECO-CAT-02. Cadastro de produto pelo celular: dados, preço e grade (uma variante por combinação). */
export default function NovoProduto() {
  const router = useRouter();
  const podeEditar = usePode("catalogo.editar");
  const verCusto = usePode("custos.ver");
  const [atributos, setAtributos] = useState<Atributo[] | null>(null);
  const [categorias, setCategorias] = useState<Categoria[]>([]);
  const [modelos, setModelos] = useState<Modelo[]>([]);
  const [escolhidos, setEscolhidos] = useState<Record<string, string[]>>({});
  const [erro, setErro] = useState<string | null>(null);
  const [enviando, setEnviando] = useState(false);
  const [aplicando, setAplicando] = useState<string | null>(null);

  const carregar = useCallback(async () => {
    setErro(null);
    try {
      const [a, c] = await Promise.all([
        api<Atributo[]>("GET", "/catalog/attributes"),
        api<Categoria[]>("GET", "/catalog/categories"),
      ]);
      setAtributos(a);
      setCategorias(c);
      if (a.length === 0) setModelos(await api<Modelo[]>("GET", "/catalog/segment-templates"));
    } catch (e) {
      setErro(mensagemDe(e));
    }
  }, []);

  useEffect(() => { void carregar(); }, [carregar]);

  async function aplicarModelo(codigo: string) {
    setAplicando(codigo);
    setErro(null);
    try {
      await api("POST", `/catalog/segment-templates/${encodeURIComponent(codigo)}/apply`);
      await carregar();
    } catch (e) {
      setErro(mensagemDe(e));
    } finally {
      setAplicando(null);
    }
  }

  function alternar(atributo: string, valor: string) {
    setEscolhidos((antes) => {
      const atual = antes[atributo] ?? [];
      const novo = atual.includes(valor) ? atual.filter((v) => v !== valor) : [...atual, valor];
      return { ...antes, [atributo]: novo };
    });
  }

  const usados = Object.entries(escolhidos).filter(([, v]) => v.length > 0);
  const total = combinacoes(usados.map(([, v]) => v.length));
  const demais = usados.length > LIMITE_ATRIBUTOS || total > LIMITE_VARIANTES;

  async function salvar(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const preco = valorParaApi(String(f.get("preco") ?? ""));
    if (!preco) {
      setErro("Informe o preço de venda, por exemplo 59,90.");
      return;
    }
    const custoTexto = String(f.get("custo") ?? "").trim();
    const custo = custoTexto ? valorParaApi(custoTexto) : null;
    if (custoTexto && !custo) {
      setErro("Custo inválido. Use o formato 32,50 ou deixe em branco.");
      return;
    }
    if (demais) return;
    // Na ordem da grade da empresa, para os SKUs saírem sempre iguais.
    const grade = (atributos ?? [])
      .filter((a) => (escolhidos[a.id] ?? []).length > 0)
      .map((a) => ({ attribute_id: a.id, value_ids: a.values.filter((v) => escolhidos[a.id]!.includes(v.id)).map((v) => v.id) }));
    setErro(null);
    setEnviando(true);
    try {
      const p = await api<Produto>("POST", "/products", {
        name: String(f.get("nome")).trim(),
        description: String(f.get("descricao") ?? "").trim() || null,
        category_id: String(f.get("categoria") ?? "") || null,
        unit: String(f.get("unidade") ?? "un"),
        price: preco,
        cost: custo,
        grade,
      });
      router.replace(`/app/produtos/${p.id}?novo=1`);
    } catch (err) {
      setErro(mensagemDe(err));
      setEnviando(false);
    }
  }

  if (!podeEditar) {
    return (
      <section className="pagina">
        <Link className="voltar" href="/app/produtos">← Produtos</Link>
        <p className="aviso alerta">Seu papel nesta empresa só permite consultar produtos. Peça ao dono ou a um administrador.</p>
      </section>
    );
  }

  return (
    <section className="pagina">
      <Link className="voltar" href="/app/produtos">← Produtos</Link>
      <h1 className="titulo-pagina">Novo produto</h1>
      <form className="form" onSubmit={(e) => void salvar(e)}>
        <div className="campo">
          <label htmlFor="nome">Nome</label>
          <input id="nome" name="nome" required minLength={2} maxLength={120} placeholder="Ex.: Vestido Midi Linho" />
        </div>
        <div className="form__duas">
          <div className="campo">
            <label htmlFor="preco">Preço de venda (R$)</label>
            <input id="preco" name="preco" inputMode="decimal" required placeholder="59,90" />
          </div>
          {verCusto && (
            <div className="campo">
              <label htmlFor="custo">Custo (R$)</label>
              <input id="custo" name="custo" inputMode="decimal" placeholder="opcional" />
            </div>
          )}
        </div>
        <div className="form__duas">
          <div className="campo">
            <label htmlFor="categoria">Categoria</label>
            <select id="categoria" name="categoria" defaultValue="">
              <option value="">Sem categoria</option>
              {categorias.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
            </select>
          </div>
          <div className="campo">
            <label htmlFor="unidade">Unidade</label>
            <select id="unidade" name="unidade" defaultValue="un">
              {Object.entries(UNIDADES).map(([v, n]) => <option key={v} value={v}>{n}</option>)}
            </select>
          </div>
        </div>
        <div className="campo">
          <label htmlFor="descricao">Descrição</label>
          <textarea id="descricao" name="descricao" maxLength={2000} placeholder="Opcional: tecido, medidas, cuidados…" />
        </div>

        <div className="grade">
          <h2 className="bloco__titulo">Grade (tamanhos, cores…)</h2>
          {atributos === null ? (
            !erro && <p className="muted">Carregando…</p>
          ) : atributos.length === 0 ? (
            <div className="cartao cartao-vazio">
              <p>Sua empresa ainda não tem grade cadastrada. Sem grade, o produto fica com uma variante só.</p>
              {modelos.map((m) => (
                <button key={m.code} type="button" className="botao" disabled={aplicando !== null} onClick={() => void aplicarModelo(m.code)}>
                  {aplicando === m.code ? "Aplicando…" : `Usar o modelo ${m.name}`}
                </button>
              ))}
              {modelos[0] && <p className="small muted">{modelos[0].description}</p>}
            </div>
          ) : (
            <>
              <p className="small muted">Toque nos valores que este produto tem. Sem nenhum, ele fica com uma variante só.</p>
              {atributos.map((a) => (
                <fieldset key={a.id} className="grade__atributo">
                  <legend>{a.name}</legend>
                  <div className="chips">
                    {a.values.map((v) => {
                      const ligado = (escolhidos[a.id] ?? []).includes(v.id);
                      return (
                        <button key={v.id} type="button" aria-pressed={ligado} onClick={() => alternar(a.id, v.id)}>
                          {v.swatch && <span className="amostra" style={{ background: v.swatch }} aria-hidden="true" />}
                          {v.value}
                        </button>
                      );
                    })}
                  </div>
                </fieldset>
              ))}
            </>
          )}
        </div>

        <div className="rodape-form">
          <Erro texto={erro} />
          {demais ? (
            <p className="aviso alerta" role="status">
              {usados.length > LIMITE_ATRIBUTOS
                ? `Use no máximo ${LIMITE_ATRIBUTOS} tipos de grade por produto.`
                : `Isso daria ${total} variantes; o máximo é ${LIMITE_VARIANTES}. Escolha menos valores.`}
            </p>
          ) : (
            <p className="small muted" role="status">
              Vai gerar {total} {total === 1 ? "variante" : "variantes"}, todas com o mesmo preço. Depois você ajusta o preço de cada uma.
            </p>
          )}
          <button className="botao primario" type="submit" disabled={enviando || demais}>
            {enviando ? "Salvando…" : "Salvar produto"}
          </button>
        </div>
      </form>
    </section>
  );
}
