"use client";

import Link from "next/link";
import { type ChangeEvent, useEffect, useRef, useState } from "react";

import { api, enviarArquivo } from "@/lib/api";
import { erroDaFoto, type ErroFoto, fotosAcabaram, medidaReduzida, type Rascunho, textoUsoIa, type UsoIa } from "@/lib/ia";

/** Reduz a foto no próprio celular (menos dados para enviar); se o navegador não conseguir, vai a original. */
async function reduzir(arquivo: File): Promise<Blob> {
  try {
    const bmp = await createImageBitmap(arquivo, { imageOrientation: "from-image" });
    const { largura, altura } = medidaReduzida(bmp.width, bmp.height);
    const canvas = document.createElement("canvas");
    canvas.width = largura;
    canvas.height = altura;
    const ctx = canvas.getContext("2d");
    if (!ctx) return arquivo;
    ctx.fillStyle = "#fff"; // PNG transparente: fundo branco
    ctx.fillRect(0, 0, largura, altura);
    ctx.drawImage(bmp, 0, 0, largura, altura);
    bmp.close();
    const blob = await new Promise<Blob | null>((ok) => canvas.toBlob(ok, "image/jpeg", 0.85));
    return blob ?? arquivo;
  } catch {
    return arquivo;
  }
}

/**
 * Cartão "Cadastrar por foto" da tela de novo produto (ECO-CAT-02). Some quando a IA está
 * indisponível (sem configuração ou teto do mês da plataforma).
 */
export function CadastroPorFoto({ onRascunho }: { onRascunho: (r: Rascunho) => void }) {
  const [uso, setUso] = useState<UsoIa | null>(null);
  const [analisando, setAnalisando] = useState(false);
  const [erro, setErro] = useState<ErroFoto | null>(null);
  const camera = useRef<HTMLInputElement>(null);
  const galeria = useRef<HTMLInputElement>(null);

  useEffect(() => {
    api<UsoIa>("GET", "/ai/usage").then(setUso, () => setUso(null));
  }, []);

  async function escolher(e: ChangeEvent<HTMLInputElement>) {
    const arquivo = e.target.files?.[0];
    e.target.value = ""; // a mesma foto pode ser escolhida de novo
    if (!arquivo) return;
    setErro(null);
    setAnalisando(true);
    try {
      const r = await enviarArquivo<Rascunho>("/ai/product-draft", await reduzir(arquivo));
      setUso(r.usage);
      onRascunho(r);
    } catch (err) {
      setErro(erroDaFoto(err));
      api<UsoIa>("GET", "/ai/usage").then(setUso, () => undefined);
    } finally {
      setAnalisando(false);
    }
  }

  if (!uso?.available) return null;
  const acabou = fotosAcabaram(uso);

  return (
    <div className="cartao foto-ia" aria-busy={analisando}>
      <h2 className="bloco__titulo">Cadastrar por foto</h2>
      <p className="small">Tire uma foto da peça inteira, com boa luz. A IA preenche nome, descrição, categoria e grade; você confere e digita o preço.</p>
      <input ref={camera} type="file" accept="image/jpeg,image/png,image/webp" capture="environment" hidden onChange={(e) => void escolher(e)} />
      <input ref={galeria} type="file" accept="image/jpeg,image/png,image/webp" hidden onChange={(e) => void escolher(e)} />
      {acabou ? (
        <p className="aviso alerta">
          Você já usou as {uso.max} fotos do seu plano neste mês. <Link href="/app/plano">Ver meu plano</Link>
        </p>
      ) : (
        <div className="acoes-linha">
          <button type="button" className="botao primario" disabled={analisando} onClick={() => camera.current?.click()}>
            {analisando ? "Analisando a foto…" : "Tirar foto"}
          </button>
          <button type="button" className="botao" disabled={analisando} onClick={() => galeria.current?.click()}>
            Escolher da galeria
          </button>
        </div>
      )}
      {analisando && <p className="small muted" role="status">Isso leva alguns segundos.</p>}
      {erro && (
        <div className="aviso alerta" role="alert">
          <p>{erro.texto}</p>
          {erro.avisos.length > 0 && (
            <ul>{erro.avisos.map((a) => <li key={a}>{a}</li>)}</ul>
          )}
          {erro.plano && <Link href="/app/plano">Ver meu plano</Link>}
        </div>
      )}
      <p className="small muted">{textoUsoIa(uso)}. A foto não fica guardada.</p>
    </div>
  );
}
