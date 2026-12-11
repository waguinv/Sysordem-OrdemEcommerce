# ADR-0004 — Abstração de provedor fiscal
Status: Aceito como direção arquitetural.

Contexto: regras e cobertura variam por UF, regime, documento e provedor.
Decisão: domínio fiscal próprio com adaptadores e regras versionadas; validar provedor e cobertura antes de produção.
Consequências: reduz dependência de fornecedor; exige contrato, testes de homologação e atualização legal contínua.
