"use client";

import { useEffect } from "react";

/**
 * O Mercado Pago e o Melhor Envio voltam para o endereço configurado no servidor (hoje a raiz do site) com
 * `?mp=…` ou `?frete=…`. Aqui o navegador segue para a tela certa do painel, levando só esses parâmetros.
 */
export function RetornoConexao() {
  useEffect(() => {
    const p = new URLSearchParams(window.location.search);
    const destino = p.has("mp") ? "/app/configuracoes/pagamentos" : p.has("frete") ? "/app/configuracoes/frete" : null;
    if (!destino) return;
    const q = new URLSearchParams();
    for (const k of ["mp", "frete", "motivo"]) {
      const v = p.get(k);
      if (v && /^[a-z_]{1,40}$/.test(v)) q.set(k, v);
    }
    window.location.replace(`${destino}?${q}`);
  }, []);
  return null;
}
