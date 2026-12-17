import { inicial } from "@/lib/loja";
import { buscarLoja } from "@/lib/loja-servidor";

type Contexto = { params: Promise<{ loja: string }> };

const escapar = (t: string) => t.replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);

/** Ícone do PWA quando a marca não tem ícone: a inicial da loja sobre a cor principal. */
export async function GET(_: Request, { params }: Contexto): Promise<Response> {
  const loja = await buscarLoja((await params).loja);
  if (!loja) return new Response("Loja não encontrada.", { status: 404 });
  const m = loja.brand;
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512"><rect width="512" height="512" rx="96" fill="${escapar(m.primary)}"/><text x="256" y="256" dy=".35em" text-anchor="middle" font-family="system-ui, sans-serif" font-size="280" font-weight="700" fill="${escapar(m.on_primary)}">${escapar(inicial(m.display_name))}</text></svg>`;
  return new Response(svg, {
    headers: { "Content-Type": "image/svg+xml; charset=utf-8", "Cache-Control": "public, max-age=300", "X-Content-Type-Options": "nosniff" },
  });
}
