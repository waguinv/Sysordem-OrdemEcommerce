# ADR-0001 — Monólito modular inicial
Status: Aceito como direção inicial.

Contexto: produto novo, equipe/custo limitados, vários domínios integrados.
Decisão: iniciar com backend modular, API central e workers; separar serviços somente com evidência de escala, isolamento operacional ou necessidade de deploy independente.
Consequências: menor custo operacional e maior simplicidade; exigir limites de domínio e testes para evitar acoplamento.
