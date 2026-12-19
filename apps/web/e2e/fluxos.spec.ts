import { expect, test } from "@playwright/test";

import { api, chave, problemasDeAcessibilidade, rodada, semProblemasDeAcessibilidade } from "./apoio";

/**
 * Fluxos principais de ponta a ponta (A11Y-001), em ordem, numa conta e numa loja novas:
 * 1. criar conta e empresa; 2. comprar na loja (visitante); 3. confirmar o pagamento, separar, conferir, embalar e
 * entregar pelo código de retirada; 4. vender no caixa e fechar o caixa. Cada tela visitada passa pela verificação
 * automática de acessibilidade.
 */
test.describe.configure({ mode: "serial" });

const dados = rodada();
const PRODUTO = "Camiseta de Teste";
let codigoDaPeca = "";
let pedidoId = "";
/** Login do dono guardado no passo 1, um por rodada (tema claro e escuro). */
const sessaoDoDono = (projeto: string) => `test-results/dono-${projeto}.json`;

test("1. cria a conta e a empresa", async ({ page }) => {
  await page.goto("/");
  await semProblemasDeAcessibilidade(page, "página inicial");

  await page.goto("/cadastro");
  await semProblemasDeAcessibilidade(page, "cadastro");
  await page.getByLabel("Seu nome").fill("Pessoa de Teste");
  await page.getByLabel("E-mail").fill(dados.email);
  await page.getByLabel("Senha", { exact: true }).fill(dados.senha);
  await page.getByLabel("Repita a senha").fill(dados.senha);
  await page.getByRole("button", { name: "Criar conta" }).click();

  await expect(page).toHaveURL(/\/app\/empresas/);
  await semProblemasDeAcessibilidade(page, "minhas empresas");
  await page.getByLabel("Nome da empresa").fill(dados.empresa);
  await page.getByLabel("Endereço da loja").fill(dados.slug);
  await page.getByRole("button", { name: "Criar empresa" }).click();
  await expect(page).toHaveURL(/\/app$/);
  await semProblemasDeAcessibilidade(page, "início do painel");

  // Produto, estoque e retirada na loja pela API (o cadastro pelas telas já tem testes próprios).
  const produto = await api<{ variants: { id: string; sku: string | null; internal_code: string | null; barcode: string | null }[] }>(
    page.request,
    "POST",
    "/products",
    { name: PRODUTO, price: "49.90", grade: [] },
  );
  const variante = produto.variants[0]!;
  codigoDaPeca = variante.internal_code ?? variante.sku ?? variante.barcode ?? "";
  expect(codigoDaPeca, "a peça precisa de um código para a leitura").not.toBe("");
  await api(page.request, "POST", "/stock/movements", { type: "entrada", items: [{ variant_id: variante.id, quantity: "5" }] }, chave());
  await api(page.request, "PUT", "/delivery-settings", {
    pickup: { enabled: true, instructions: "Rua das Flores, 10 (endereço fictício)", ready_in_days: 1 },
  });

  await page.context().storageState({ path: sessaoDoDono(test.info().project.name) });
});

test("2. visitante compra na loja com retirada e pagamento combinado", async ({ browser }) => {
  const visitante = await browser.newContext({ ...test.info().project.use });
  const page = await visitante.newPage();

  await page.goto(`/${dados.slug}`);
  await semProblemasDeAcessibilidade(page, "vitrine da loja");
  await page.getByRole("link", { name: new RegExp(PRODUTO) }).first().click();

  await expect(page.getByRole("heading", { name: PRODUTO })).toBeVisible();
  await semProblemasDeAcessibilidade(page, "página do produto");
  await page.getByRole("button", { name: "Adicionar à sacola" }).click();
  await page.getByRole("link", { name: "Ver sacola" }).click();

  await expect(page).toHaveURL(new RegExp(`/${dados.slug}/sacola`));
  await expect(page.getByRole("link", { name: PRODUTO }).first()).toBeVisible();
  await semProblemasDeAcessibilidade(page, "sacola");
  await page.getByRole("link", { name: "Finalizar pedido" }).click();

  await expect(page.getByRole("radio", { name: /Retirar na loja/ })).toBeChecked();
  await page.getByLabel("Nome completo").fill("Maria de Teste");
  await page.getByLabel("WhatsApp com DDD").fill("(11) 98765-4321");
  await page.getByRole("radio", { name: /Combinar com a loja/ }).check();
  await semProblemasDeAcessibilidade(page, "finalizar pedido");
  await page.getByRole("button", { name: /Fazer pedido/ }).click();

  await expect(page.getByRole("heading", { name: /Pedido nº/ })).toBeVisible();
  await semProblemasDeAcessibilidade(page, "página do pedido");
  await visitante.close();
});

