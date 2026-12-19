# ADR-0046 — Contas a pagar e a receber: parcelas, baixa e estorno

- **Situação:** aceita
- **Data:** 19/12/2026
- **Tarefa:** FIN-001 (API na faixa A, telas na faixa B)
- **Base:** spec 02 §5 (financeiro), spec 04 regra 7 (financeiro não se apaga), ADR-0017 (papéis), ADR-0021 (clientes e
  fornecedores), ADR-0035 (caixa do PDV), ADR-0042 (painel), ADR-0040 (planos).

## Contexto

A loja vende, recebe pelo Pix e pelo caixa, mas não tem onde anotar o que precisa pagar (aluguel, fornecedor, conta de
luz) nem o que tem a receber fora do caixa (venda fiada, parcelado no carnê). É a primeira peça do financeiro: precisa
ser simples no celular e não pode deixar apagar o que já foi pago.

## Decisão

1. **Conta** (`finance_entries`): a pagar ou a receber, com descrição, categoria opcional, cliente (só a receber) ou
   fornecedor (só a pagar) opcional, número do documento e observação. O valor da conta é a soma das parcelas.
2. **Parcelas** (`finance_installments`): de 1 a 36, cada uma com vencimento e valor, informadas na criação. A tela
   ajuda a dividir ("3 vezes a partir de 10/01"); o servidor só confere: valores positivos, vencimentos em ordem,
   total até R$ 9.999.999.999,99. Situação guardada: `aberta`, `paga`, `cancelada`; "vencida" é aberta com
   vencimento antes de hoje (fuso de São Paulo) e "parcial" é aberta com algo pago. Ambas são calculadas, não gravadas.
3. **Baixa** (`finance_payments`, tipo `baixa`): valor, data do pagamento (não futura), forma (dinheiro, Pix, cartão
   de débito, cartão de crédito, boleto, transferência, outro) e observação. Pode ser parcial; não pode passar do que
   falta. Exige `Idempotency-Key`: reenviar a mesma chave não paga duas vezes. A parcela trava (`FOR UPDATE`) durante
   a baixa.
4. **Estorno** é um lançamento novo (tipo `estorno`) que aponta para a baixa, com motivo obrigatório, e devolve a
   parcela a `aberta`. Cada baixa só pode ser estornada uma vez (índice único). Nada é editado ou apagado.
5. **Cancelar a conta** exige motivo e só vale sem baixa em vigor (o que foi pago precisa ser estornado antes). As
   parcelas ficam `cancelada` e continuam visíveis no histórico.
6. **Alterar:** descrição, categoria, cliente/fornecedor, documento e observação da conta; vencimento de parcela
   aberta. Valor de parcela não muda: para corrigir, cancela a conta e lança outra. Tudo vai para a auditoria.
7. **Categorias** (`finance_categories`) por empresa e por tipo (a pagar / a receber), criadas na hora pela tela.
8. **Rotas** sob `/api/v1/finance`: categorias, contas, parcelas (lista com filtro por tipo, situação, período e
   busca, ordenada por vencimento), baixa, estorno, cancelamento e um resumo (vencido, vence hoje, próximos 7 e 30
   dias, recebido e pago no mês).
9. **Permissões novas:** `financeiro.ver`, `financeiro.lancar` (criar, alterar, dar baixa) e `financeiro.estornar`
   (estornar e cancelar). Dono e administrador têm as três; a equipe nenhuma (dinheiro da empresa fica com quem
   administra). Não exigem a verificação em duas etapas.
10. **Plano:** o financeiro básico faz parte de todos os planos (spec 02 §5, P0). Escrever exige a assinatura em dia
    (402 quando bloqueada), como os outros módulos.
11. **Isolamento:** as quatro tabelas têm `tenant_id`, chaves estrangeiras compostas com a empresa e RLS. Cliente,
    fornecedor e categoria de outra empresa respondem 404.

## Fora desta etapa (registrado)

- Vendas e pedidos gerarem conta a receber sozinhos (venda fiada, carnê), compras gerarem conta a pagar (depende de
  compras) e o caixa do PDV conversar com o financeiro.
- Centro de custo, recorrência, cobrança, conciliação bancária, anexos e DRE.
- Contas a pagar e a receber no painel de gestão (ADR-0042) entram depois desta etapa.

## Consequências

- O dono tem uma agenda de contas no celular com histórico que não se perde.
- Corrigir valor errado dá dois passos (cancelar e lançar de novo), em troca de trilha limpa.
