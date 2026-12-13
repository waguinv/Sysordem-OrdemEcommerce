# ADR-0025 — Marca por empresa: rascunho, versões publicadas, tokens e imagens em S3

- **Status:** proposto (BRD-001)
- **Data:** 12/12/2026
- **Relacionados:** ADR-0014 (marca por empresa via tokens), spec `20_IDENTIDADE_VISUAL_SPEC.md`, `11_SECURITY_LGPD.md` (upload seguro), ADR-0016 (RLS), ADR-0017 (permissões)

## Contexto

A spec 20 define a marca da empresa (logo, cores, ícone, fonte, cantos) como **tokens** consumidos por loja, app instalado, recibo, etiqueta e mensagens. A faixa B precisa da API para o painel de marca. Faltava decidir onde guardar as imagens, o que aceitar no upload e como versionar.

Decisões do responsável (12/12/2026): **armazenamento S3** e **só PNG, JPG e WebP agora** (SVG fica para depois, com limpeza própria).

## Decisões

1. **Rascunho único + versões imutáveis.**
   - `brand_drafts`: um por empresa. Salvar o rascunho não muda nada no ar.
   - `brand_versions`: cada publicação é uma linha nova (versão 1, 2, 3…), com as escolhas e os tokens calculados. Nunca é alterada.
   - Restaurar uma versão antiga **publica uma versão nova** com o mesmo conteúdo (`restored_from`) e troca o rascunho por ele.
   - Publicar algo igual ao que está no ar responde 409 `sem_mudancas`.
2. **Tokens calculados no backend** (`GET /brand/tokens` para o painel; prévia do rascunho em `GET /brand`):
   - Texto sobre a cor da marca: branco ou preto, o que tiver mais contraste.
   - **Contraste automático (WCAG 2.2 AA):** se a cor da marca não tiver contraste ≥ 4,5 contra o fundo para links e texto, ou ≥ 3 para o anel de foco, o sistema escurece ou clareia o tom até atingir o mínimo. A troca aparece em `adjustments`, para a tela avisar o lojista. Não existe marca publicada ilegível.
   - **Cores de status fixas** (`success`, `warning`, `error`, `sold_out`): nunca mudam com a marca.
   - Fonte de lista fechada (inter, roboto, nunito, montserrat, lora) e cantos reto, suave ou arredondado (0, 8 ou 16 px).
   - Sem CSS livre.
3. **Upload seguro.**
   - O corpo da requisição é a própria imagem, sem formulário multipart. Aceita PNG, JPEG ou WebP, até 2 MB.
   - O tipo vale pelo **conteúdo** (a imagem é aberta pelo Pillow), não pelo cabeçalho.
   - Há limite de pixels contra "bomba de descompressão".
   - A imagem é **gravada de novo** no servidor, o que remove metadados como a localização da foto.
   - Medidas: logos de 64 a 4096 px; ícone quadrado de 512 a 4096 px.
   - SVG é recusado (415) até existir uma limpeza própria e testada.
4. **Imagens em armazenamento S3**, atrás de um adaptador (`FileStorage`).
   - Chave com o prefixo da empresa: `tenants/{tenant_id}/brand/{asset_id}.{ext}`.
   - No começo, um SeaweedFS no próprio servidor (o MinIO estava previsto, mas em 13/12/2026 já não publicava imagem Docker, só código-fonte; o responsável escolheu o SeaweedFS). Depois dá para trocar por Cloudflare R2, Backblaze ou AWS só pela configuração (`API_STORAGE_*`).
   - O bucket é privado. As imagens passam pela API (`GET /brand/assets/{id}`), que confere a empresa pelo RLS.
   - Sem armazenamento configurado, o envio responde 503 `armazenamento_indisponivel` e o resto da marca funciona.
   - O registro da imagem (`brand_assets`) guarda tamanho, medidas e hash. Imagens não são apagadas nesta etapa, porque uma versão antiga pode usá-las.
5. **"Pegar cores do meu logo".** Ao enviar um logo colorido, o backend extrai as cores dominantes (redução de cores do Pillow, sem IA) e sugere até 3 combinações.
6. **Permissões.**
   - `marca.editar` (nova, para dono e administrador): rascunho, envio, publicar, restaurar e lista de versões.
   - `empresa.ver` (todos os papéis): tokens publicados e as imagens.
7. **Auditoria:** publicar e restaurar entram na trilha (`marca.publicada`) com a versão.

## Tema padrão e cores de status

Vêm dos tokens do protótipo da loja (`prototipo/loja.html`):
- principal `#7c5cff`, apoio `#6a4ce2`, texto `#17151f`;
- sucesso `#0a7d1c`, aviso `#fbb315`, erro `#c0292a`;
- esgotado `#6f6c76`, um cinza derivado do texto, porque o protótipo não tem essa cor.

**A conferir** com os tokens oficiais do `sysordem-dashbord` antes da primeira loja real.

## Fora desta etapa

- **Loja pública:** tokens e imagens por endereço da loja, cache por empresa e versão, manifest do PWA e favicons. Isso entra com a API pública da loja (semana 3), lendo as mesmas versões.
- **Planos:** fonte e banners múltiplos ficam restritos a planos superiores; o controle entra com o SUB-001. Até lá, todas as fontes da lista estão liberadas.
- **SVG** sanitizado, banners e paletas prontas por segmento.
- **Armazenamento no Docker Compose:** feito em PR dedicado (serviços `storage` e `storage-init`, que cria o bucket).

## Consequências

- Nova dependência de execução: Pillow (imagens) e um cliente S3.
- Mais um serviço (SeaweedFS) no ambiente e, mais tarde, no servidor. O backup precisa incluir o bucket.
- Fotos de produto vão usar o mesmo adaptador.
