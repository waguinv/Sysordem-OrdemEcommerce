"use client";

import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";

import { codigoCompleto, informacoesSuporte, telaDoEndereco } from "@/lib/telas";
import { versaoCarregada } from "@/lib/versao";

/**
 * Selo do rodapé: código da tela e versão. O clique copia só identificadores técnicos para o
 * suporte (rota modelo, nunca o id do registro, senha, token ou dado pessoal).
 */
export function Selo({ empresa = null }: { empresa?: string | null }) {
  const tela = telaDoEndereco(usePathname());
  const [versao, setVersao] = useState<string | null>(null);
  const [copiado, setCopiado] = useState(false);

  useEffect(() => {
    void versaoCarregada().then((v) => setVersao(v?.versao ?? null));
  }, []);

  async function copiar() {
    const texto = informacoesSuporte({ tela, versao, empresa, quando: new Date() });
    try {
      await navigator.clipboard.writeText(texto);
      setCopiado(true);
      window.setTimeout(() => setCopiado(false), 2500);
    } catch {
      window.prompt("Copie o texto abaixo e envie ao suporte:", texto);
    }
  }

  return (
    <button type="button" className="selo" onClick={() => void copiar()} title="Copiar informações para o suporte">
      {copiado ? "Copiado para o suporte" : `${tela ? codigoCompleto(tela) : "ECO"} · versão ${versao ?? "local"}`}
    </button>
  );
}
