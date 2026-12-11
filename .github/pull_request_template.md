## O quê e por quê
<!-- Objetivo da mudança e ID do backlog (ex.: TEN-001). -->

**Faixa:** [ ] A — Núcleo (backend) · [ ] B — Experiência (frontend)
**Tarefa do backlog:**

## Critérios de aceite
- [ ] ...

## Checklist (docs/especificacoes/18_ACCEPTANCE_CRITERIA.md)
- [ ] Alterei apenas pastas da minha faixa (ou este é um PR dedicado de arquivo compartilhado)
- [ ] Usuário não autorizado é bloqueado no backend
- [ ] **Tenant A não acessa dados do tenant B** (teste incluído quando há dado de empresa)
- [ ] Operações críticas são transacionais e idempotentes
- [ ] Auditoria registra ator, data, origem e motivo (quando aplicável)
- [ ] Testes unitários/integração cobrem cenários principais e negativos
- [ ] Migração versionada (somente faixa A)
- [ ] Contrato OpenAPI atualizado antes do uso pelo frontend
- [ ] Funciona em celular e desktop; estados de loading, vazio e erro (faixa B)
- [ ] Logs não expõem segredos nem dados pessoais
- [ ] Documentação atualizada
- [ ] CI verde (lint, tipos, testes, build)

## Como testar
<!-- Comandos e passos. -->

## Riscos e pendências
<!-- O que não foi verificado; integrações sem sandbox não podem ser declaradas prontas. -->

## Revisão cruzada
- [ ] Revisado por uma sessão da outra faixa
