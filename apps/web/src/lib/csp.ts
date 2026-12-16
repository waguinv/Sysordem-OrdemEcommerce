/**
 * Política de segurança das páginas (CSP). Scripts: só os marcados com o código da página ("nonce").
 * Estilos: arquivos do próprio site e o atributo style (larguras de barras e cores dos gráficos);
 * com nonce no style-src o navegador ignoraria 'unsafe-inline', por isso ele não entra lá.
 */
export function politicaSeguranca(nonce: string, desenvolvimento = false): string {
  return [
    "default-src 'self'",
    `script-src 'self' 'nonce-${nonce}' 'strict-dynamic'${desenvolvimento ? " 'unsafe-eval'" : ""}`,
    "style-src 'self' 'unsafe-inline'",
    "img-src 'self' data: blob:",
    "font-src 'self'",
    "connect-src 'self'",
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "frame-ancestors 'none'",
  ].join("; ");
}
