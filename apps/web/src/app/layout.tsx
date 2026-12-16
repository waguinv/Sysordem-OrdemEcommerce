import type { Metadata, Viewport } from "next";
import { connection } from "next/server";
import type { ReactNode } from "react";

import "./globals.css";

export const metadata: Metadata = {
  title: { default: "Ordem+ E-commerce", template: "%s · Ordem+" },
  description: "Gestão comercial para MEIs e pequenas empresas.",
};

export const viewport: Viewport = { width: "device-width", initialScale: 1, themeColor: "#003B2D" };

// Toda página é gerada a cada acesso: o código da política de segurança (src/proxy.ts) muda a cada vez
// e uma página pronta no build não o teria, e o navegador bloquearia os scripts dela.
export default async function Raiz({ children }: { children: ReactNode }) {
  await connection();
  return (
    <html lang="pt-BR">
      <body>{children}</body>
    </html>
  );
}
