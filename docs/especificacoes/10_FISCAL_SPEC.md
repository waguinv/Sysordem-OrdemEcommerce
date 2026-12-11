# 10 — Gestão fiscal brasileira

## Objetivo
Oferecer gestão de documentos e integração fiscal sem transformar o ERP em um motor tributário improvisado. O módulo deve ser provider-agnostic e configurável por empresa, estabelecimento, UF, município, regime, operação e vigência.

## Escopo funcional
- Perfil fiscal da empresa/estabelecimento.
- Cadastro fiscal de produtos: NCM, CEST quando aplicável, origem, unidade e classificações necessárias.
- Configuração de CFOP e parâmetros de operação.
- CST/CSOSN e demais códigos conforme regime e documento.
- NF-e e NFC-e conforme elegibilidade e provedor.
- Importação e leitura de XML.
- Entrada de mercadoria e associação de itens.
- Devolução, cancelamento e eventos suportados.
- Status, chave, protocolo, XML e DANFE quando aplicável.
- Rejeições com código, descrição e orientação.
- Exportação para contabilidade.
- Relatórios de documentos emitidos/recebidos.
- Histórico de mudanças em regras fiscais.

## Arquitetura
Criar domínio `fiscal` e adaptadores `FiscalProvider`.
Interface indicativa:
- validate_company_profile
- validate_document
- issue_document
- query_status
- cancel_document
- download_xml
- import_xml
- list_events
- render_danfe (se oferecido pelo provedor)

Provedor deve ser substituível sem reescrever pedidos, vendas e estoque.

## Fluxo de emissão
1. Operação comercial é confirmada.
2. Backend monta snapshot fiscal com dados e versão da regra.
3. Valida campos obrigatórios.
4. Cria solicitação idempotente.
5. Envia ao provedor.
6. Registra resposta e protocolo.
7. Atualiza status fiscal sem duplicar pedido/financeiro/estoque.
8. Trata autorização, rejeição, timeout e contingência.
9. Permite consulta/reprocessamento seguro conforme regras do provedor.

## Regras críticas
- Não presumir que todo MEI emite NF-e/NFC-e em toda operação.
- Regras dependem de enquadramento, UF, município, tipo de operação, destinatário e documento.
- Não codificar alíquotas fixas no código-fonte.
- Regras precisam de vigência e histórico.
- Alteração de cadastro fiscal deve ser auditada.
- XML autorizado deve ser preservado conforme obrigações e contrato.
- Cancelamento/devolução só quando permitido pelas regras e janelas aplicáveis.
- Não confundir relatório gerencial com escrituração/apuração oficial.
- Contingência precisa respeitar os procedimentos oficiais e capacidade do provedor.

## Reforma tributária e atualização
A estrutura deve suportar novas classificações, campos, tributos, regras, layouts e versões sem migração destrutiva. Tratar IBS/CBS e transição tributária por tabelas/versionamento e adaptadores atualizáveis. Não hardcodear cronogramas ou alíquotas sem validação oficial atualizada.

## Validação pré-produção
- Parecer de contador/especialista fiscal.
- Confirmação da cobertura do provedor por UF, regime e documento.
- Homologação com documentos de teste.
- Casos de rejeição, timeout, duplicidade e cancelamento.
- Verificação de armazenamento e exportação.
- Conferência de atualizações legais e técnicas oficiais antes de cada release relevante.
