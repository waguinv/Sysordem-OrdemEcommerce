# apps/web: telas do Ordem+ E-commerce (faixa B)

Next.js com renderização no servidor (ADR-0006). O painel fica em `/app` e a loja em `/{loja}`. As chamadas vão para
`/api/*` na mesma origem: o próprio Next repassa para a API em `API_INTERNAL_URL`, que por padrão é `http://localhost:8000`
(ADR-0015).

## Comandos

| O quê | Comando |
|---|---|
| Instalar | `npm ci` |
| Rodar em desenvolvimento | `npm run dev` (porta 3000) |
| Testes | `npm test` |
| Tipos | `npm run typecheck` |
| Compilar | `npm run build` |
| Atualizar os tipos da API | `npm run contrato`, que lê `packages/api-contract/openapi.json` |

## Regras

- **Código de tela:**
  - toda `page.tsx` tem um código em `src/lib/telas.ts` (sigla **ECO**);
  - `telas.test.ts` acusa página sem código e código repetido;
  - os códigos nunca mudam.
- **Selo no rodapé:** copia para o suporte a aplicação, a versão, o código da tela e a rota modelo. Nunca senha, token ou
  dado pessoal.
- **Cores:** só as dos tokens SysOrdem (`src/app/globals.css`). O modo escuro tem cores próprias, escolhidas à parte.
- **Gráficos do painel** (`src/components/painel/`), em SVG sem biblioteca:
  - um eixo só;
  - barras ordenadas no lugar de pizza;
  - mapa de calor de uma cor só;
  - dica ao tocar ou passar o mouse;
  - "Ver em tabela" em cada gráfico.
- **Antes de dizer que uma tela está pronta:** confira no navegador em tamanho de celular.

## Situação

**Verificado em 16/12/2026:**
- testes, tipos e build passam;
- conferido no navegador, em celular (375 px) e em computador, nos modos claro e escuro, com uma API de mentira e dados
  fictícios:
  - painel de gestão;
  - troca de período;
  - dica do gráfico.

- política de segurança (CSP) com código novo a cada página (`src/proxy.ts`): conferida no build de produção, sem
  nenhum bloqueio no navegador.

**Implantação:** imagem `Dockerfile` (Next.js "standalone", sem root), serviço `web` em `infra/deploy/docker-compose.yml`
(porta 8022, só 127.0.0.1) e nginx mandando tudo que não é `/api`, `/docs` ou `/versao.json` para ele. O CI tem o job
"App web" e o ensaio da implantação sobe o app web e passa pelo nginx (`teste_fumaca.sh`).

- tela "Criar conta" (`/cadastro`, ECO-ACE-05, ADR-0043) no celular com a API de mentira: e-mail já cadastrado
  mostra o caminho para entrar ou trocar a senha; conta criada leva a "Minhas empresas".

- produtos (CAT-003): menu do painel conforme as permissões; lista com busca (ECO-CAT-01); cadastro com grade e
  modelo Vestuário (ECO-CAT-02); produto com preço por variante e ativar/inativar (ECO-CAT-03). Conferido no
  celular, claro e escuro, com a API de mentira.

**NÃO verificado:**
- as telas contra a API real;
- o app web no servidor de produção, até o dono trocar o site do nginx (`infra/deploy/README.md`, seção 4).
