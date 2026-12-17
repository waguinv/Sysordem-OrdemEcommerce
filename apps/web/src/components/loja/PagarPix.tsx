"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { api, mensagemDe } from "@/lib/api";
import { type PedidoLoja, type PixLoja, reais } from "@/lib/loja";

const CONFERIR_A_CADA_MS = 5000;

/** Pix do pedido: gera (ou mostra o pendente), copia o código e acompanha a confirmação. */
export function PagarPix({ slug, token }: { slug: string; token: string }) {
  const router = useRouter();
  const caminho = `/storefront/${encodeURIComponent(slug)}/orders/${token}`;
  const [pix, setPix] = useState<PixLoja | null>(null);
  const [gerando, setGerando] = useState(false);
  const [erro, setErro] = useState<string | null>(null);
  const [copiado, setCopiado] = useState(false);

  async function gerar() {
    setGerando(true);
    setErro(null);
    try {
      setPix(await api<PixLoja>("POST", `${caminho}/pix`));
    } catch (e) {
      setErro(mensagemDe(e));
    } finally {
      setGerando(false);
    }
  }

  // Com o Pix na tela, confere o pedido até o provedor avisar o pagamento.
  useEffect(() => {
    if (!pix) return;
    const id = window.setInterval(() => {
      if (document.hidden) return;
      api<PedidoLoja>("GET", caminho)
        .then((p) => {
          if (p.status !== "aguardando_pagamento") router.refresh();
        })
        .catch(() => undefined); // tenta de novo no próximo ciclo
    }, CONFERIR_A_CADA_MS);
    return () => window.clearInterval(id);
  }, [pix, caminho, router]);

  async function copiar() {
    if (!pix) return;
    try {
      await navigator.clipboard.writeText(pix.qr_code);
      setCopiado(true);
      window.setTimeout(() => setCopiado(false), 3000);
    } catch {
      setErro("Não foi possível copiar. Selecione o código e copie à mão.");
    }
  }

  if (!pix) {
    return (
      <div className="pix">
        <button type="button" className="loja__botao" onClick={() => void gerar()} disabled={gerando}>
          {gerando ? "Gerando o Pix…" : "Pagar com Pix"}
        </button>
        {erro ? (
          <p className="finalizar__erro" role="alert">
            {erro}
          </p>
        ) : null}
      </div>
    );
  }
  return (
    <div className="pix">
      {pix.sandbox ? <p className="finalizar__teste">Pix de teste: não cobra de verdade.</p> : null}
      <p className="pix__valor">
        Valor: <strong>{reais(pix.amount)}</strong>
      </p>
      {pix.qr_code_base64 ? <img className="pix__qr" src={`data:image/png;base64,${pix.qr_code_base64}`} alt="QR Code do Pix" width={220} height={220} /> : null}
      <label className="campo">
        <span>Pix copia e cola</span>
        <textarea className="pix__codigo" readOnly value={pix.qr_code} rows={3} onFocus={(e) => e.currentTarget.select()} />
      </label>
      <button type="button" className="loja__botao" onClick={() => void copiar()}>
        {copiado ? "Código copiado" : "Copiar código Pix"}
      </button>
      <p className="pix__espera" role="status">
        Assim que o banco confirmar, esta página mostra o pagamento. Pode deixá-la aberta.
      </p>
      {erro ? (
        <p className="finalizar__erro" role="alert">
          {erro}
        </p>
      ) : null}
    </div>
  );
}
