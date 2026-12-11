# packages/api-contract — contrato da API (faixa A)

`openapi.json` é **gerado** a partir do código da API e versionado aqui (ADR-0015 §8). Não edite à mão.

- Atualizar (faixa A, em `apps/api`): `uv run python -m sysordem_api.openapi_export`
- A CI falha se o arquivo divergir do código (`apps/api/tests/test_contract.py`).
- A faixa B gera o cliente TypeScript a partir deste arquivo e usa mock enquanto o endpoint responder 501.

## Convenções que o frontend pode assumir
- Rotas de negócio sob `/api/v1`; o navegador chama pela **mesma origem** do app web (sem CORS).
- `operationId` = `<tag>_<função>` (ex.: `auth_login`).
- Erros sempre `{code, message, details, request_id}`; `request_id` também no cabeçalho `X-Request-ID`.
- Métodos que alteram dados exigem o cabeçalho `X-Requested-With: sysordem` (senão 403 `csrf`).
- Sessão em cookie HttpOnly: o frontend não lê nem guarda token.