test.describe("painel", () => {
  test.use({ storageState: async ({}, use, info) => use(sessaoDoDono(info.project.name)) });

  test("3. confirma o pagamento, separa, confere, embala e entrega na retirada", async ({ page }) => {
    const pedidos = await api<{ items: { id: string; customer_name: string | null }[] }>(page.request, "GET", "/orders");
    pedidoId = pedidos.items.find((p) => p.customer_name === "Maria de Teste")?.id ?? "";
    expect(pedidoId, "o pedido da loja aparece no painel").not.toBe("");

    await page.goto("/app/pedidos");
    await expect(page.getByText("Maria de Teste").first()).toBeVisible();
    await semProblemasDeAcessibilidade(page, "pedidos");

    await page.goto(`/app/pedidos/${pedidoId}`);
    await semProblemasDeAcessibilidade(page, "detalhe do pedido");
    await page.getByRole("button", { name: "Confirmar pagamento recebido" }).click();
    await page.getByRole("link", { name: "Abrir na expedição" }).click();

    await expect(page).toHaveURL(/\/app\/expedicao\//);
    await semProblemasDeAcessibilidade(page, "tarefa da expedição");
    await page.getByRole("button", { name: "Começar a separar" }).click();
    await page.getByLabel("Código da peça separada").fill(codigoDaPeca);
    await page.getByRole("button", { name: "OK", exact: true }).click();
    await expect(page.locator('p[aria-live="polite"]').filter({ hasText: /1 de 1/ })).toBeVisible();
    await page.getByRole("button", { name: "Terminar a separação" }).click();

    await page.getByRole("button", { name: "Começar a conferir" }).click();
    await page.getByLabel("Código da peça conferida").fill(codigoDaPeca);
    await page.getByRole("button", { name: "OK", exact: true }).click();
    await expect(page.locator('p[aria-live="polite"]').filter({ hasText: /1 de 1/ })).toBeVisible();
    await semProblemasDeAcessibilidade(page, "conferência");
    await page.getByRole("button", { name: "Fechar 1 volume" }).click();
    await expect(page.getByText("Pedido embalado.")).toBeVisible();

    const tarefa = await api<{ pickup_code: string | null }>(page.request, "GET", `/orders/${pedidoId}/fulfillment`);
    expect(tarefa.pickup_code, "pedido de retirada embalado tem código de retirada").toBeTruthy();

    await page.goto("/app/expedicao/retirada");
    await semProblemasDeAcessibilidade(page, "retirada no balcão");
    await page.getByLabel("Código de retirada").fill(tarefa.pickup_code!);
    await page.getByRole("button", { name: "OK", exact: true }).click();
    await expect(page.getByText(/Pedido nº \d+ entregue/)).toBeVisible();

    await page.goto("/app/expedicao");
    await semProblemasDeAcessibilidade(page, "fila da expedição");
  });

  test("4. abre o caixa, vende pelo código da peça e fecha o caixa", async ({ page }) => {
    page.on("dialog", (d) => void d.accept());
    await page.goto("/app/caixa");
    await semProblemasDeAcessibilidade(page, "abrir o caixa");
    await page.getByLabel("Troco inicial (R$)").fill("50,00");
    await page.getByRole("button", { name: "Abrir o caixa" }).click();

    await expect(page.getByRole("heading", { name: /Caixa nº/ })).toBeVisible();
    await page.getByLabel("Código da peça").fill(codigoDaPeca);
    await page.getByRole("button", { name: "OK", exact: true }).click();
    await expect(page.getByText(PRODUTO).first()).toBeVisible();
    await expect(page.getByRole("button", { name: /Concluir a venda · R\$/ })).toBeVisible(); // total calculado
    await page.getByRole("button", { name: "Valor que falta" }).click();
    await expect(page.getByText("Pagamento completo.")).toBeVisible();
    await semProblemasDeAcessibilidade(page, "venda no caixa");
    await page.getByRole("button", { name: /Concluir a venda/ }).click();

    await expect(page).toHaveURL(/\/app\/caixa\/venda\//);
    await expect(page.getByRole("button", { name: "Imprimir recibo" })).toBeVisible();
    await semProblemasDeAcessibilidade(page, "recibo");

    await page.goto("/app/caixa/fechar");
    await semProblemasDeAcessibilidade(page, "fechar o caixa");
    await page.getByLabel("Dinheiro contado na gaveta (R$)").fill("50,00");
    await page.getByRole("button", { name: "Fechar o caixa" }).click();
    await expect(page.getByRole("heading", { name: /fechado/ })).toBeVisible();
  });

  test("5. demais telas do painel passam na verificação de acessibilidade", async ({ page }) => {
    for (const [rota, nome] of [
      ["/app/produtos", "produtos"],
      ["/app/estoque", "estoque"],
      ["/app/precos", "preços"],
      ["/app/clientes", "clientes"],
      ["/app/fornecedores", "fornecedores"],
      ["/app/financeiro", "financeiro"],
      ["/app/financeiro/nova", "nova conta"],
      ["/app/configuracoes", "configurações"],
      ["/app/marca", "marca"],
      ["/app/equipe", "equipe"],
      ["/app/plano", "plano"],
      ["/app/conta", "minha conta"],
      ["/app/ajuda", "preciso de ajuda"],
    ] as const) {
      await page.goto(rota);
      await expect(page.locator("h1").first()).toBeVisible();
      await semProblemasDeAcessibilidade(page, nome);
    }
  });
});

test("6. telas de acesso passam na verificação de acessibilidade", async ({ page }) => {
  for (const [rota, nome] of [
    ["/entrar", "entrar"],
    ["/entrar/senha", "esqueci a senha"],
    ["/termos", "termos"],
    ["/privacidade", "privacidade"],
  ] as const) {
    await page.goto(rota);
    await semProblemasDeAcessibilidade(page, nome);
  }
});

test("7. nenhuma tela visitada teve problema de acessibilidade", () => {
  expect(problemasDeAcessibilidade).toEqual([]);
});
