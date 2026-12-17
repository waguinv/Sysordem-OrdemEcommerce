import type { Metadata, Viewport } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import type { ReactNode } from "react";

import { ContadorSacola } from "@/components/loja/ContadorSacola";
import { estiloDaMarca, linkWhatsApp } from "@/lib/loja";
import { buscarLoja } from "@/lib/loja-servidor";

import "./loja.css";

type Props = { params: Promise<{ loja: string }> };

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const loja = await buscarLoja((await params).loja);
  if (!loja) return { title: "Loja não encontrada" };
  const icone = loja.brand.icon_square_url;
  return {
    title: { absolute: loja.brand.display_name, template: `%s · ${loja.brand.display_name}` },
    description: loja.brand.slogan ?? `Loja virtual de ${loja.brand.display_name}.`,
    icons: icone ? { icon: icone, apple: icone } : { icon: `/${loja.slug}/icone.svg` },
    manifest: `/${loja.slug}/manifest.webmanifest`,
    appleWebApp: { capable: true, title: loja.brand.display_name, statusBarStyle: "default" },
    openGraph: { title: loja.brand.display_name, description: loja.brand.slogan ?? undefined, type: "website", locale: "pt_BR" },
  };
}

export async function generateViewport({ params }: Props): Promise<Viewport> {
  const loja = await buscarLoja((await params).loja);
  return { width: "device-width", initialScale: 1, themeColor: loja?.brand.primary ?? "#003B2D" };
}

export default async function LayoutLoja({ children, params }: Props & { children: ReactNode }) {
  const { loja: slug } = await params;
  const loja = await buscarLoja(slug);
  if (!loja) notFound();
  const marca = loja.brand;
  const base = `/${loja.slug}`;
  return (
    <div className="loja" style={estiloDaMarca(marca)}>
      <a className="loja__pular" href="#conteudo">
        Pular para o conteúdo
      </a>
      <header className="loja__topo">
        <Link href={base} className="loja__marca" aria-label={`${marca.display_name}: início da loja`}>
          {marca.logo_light_url ? (
            <img src={marca.logo_light_url} alt={marca.display_name} className="loja__logo" />
          ) : (
            <span className="loja__nome">{marca.display_name}</span>
          )}
        </Link>
        <ContadorSacola slug={loja.slug} />
      </header>
      <main id="conteudo" className="loja__conteudo">
        {children}
      </main>
      <footer className="loja__rodape">
        <p>
          {marca.display_name}
          {marca.slogan ? ` · ${marca.slogan}` : ""}
        </p>
        <p className="loja__links">
          {loja.whatsapp ? (
            <a href={linkWhatsApp(loja.whatsapp, `Olá, ${marca.display_name}!`)} target="_blank" rel="noopener noreferrer">
              Fale com a loja no WhatsApp
            </a>
          ) : null}
          <Link href={`${base}/privacidade`}>Política de privacidade</Link>
        </p>
        <p className="loja__feita">
          Loja feita com <Link href="/">Ordem+</Link>
        </p>
      </footer>
    </div>
  );
}
