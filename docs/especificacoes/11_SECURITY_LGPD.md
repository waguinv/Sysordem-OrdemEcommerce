# 11 — Segurança, privacidade e LGPD

## Controles mínimos
- TLS em todo tráfego.
- Senhas com Argon2id ou algoritmo moderno aprovado.
- MFA para superadmin e ações sensíveis.
- RBAC e menor privilégio.
- Sessões e refresh tokens protegidos, revogáveis e com expiração.
- Rate limiting, proteção contra brute force e abuso.
- Validação de entrada e saída; proteção contra SQL injection, XSS, CSRF e SSRF.
- CSP, cookies Secure/HttpOnly/SameSite quando aplicável.
- Segredos fora do repositório e rotacionáveis.
- Criptografia de credenciais de integrações.
- Backups cifrados.
- Auditoria de ações críticas.
- Dependências verificadas e atualizadas.
- SAST/DAST e análise de dependências no CI.
- Política de vulnerabilidade e resposta a incidentes.

## LGPD
- Identificar controlador, operador e suboperadores nos contratos.
- Mapear dados pessoais e finalidade.
- Coletar apenas dados necessários.
- Base legal e transparência adequadas por finalidade.
- Gestão de consentimento quando essa for a base aplicável.
- Canal para direitos dos titulares.
- Política de retenção e descarte.
- Exportação e exclusão/anonimização conforme obrigação legal.
- Registro de operações de tratamento.
- Processo de incidente e comunicação conforme legislação aplicável.
- Contratos com provedores e avaliação de transferência internacional, quando houver.

## Dados sensíveis
Evitar coletar dados pessoais sensíveis. Não guardar dados completos de cartão. Usar PSP para tokenização.

## Isolamento tenant
- Teste de acesso cruzado em cada módulo.
- RLS como defesa em profundidade.
- Auditoria de acessos administrativos excepcionais.
- Não confiar em IDs fornecidos pelo frontend.
- Separar storage por tenant/prefixo e validar autorização em cada download.

## Checklist de release
Nenhum release de produção sem: revisão de permissões, teste de isolamento, análise de dependências, backup restaurável, logs sem segredo, plano de rollback e aprovação do responsável.
