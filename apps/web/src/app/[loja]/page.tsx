import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";

import { faixaDePreco, inicial } from "@/lib/loja";
import { buscarLoja, buscarProdutos } from "@/lib/loja-servidor";

type Props = {
  params: Promise<{ loja: string }>;
  searchParams: Promise<{ [chave: string]: string | string[] | undefined }>;
};

const um = (v: string | string[] | undefined) => (Array.isArray(v) ? v[0] : v)?.trim() || undefined;
const UUID_RE = /^[0-9a-f-]{36}$/i;

// A vitrine está no mesmo nível do layout da loja: o modelo de título dele não vale aqui.
export async function generateMetadata({ params, searchParams }: Props): Promise<Metadata> {
  const [loja, q] = [await buscarLoja((await params).loja), um((await searchParams).q)];
  if (!loja) return {};
  const nome = loja.brand.display_name;
  return { title: { absolute: q ? `Busca: ${q.slice(0, 80)} · ${nome}` : nome } };
}

/** Vitrine da loja (ECO-LOJ-01): busca, categorias e produtos à venda, renderizada no servidor. */
export default async function Vitrine({ params, searchParams }: Props) {
  const { loja: slug } = await params;
  const filtros = await searchParams;
  const loja = await buscarLoja(slug);
  if (!loja) notFound();
  const q = um(filtros.q)?.slice(0, 80);
  const categoria = um(filtros.categoria);
  const cursor = um(filtros.pagina);
  const categoriaValida = categoria && UUID_RE.test(categoria) ? categoria : undefined;
  const pagina = await buscarProdutos(slug, { q, categoria: categoriaValida, cursor });
  if (!pagina) notFound();

  const base = `/${loja.slug}`;
  const comFiltro = (extra: Record<string, string | undefined>) => {
    const p = new URLSearchParams();
    for (const [k, v] of Object.entries({ q, categoria: categoriaValida, ...extra })) if (v) p.set(k, v);
    const s = p.toString();
    return s ? `${base}?${s}` : base;
  };
  const nomeCategoria = loja.categories.find((c) => c.id === categoriaValida)?.name;
  const filtrando = Boolean(q || categoriaValida);

  return (
    <>
      <form className="vitrine__busca" action={base} role="search">
        <label htmlFor="busca" className="loja__escondido">
          Buscar produtos
        </label>
        <input id="busca" name="q" type="search" defaultValue={q} placeholder="Buscar produtos" maxLength={80} autoComplete="off" />
        {categoriaValida ? <input type="hidden" name="categoria" value={categoriaValida} /> : null}
        <button type="submit" className="loja__botao">
          Buscar
        </button>
      </form>

      {loja.categories.length > 0 ? (
        <nav aria-label="Categorias" className="vitrine__categorias">
          <Link href={comFiltro({ categoria: undefined })} className="vitrine__categoria" aria-current={!categoriaValida ? "page" : undefined}>
            Tudo
          </Link>
          {loja.categories.map((c) => (
            <Link key={c.id} href={comFiltro({ categoria: c.id })} className="vitrine__categoria" aria-current={c.id === categoriaValida ? "page" : undefined}>
              {c.name}
            </Link>
          ))}
        </nav>
      ) : null}

      <h1 className="vitrine__titulo">{q ? `Resultados para “${q}”` : (nomeCategoria ?? "Produtos")}</h1>

      {pagina.items.length === 0 ? (
        <div className="loja__vazio">
          <p>{filtrando ? "Nenhum produto encontrado com esse filtro." : "Esta loja ainda não tem produtos à venda."}</p>
          {filtrando ? (
            <Link href={base} className="loja__botao loja__botao--contorno">
              Ver todos os produtos
            </Link>
          ) : null}
        </div>
      ) : (
        <ul className="vitrine__grade">
          {pagina.items.map((p) => (
            <li key={p.code}>
              <Link href={`${base}/p/${p.code}`} className="cartao-loja">
                <span className="cartao-loja__foto" aria-hidden="true">
                  {inicial(p.name)}
                </span>
                <span className="cartao-loja__nome">{p.name}</span>
                <span className="cartao-loja__preco">{faixaDePreco(p.price_from, p.price_to)}</span>
                {p.swatches.length > 0 ? (
                  <span className="cartao-loja__cores" aria-label={`Cores: ${p.swatches.map((s) => s.value).join(", ")}`}>
                    {p.swatches.map((s) => (
                      <span key={s.value} className="cartao-loja__cor" style={{ background: s.swatch ?? undefined }} title={s.value} />
                    ))}
                  </span>
                ) : null}
                {!p.available ? <span className="loja__selo loja__selo--esgotado">Esgotado</span> : null}
              </Link>
            </li>
          ))}
        </ul>
      )}

      {pagina.next_cursor ? (
        <p className="vitrine__mais">
          <Link href={comFiltro({ pagina: pagina.next_cursor })} className="loja__botao loja__botao--contorno">
            Ver mais produtos
          </Link>
        </p>
      ) : cursor ? (
        <p className="vitrine__mais">
          <Link href={comFiltro({})} className="loja__link">
            Voltar ao começo da lista
          </Link>
        </p>
      ) : null}
    </>
  );
}
