import { defineConfig, devices } from "@playwright/test";

/**
 * Testes de ponta a ponta (A11Y-001): o app web de produção conversa com a API de verdade (Postgres e Redis),
 * do jeito que a pessoa usa, num celular. Cada rodada cria uma conta e uma loja novas, com dados fictícios.
 *
 * No CI, a API sobe pelo Docker Compose (porta 8000) e o app web por aqui, depois do `npm run build`.
 * Para rodar à mão: suba a API na porta 8000, rode `npm run build` e depois `npm run e2e`.
 */
export default defineConfig({
  testDir: "e2e",
  fullyParallel: false,
  workers: 1,
  forbidOnly: !!process.env.CI,
  retries: 0,
  timeout: 90_000,
  expect: { timeout: 15_000 },
  reporter: "list",
  use: {
    baseURL: "http://localhost:3000",
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
    locale: "pt-BR",
    timezoneId: "America/Sao_Paulo",
  },
  // O painel e a loja seguem o tema do aparelho: as duas rodadas conferem o contraste nos dois temas.
  projects: [
    { name: "celular", use: { ...devices["Pixel 7"], colorScheme: "light" } },
    { name: "celular-escuro", use: { ...devices["Pixel 7"], colorScheme: "dark" } },
  ],
  webServer: {
    command: "npm run start",
    url: "http://localhost:3000",
    timeout: 120_000,
    reuseExistingServer: !process.env.CI,
  },
});
