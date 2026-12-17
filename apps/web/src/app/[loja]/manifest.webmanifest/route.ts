import { buscarLoja } from "@/lib/loja-servidor";

type Contexto = { params: Promise<{ loja: string }> };

/** Nome curto para a tela inicial do celular: palavras inteiras até 12 letras. */
function nomeCurto(nome: string): string {
  if (nome.length <= 12) return nome;
  let curto = "";
  for (const palavra of nome.split(/\s+/)) {
    const proximo = curto ? `${curto} ${palavra}` : palavra;
    if (proximo.length > 12) break;
    curto = proximo;
  }
  return curto || nome.slice(0, 12);
}

/** PWA de cada loja (WEB-002): nome, cores e ícone da marca publicada; abre direto na vitrine. */
export async function GET(_: Request, { params }: Contexto): Promise<Response> {
  const loja = await buscarLoja((await params).loja);
  if (!loja) return new Response("Loja não encontrada.", { status: 404 });
  const m = loja.brand;
  const base = `/${loja.slug}`;
  const manifesto = {
    id: base,
    name: m.display_name,
    short_name: nomeCurto(m.display_name),
    description: m.slogan ?? `Loja virtual de ${m.display_name}.`,
    lang: "pt-BR",
    start_url: base,
    scope: base,
    display: "standalone",
    background_color: m.background,
    theme_color: m.primary,
    icons: m.icon_square_url ? [{ src: m.icon_square_url, sizes: "any", purpose: "any" }] : [{ src: `${base}/icone.svg`, sizes: "any", type: "image/svg+xml", purpose: "any" }],
  };
  return new Response(JSON.stringify(manifesto), {
    headers: { "Content-Type": "application/manifest+json; charset=utf-8", "Cache-Control": "public, max-age=300" },
  });
}
