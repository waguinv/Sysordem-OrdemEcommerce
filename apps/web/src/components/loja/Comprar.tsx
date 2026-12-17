"use client";

import Link from "next/link";
import { useState } from "react";

import { gravarSacola, lerSacolaGuardada } from "@/components/loja/ContadorSacola";
import {
  adicionar,
  type Escolha,
  escolhaInicial,
  faixaDePreco,
  MAX_QUANTIDADE,
  type ProdutoLoja,
  reais,
  situacaoDoValor,
  varianteDa,
} from "@/lib/loja";

/** Escolha da variante (cor, tamanho…), quantidade e "Adicionar à sacola". */
export function Comprar({ slug, produto }: { slug: string; produto: ProdutoLoja }) {
  const [escolha, setEscolha] = useState<Escolha>(() => escolhaInicial(produto));
  const [quantidade, setQuantidade] = useState(1);
  const [aviso, setAviso] = useState<{ tipo: "ok" | "erro"; texto: string } | null>(null);

  const variante = varianteDa(produto, escolha);
  const faltando = produto.options.filter((g) => !escolha[g.attribute_id]).map((g) => g.attribute.toLocaleLowerCase("pt-BR"));
  const podeComprar = variante !== null && variante.available;

  function escolher(atributo: string, valor: string) {
    setEscolha((e) => ({ ...e, [atributo]: valor }));
    setAviso(null);
  }

  function colocarNaSacola() {
    if (!variante || !variante.available) return;
    const nova = adicionar(lerSacolaGuardada(slug), variante.id, quantidade);
    if (!nova) {
      setAviso({ tipo: "erro", texto: "Sua sacola já tem 50 produtos diferentes. Finalize ou retire algum para continuar." });
      return;
    }
    gravarSacola(slug, nova);
    setAviso({ tipo: "ok", texto: quantidade > 1 ? `${quantidade} peças na sacola.` : "Produto na sacola." });
  }

  return (
    <div className="comprar">
      <p className="comprar__preco">{variante ? reais(variante.price) : faixaDePreco(produto.price_from, produto.price_to)}</p>
      {!produto.available ? <p className="loja__selo loja__selo--esgotado">Esgotado no momento</p> : null}

      {produto.options.map((grupo) => (
        <fieldset key={grupo.attribute_id} className="comprar__grupo">
          <legend>
            {grupo.attribute}
            {escolha[grupo.attribute_id] ? `: ${grupo.values.find((v) => v.value_id === escolha[grupo.attribute_id])?.value ?? ""}` : ""}
          </legend>
          <div className="comprar__opcoes">
            {grupo.values.map((v) => {
              const situacao = situacaoDoValor(produto, escolha, grupo.attribute_id, v.value_id);
              const marcado = escolha[grupo.attribute_id] === v.value_id;
              return (
                <label key={v.value_id} className={`comprar__opcao${situacao !== "disponivel" ? " comprar__opcao--fora" : ""}`}>
                  <input
                    type="radio"
                    name={grupo.attribute_id}
                    value={v.value_id}
                    checked={marcado}
                    disabled={situacao === "inexistente"}
                    onChange={() => escolher(grupo.attribute_id, v.value_id)}
                  />
                  {v.swatch ? <span className="comprar__amostra" style={{ background: v.swatch }} aria-hidden="true" /> : null}
                  <span>{v.value}</span>
                  {situacao === "esgotado" ? <span className="loja__escondido"> (esgotado)</span> : null}
                </label>
              );
            })}
          </div>
        </fieldset>
      ))}

      <div className="comprar__linha">
        <label className="comprar__quantidade">
          <span>Quantidade</span>
          <select value={quantidade} onChange={(e) => setQuantidade(Number(e.target.value))}>
            {Array.from({ length: Math.min(10, MAX_QUANTIDADE) }, (_, i) => i + 1).map((n) => (
              <option key={n} value={n}>
                {n}
              </option>
            ))}
          </select>
        </label>
        <button type="button" className="loja__botao comprar__botao" onClick={colocarNaSacola} disabled={!podeComprar}>
          Adicionar à sacola
        </button>
      </div>
      <p className="comprar__dica" aria-live="polite">
        {faltando.length > 0
          ? `Escolha ${faltando.join(" e ")}.`
          : variante && !variante.available
            ? "Esta opção está esgotada. Escolha outra."
            : ""}
      </p>
      {aviso ? (
        <div className={`comprar__aviso comprar__aviso--${aviso.tipo}`} role="status">
          <span>{aviso.texto}</span>
          {aviso.tipo === "ok" ? (
            <Link href={`/${slug}/sacola`} className="loja__link">
              Ver sacola
            </Link>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}
