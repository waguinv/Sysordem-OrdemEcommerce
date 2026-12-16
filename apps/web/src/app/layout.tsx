import type { Metadata, Viewport } from "next";
import type { ReactNode } from "react";

import "./globals.css";

export const metadata: Metadata = {
  title: { default: "Ordem+ E-commerce", template: "%s · Ordem+" },
  description: "Gestão comercial para MEIs e pequenas empresas.",
};

export const viewport: Viewport = { width: "device-width", initialScale: 1, themeColor: "#003B2D" };

export default function Raiz({ children }: { children: ReactNode }) {
  return (
    <html lang="pt-BR">
      <body>{children}</body>
    </html>
  );
}
