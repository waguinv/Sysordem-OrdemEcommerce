# 20 — Identidade visual por empresa (marca do cliente) · ADR-0014

> Pedido do responsável em 11/12/2026: "a aplicação tem que configurar seu visual de acordo com a marca de cada cliente — logo, cores — configurável para cada empresa".
> Demonstração: botão **🎨 Marca** em [`prototipo/loja.html`](../../prototipo/loja.html).

## 1. O que já estava previsto e o que faltava
| Documento original | Previsto |
|---|---|
| `02_PRD` §7 | P0: "identidade visual configurável dentro de opções padronizadas" |
| `08_ECOMMERCE` | "Logotipo, cores, banners dentro do sistema de temas"; plano controla "quantidade de temas e opções avançadas" |
| `04_DOMAIN_MODEL` | Entidade `StorefrontTheme` |

**Lacuna:** só a **loja virtual** era coberta. Não havia marca no painel, PDV, recibos, etiquetas, mensagens de WhatsApp/e-mail, página de acompanhamento do pedido nem no **ícone do app** quando o cliente final instala a loja no celular. Também faltavam regras de contraste/acessibilidade e segurança de upload.

## 2. Decisão
Uma **marca por empresa** (`TenantBrand`) vira **design tokens** que todo o sistema consome. A **estrutura** continua única (ADR-0002); a marca muda **cores, logo, ícones, fonte (lista fechada), cantos e imagens** — nunca o layout, os fluxos ou as cores de status.

### Onde a marca aparece
| Superfície | O que muda |
|---|---|
| Loja virtual | Logo, cores, banner, fonte, cantos, favicon, imagem de compartilhamento (prévia no WhatsApp) |
| **App da loja (PWA)** | Nome, ícone e cor do app instalado no celular do cliente final — *manifest* gerado por loja |
| Página do pedido / rastreio / retirada | Logo e cores |
| Recibo do PDV e comprovantes | Logo (versão preto e branco para impressora térmica), nome, contatos |
| Etiquetas de volume e tags de produto | Logo/nome (preto e branco) |
| Mensagens WhatsApp e e-mails (n8n) | Nome da loja, assinatura, logo no e-mail |
| Painel/PDV do lojista | Logo no topo e cor de destaque (opcional — o lojista pode manter o tema padrão) |

## 3. Modelo de dados
`TenantBrand` (versão publicada) + `TenantBrandDraft` (rascunho em edição), com `tenant_id` e RLS:
- `display_name`, `slogan`
- `logo_light`, `logo_dark`, `logo_mono` (térmica), `icon_square` (mín. 512×512, para app/favicon)
- `color_primary`, `color_secondary`, `color_background` (claro/escuro)
- `font_family` (lista fechada de fontes com licença livre, hospedadas por nós)
- `radius` (`reto` · `suave` · `arredondado`), `banner_images[]`
- `version`, `published_at`, `published_by` (auditoria)

Fluxo: **editar rascunho → pré-visualizar ao vivo → publicar**. Publicar gera uma nova versão; dá para voltar à anterior.

## 4. Como funciona tecnicamente
1. Ao publicar, o backend gera os **tokens** (CSS custom properties) a partir das cores escolhidas: tons claros/escuros, cor de texto sobre a marca, cor de foco e de link.
2. A loja (renderizada no servidor) injeta os tokens no `<head>` da página → **sem "piscar"** de tema padrão antes da marca carregar. Cache por `tenant + versão`.
3. O *manifest* do PWA, favicons e imagem de compartilhamento são gerados por loja a partir do `icon_square` e do logo.
4. Recibo, etiqueta e e-mail usam os mesmos tokens/arquivos.

## 5. Proteções (não negociáveis)
- **Contraste automático (WCAG 2.2 AA, meta do `12_UX_UI`)**: o sistema calcula a cor do texto sobre a cor da marca (branco ou preto) e, se a cor escolhida não tiver contraste suficiente para botões e links, **gera automaticamente um tom ajustado** e avisa o lojista. Ele nunca consegue publicar uma loja ilegível.
- **Cores de status fixas**: erro, aviso, sucesso e "esgotado" não mudam com a marca (usuário não pode confundir "erro" com "cor da loja").
- **Upload seguro**: PNG/JPG/WebP; **SVG só depois de sanitizado** (SVG pode conter script → risco de XSS); limite de tamanho; armazenamento com prefixo por tenant (`11_SECURITY_LGPD`).
- **Sem CSS livre** no MVP: CSS customizado permitiria quebrar layout e acessibilidade e abrir brecha de segurança. Se um dia existir, só em plano superior e sanitizado.

## 6. Ajuda para quem não entende de design
- **"Pegar cores do meu logo"**: ao enviar o logo, o sistema extrai as cores dominantes (cálculo de imagem simples, sem custo de IA) e sugere 3 combinações prontas.
- **Paletas prontas** por segmento (moda, alimentação, beleza…).
- Pré-visualização em celular e computador antes de publicar.

## 7. Planos (entitlements, sem fork)
| Recurso | Todos os planos | Planos superiores |
|---|---|---|
| Logo, ícone, 2 cores, cantos | ✅ | ✅ |
| Paletas prontas e "pegar cores do logo" | ✅ | ✅ |
| Escolha de fonte, banners múltiplos | — | ✅ |
| Domínio próprio | — | ✅ (já previsto no `08_ECOMMERCE`) |
| Remover "Loja criada com [produto]" | — | ✅ |
| Marca no painel/PDV do lojista | ✅ | ✅ |

## 8. Testes
1. Tenant A nunca recebe tokens/logo do tenant B (cache por tenant).
2. Cor com contraste insuficiente é ajustada automaticamente; teste com cores amarelo-claro e cinza-claro.
3. SVG com `<script>` é rejeitado/sanitizado.
4. Voltar para a versão anterior da marca restaura tudo.
5. Manifest do PWA tem nome e ícone da loja certa.
6. Mudar a marca não altera nenhuma cor de status.
