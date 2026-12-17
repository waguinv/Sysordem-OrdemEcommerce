import { describe, expect, it } from "vitest";

import {
  adicionar,
  alterarQuantidade,
  aplicarConferencia,
  type Conferencia,
  enderecoValido,
  escolhaInicial,
  faixaDePreco,
  inicial,
  lerSacola,
  MAX_ITENS,
  pecas,
  type ProdutoLoja,
  situacaoDoValor,
  varianteDa,
  codigoValido,
  formatarCep,
  formatarFone,
  lembrarPedido,
  lerPedidos,
  linkWhatsApp,
  prazoDaOpcao,
  situacaoDoPedido,
} from "./loja";

const id = (n: number) => `00000000-0000-4000-8000-${String(n).padStart(12, "0")}`;

// Camiseta: Tamanho (P, M) x Cor (Azul, Preto); P-Azul e M-Preto com estoque; M-Azul não existe.
const TAM = id(900);
const COR = id(901);
const [P, M, AZUL, PRETO] = [id(1), id(2), id(3), id(4)];
const v = (n: number, tam: string, cor: string, available: boolean, price = "59.90") => ({
  id: id(100 + n),
  price,
  available,
  options: [
    { attribute_id: TAM, value_id: tam },
    { attribute_id: COR, value_id: cor },
  ],
});
const CAMISETA: ProdutoLoja = {
  code: 1,
  name: "Camiseta",
  description: null,
  category_id: null,
  category_name: null,
  unit: "un",
  price_from: "59.90",
  price_to: "69.90",
  available: true,
  options: [
    { attribute_id: TAM, attribute: "Tamanho", values: [{ value_id: P, value: "P", swatch: null }, { value_id: M, value: "M", swatch: null }] },
    { attribute_id: COR, attribute: "Cor", values: [{ value_id: AZUL, value: "Azul", swatch: "#1565c0" }, { value_id: PRETO, value: "Preto", swatch: null }] },
  ],
  variants: [v(1, P, AZUL, true), v(2, P, PRETO, false), v(3, M, PRETO, true, "69.90")],
};

describe("vitrine", () => {
  it("endereço da loja no formato do cadastro", () => {
    expect(enderecoValido("atelie-da-ana")).toBe(true);
    expect(enderecoValido("ab")).toBe(false);
    expect(enderecoValido("Atelie")).toBe(false);
    expect(enderecoValido("a--b")).toBe(false);
    expect(enderecoValido("robots.txt")).toBe(false);
    expect(enderecoValido("-ana")).toBe(false);
  });
  it("preço único ou faixa, em reais", () => {
    const texto = (s: string) => s.replace(/\s/g, " ");
    expect(texto(faixaDePreco("59.90", "59.90"))).toBe("R$ 59,90");
    expect(texto(faixaDePreco("39.90", "59.90"))).toBe("R$ 39,90 a R$ 59,90");
  });
  it("inicial para o espaço da foto", () => {
    expect(inicial("  écharpe")).toBe("É");
    expect(inicial("")).toBe("?");
  });
});

describe("escolha da variante", () => {
  it("só acha a variante com todos os atributos escolhidos", () => {
    expect(varianteDa(CAMISETA, { [TAM]: P })).toBeNull();
    expect(varianteDa(CAMISETA, { [TAM]: M, [COR]: PRETO })?.price).toBe("69.90");
    expect(varianteDa(CAMISETA, { [TAM]: M, [COR]: AZUL })).toBeNull(); // não existe
  });
  it("produto sem grade usa a única variante", () => {
    const bone = { ...CAMISETA, options: [], variants: [{ id: id(7), price: "20.00", available: true, options: [] }] };
    expect(varianteDa(bone, {})?.id).toBe(id(7));
    expect(escolhaInicial(bone)).toEqual({});
  });
  it("marca cada valor como disponível, esgotado ou inexistente conforme a outra escolha", () => {
    expect(situacaoDoValor(CAMISETA, {}, COR, PRETO)).toBe("disponivel"); // M-Preto
    expect(situacaoDoValor(CAMISETA, { [TAM]: P }, COR, PRETO)).toBe("esgotado");
    expect(situacaoDoValor(CAMISETA, { [TAM]: M }, COR, AZUL)).toBe("inexistente");
    // Trocar o próprio atributo ignora o valor já escolhido nele.
    expect(situacaoDoValor(CAMISETA, { [TAM]: P, [COR]: AZUL }, TAM, M)).toBe("inexistente");
  });
  it("valor único já vem escolhido", () => {
    const so = { ...CAMISETA, options: [CAMISETA.options[0]!, { ...CAMISETA.options[1]!, values: [CAMISETA.options[1]!.values[0]!] }] };
    expect(escolhaInicial(so)).toEqual({ [COR]: AZUL });
  });
});

