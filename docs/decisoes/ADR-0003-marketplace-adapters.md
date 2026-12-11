# ADR-0003 — Adaptadores de marketplace
Status: Aceito como direção arquitetural.

Contexto: clientes podem solicitar canais diferentes e APIs variam.
Decisão: interface comum de conector, adaptadores por provedor, filas, webhooks, logs e reconciliação. Não assumir capacidades iguais.
Consequências: integração adicionável sem alterar o núcleo; custo de homologação por canal.
