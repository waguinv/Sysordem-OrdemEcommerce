import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";

import { Comprar } from "@/components/loja/Comprar";
import { faixaDePreco, inicial } from "@/lib/loja";
import { buscarLoja, buscarProduto } from "@/lib/loja-servidor";

type Props = { params: Promise<{ loja: string; codigo: string }> };

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const { loja, codigo } = await params;
  const p = await buscarProduto(loja, codigo);
  if (!p) return { title: "Produto não encontrado" };
  const descricao = p.description?.slice(0, 160) ?? `${p.name} por ${faixaDePreco(p.price_from, p.price_to)}.`;
  return { title: p.name, description: descricao, openGraph: { title: p.name, description: descricao, type: "website", locale: "pt_BR" } };
}

/** Produto na loja (ECO-LOJ-02): grade, preço e disponibilidade vindos do servidor. */
export default async function PaginaProduto({ params }: Props) {
  const { loja: slug, codigo } = await params;
  const [loja, produto] = await Promise.all([buscarLoja(slug), buscarProduto(slug, codigo)]);
  if (!loja || !produto) notFound();
  const base = `/${loja.slug}`;

  return (
    <article className="produto-loja">
      <nav aria-label="Caminho" className="produto-loja__caminho">
        <Link href={base} className="loja__link">
          Produtos
        </Link>
        {produto.category_id && produto.category_name ? (
          <>
            {" / "}
            <Link href={`${base}?categoria=${produto.category_id}`} className="loja__link">
              {produto.category_name}
            </Link>
          </>
        ) : null}
      </nav>
      <div className="produto-loja__corpo">
        <div className="produto-loja__foto" aria-hidden="true">
          {inicial(produto.name)}
        </div>
        <div className="produto-loja__info">
          <h1 className="produto-loja__nome">{produto.name}</h1>
          <Comprar slug={loja.slug} produto={produto} />
          {produto.description ? (
            <section className="produto-loja__descricao" aria-labelledby="sobre">
              <h2 id="sobre">Sobre o produto</h2>
              <p>{produto.description}</p>
            </section>
          ) : null}
        </div>
      </div>
    </article>
  );
}