describe("sacola no aparelho", () => {
  it("descarta o que foi adulterado ou não tem o formato", () => {
    expect(lerSacola(null)).toEqual([]);
    expect(lerSacola("{nao é json")).toEqual([]);
    expect(lerSacola('{"a":1}')).toEqual([]);
    const bruto = JSON.stringify([
      { variant_id: id(1), quantity: 2 },
      { variant_id: id(1), quantity: 5 }, // repetida
      { variant_id: "x", quantity: 1 },
      { variant_id: id(2), quantity: 0 },
      { variant_id: id(3), quantity: 1.5 },
      { variant_id: id(4), quantity: 500 },
      { variant_id: id(5), quantity: 1, price: "0.01" },
    ]);
    expect(lerSacola(bruto)).toEqual([
      { variant_id: id(1), quantity: 2 },
      { variant_id: id(4), quantity: 99 },
      { variant_id: id(5), quantity: 1 },
    ]);
  });
  it("soma na mesma variante, limita a 99 e a 50 produtos", () => {
    let s = adicionar([], id(1), 2)!;
    s = adicionar(s, id(1), 98)!;
    expect(s).toEqual([{ variant_id: id(1), quantity: 99 }]);
    const cheia = Array.from({ length: MAX_ITENS }, (_, i) => ({ variant_id: id(i + 10), quantity: 1 }));
    expect(adicionar(cheia, id(1), 1)).toBeNull();
    expect(adicionar(cheia, id(10), 1)![0]!.quantity).toBe(2);
    expect(pecas(s)).toBe(99);
  });
  it("muda a quantidade e remove com zero", () => {
    const s = [
      { variant_id: id(1), quantity: 2 },
      { variant_id: id(2), quantity: 1 },
    ];
    expect(alterarQuantidade(s, id(1), 5)[0]!.quantity).toBe(5);
    expect(alterarQuantidade(s, id(1), 0)).toEqual([{ variant_id: id(2), quantity: 1 }]);
  });
  it("aplica a conferência do servidor: tira indisponível e corrige o ajustado", () => {
    const s = [
      { variant_id: id(1), quantity: 2 },
      { variant_id: id(2), quantity: 5 },
      { variant_id: id(3), quantity: 1 },
    ];
    const linha = (n: number, status: "ok" | "ajustado" | "indisponivel", quantity: number) => ({
      variant_id: id(n),
      status,
      quantity,
      product_code: 1,
      product_name: "X",
      options: [],
      max_quantity: status === "ajustado" ? quantity : null,
      unit_price: "10.00",
      line_total: "0.00",
      wholesale: false,
    });
    const c: Conferencia = { items: [linha(1, "ok", 2), linha(2, "ajustado", 1), linha(3, "indisponivel", 0)], subtotal: "30.00", item_count: 3, changed: true };
    expect(aplicarConferencia(s, c)).toEqual([
      { variant_id: id(1), quantity: 2 },
      { variant_id: id(2), quantity: 1 },
    ]);
  });
});

describe("finalização e pedido", () => {
  it("descreve o prazo de cada opção de entrega", () => {
    expect(prazoDaOpcao({ kind: "retirada", days_min: 0, days_max: 0 })).toBe("Pronto hoje");
    expect(prazoDaOpcao({ kind: "retirada", days_min: 1, days_max: 1 })).toBe("Pronto em 1 dia útil");
    expect(prazoDaOpcao({ kind: "transportadora", days_min: 2, days_max: 5 })).toBe("Chega em 2 a 5 dias úteis");
    expect(prazoDaOpcao({ kind: "entrega_propria", days_min: null, days_max: null })).toBeNull();
  });

  it("formata CEP e telefone", () => {
    expect(formatarCep("01310100")).toBe("01310-100");
    expect(formatarFone("11987654321")).toBe("(11) 98765-4321");
    expect(formatarFone("1133334444")).toBe("(11) 3333-4444");
  });

  it("monta o link do WhatsApp com DDI e a mensagem codificada", () => {
    expect(linkWhatsApp("11999990000", "Pedido nº 7")).toBe("https://wa.me/5511999990000?text=Pedido%20n%C2%BA%207");
  });

  it("traduz a situação do pedido", () => {
    expect(situacaoDoPedido("aguardando_pagamento")).toBe("Aguardando pagamento");
    expect(situacaoDoPedido("despachado")).toBe("A caminho");
  });

  it("guarda só pedidos com código válido, sem repetir, no máximo 5", () => {
    const t = (n: number) => String(n).padStart(43, "a");
    expect(codigoValido(t(1))).toBe(true);
    expect(codigoValido("curto")).toBe(false);
    expect(lerPedidos('[{"token":"curto","number":1},{"token":"' + t(2) + '","number":2}]')).toEqual([{ token: t(2), number: 2 }]);
    expect(lerPedidos("lixo")).toEqual([]);
    let lista = lerPedidos(null);
    for (let n = 1; n <= 7; n++) lista = lembrarPedido(lista, { token: t(n), number: n });
    lista = lembrarPedido(lista, { token: t(9), number: 5 });
    expect(lista.map((p) => p.number)).toEqual([5, 7, 6, 4, 3]);
  });
});
