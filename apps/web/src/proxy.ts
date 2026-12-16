import { NextResponse, type NextRequest } from "next/server";

import { politicaSeguranca } from "./lib/csp";

/**
 * Política de segurança (CSP) com um código novo a cada página: só os scripts do próprio Next.js,
 * marcados com esse código, rodam. O nginx põe os demais cabeçalhos de segurança.
 */
export function proxy(request: NextRequest) {
  const nonce = btoa(crypto.randomUUID());
  const politica = politicaSeguranca(nonce, process.env.NODE_ENV === "development");

  const cabecalhos = new Headers(request.headers);
  cabecalhos.set("x-nonce", nonce);
  cabecalhos.set("Content-Security-Policy", politica);

  const resposta = NextResponse.next({ request: { headers: cabecalhos } });
  resposta.headers.set("Content-Security-Policy", politica);
  return resposta;
}

export const config = {
  // Páginas apenas: a API, os arquivos do Next e a versão publicada não passam por aqui.
  matcher: [
    {
      source: "/((?!api|health|_next/static|_next/image|favicon.ico|versao.json).*)",
      missing: [
        { type: "header", key: "next-router-prefetch" },
        { type: "header", key: "purpose", value: "prefetch" },
      ],
    },
  ],
};
