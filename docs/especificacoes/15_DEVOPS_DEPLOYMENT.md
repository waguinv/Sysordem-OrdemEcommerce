# 15 — DevOps e implantação

## Ambientes
- local: Docker Compose.
- test: banco e serviços isolados.
- staging: semelhante à produção, integrações sandbox.
- production: segredos e dados separados.

## Serviços
- frontend ERP/PWA.
- storefront.
- API FastAPI.
- worker.
- scheduler.
- PostgreSQL.
- Redis.
- storage S3 compatível.
- reverse proxy TLS.
- observabilidade.

## CI/CD
1. lint e format.
2. typecheck.
3. testes unitários.
4. testes integração.
5. análise de dependências e segurança.
6. build de imagens.
7. deploy staging.
8. smoke tests.
9. aprovação manual para produção.
10. deploy com migração compatível e rollback planejado.

## VPS
- Docker/Compose para início, com volumes e rede privada.
- Firewall: expor apenas portas necessárias.
- SSH por chave, sem login root direto.
- TLS automático.
- Banco e Redis não expostos publicamente.
- Backups offsite e restauração testada.
- Monitorar CPU, RAM, disco, banco, filas, erros e uptime.
- Definir política de atualização e janela de manutenção.

## GitHub
- Branch protection.
- Pull requests.
- CODEOWNERS se equipe crescer.
- Secrets em GitHub Actions/secret manager.
- Nunca comitar `.env`, tokens, certificados ou dumps reais.
- `.env.example` apenas com nomes e valores fictícios.

## Produção
Antes de aceitar clientes pagantes:
- domínio e DNS;
- termos, privacidade e contrato SaaS;
- suporte e canal de incidente;
- backups restauráveis;
- isolamento tenant validado;
- carga e segurança;
- monitoramento;
- plano de rollback;
- homologação fiscal e pagamentos.
