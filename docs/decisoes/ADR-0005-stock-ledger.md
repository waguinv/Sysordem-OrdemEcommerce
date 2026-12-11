# ADR-0005 — Ledger de estoque
Status: Aceito.

Contexto: estoque é compartilhado entre PDV, loja, marketplace e compras.
Decisão: registrar movimentos imutáveis e manter saldo projetado reconciliável; reservas e transações controlam concorrência.
Consequências: histórico confiável e rastreabilidade; exige disciplina de idempotência e conciliação.
