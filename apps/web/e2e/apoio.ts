import AxeBuilder from "@axe-core/playwright";
import { type APIRequestContext, expect, type Page } from "@playwright/test";

/** Cabeçalho que a API exige em toda escrita (proteção contra CSRF). */
const CSRF = { "X-Requested-With": "sysordem" };

/** Chamada à API com a sessão da página (os cookies do login vão junto). Falha o teste se não der certo. */
export async function api<T>(
  req: APIRequestContext,
  metodo: "GET" | "POST" | "PUT" | "PATCH",
  caminho: string,
  corpo?: unknown,
  extras: Record<string, string> = {},
): Promise<T> {
  const r = await req.fetch(`/api/v1${caminho}`, {
    method: metodo,
    headers: { ...CSRF, ...extras },
    data: corpo,
  });
  expect(r.ok(), `${metodo} ${caminho}: ${r.status()} ${await r.text()}`).toBeTruthy();
  return (await r.json()) as T;
}

export const chave = () => ({ "Idempotency-Key": crypto.randomUUID() });

/**
 * Verificação automática de acessibilidade (WCAG 2.1 A e AA) da tela aberta. A ferramenta não encontra todos os
 * problemas: o resto fica para a revisão manual (docs/ACESSIBILIDADE.md).
 */
export async function semProblemasDeAcessibilidade(page: Page, tela: string) {
  // O app consulta a versão de tempos em tempos: a rede nunca fica parada. Espera a tela montar.
  await page.waitForLoadState("load");
  await page.locator("h1").first().waitFor();
  await page.waitForTimeout(300);
  const r = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
  const problemas = r.violations.map(
    (v) => `${v.id} (${v.impact}): ${v.help} → ${v.nodes.map((n) => n.target.join(" ")).slice(0, 5).join(" | ")}`,
  );
  for (const p of problemas) problemasDeAcessibilidade.push(`${tela}: ${p}`);
}

/**
 * Problemas encontrados ao longo da rodada. Anotados em vez de parar o teste: um problema de contraste não pode
 * impedir de conferir o resto do fluxo. O último teste cobra a lista vazia.
 */
export const problemasDeAcessibilidade: string[] = [];

/** Dados fictícios de cada rodada: e-mail e endereço da loja únicos. */
export function rodada() {
  const id = `${Date.now().toString(36)}${Math.floor(Math.random() * 1e4).toString(36)}`;
  return {
    email: `teste-${id}@exemplo.com.br`,
    senha: `senha-de-teste-${id}`,
    empresa: `Loja Teste ${id}`,
    slug: `loja-teste-${id}`,
  };
}
