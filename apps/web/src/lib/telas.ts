/**
 * Código fixo de cada tela, no padrão de suporte SysOrdem (`APP-MOD-NN`); sigla da aplicação: ECO.
 * Toda página nova (`page.tsx` dentro de `src/app`) precisa entrar aqui: `telas.test.ts` acusa página sem
 * código e código repetido. Códigos nunca mudam nem são reaproveitados.
 */

export const SIGLA_APP = "ECO";
export const NOME_APP = "Ordem+ E-commerce";

export interface Tela {
  /** "ACE-01": 3 letras do módulo + 2 dígitos */
  codigo: string;
  /** rota modelo ("/app/produtos/[id]") */
  rota: string;
  nome: string;
}

const T = (codigo: string, rota: string, nome: string): Tela => ({ codigo, rota, nome });

export const TELAS: readonly Tela[] = [
  T("SIT-01", "/", "Página de apresentação"),
  T("SIT-02", "/termos", "Termos de uso"),
  T("SIT-03", "/privacidade", "Política de privacidade"),
  T("ACE-01", "/entrar", "Entrar"),
  T("ACE-02", "/entrar/senha", "Esqueci a senha"),
  T("ACE-03", "/nova-senha", "Criar nova senha"),
  T("ACE-04", "/convite", "Aceitar convite"),
  T("ACE-05", "/cadastro", "Criar conta"),
  T("EMP-01", "/app/empresas", "Minhas empresas"),
  T("INI-01", "/app", "Início"),
  T("CAT-01", "/app/produtos", "Produtos"),
  T("CAT-02", "/app/produtos/novo", "Novo produto"),
  T("CAT-03", "/app/produtos/[id]", "Produto"),
  T("CAT-04", "/app/produtos/[id]/etiquetas", "Etiquetas do produto"),
  T("PED-01", "/app/pedidos", "Pedidos"),
  T("PED-02", "/app/pedidos/[id]", "Pedido"),
  T("EXP-01", "/app/expedicao", "Expedição"),
  T("EXP-02", "/app/expedicao/[id]", "Tarefa de expedição"),
  T("EXP-03", "/app/expedicao/romaneios", "Romaneios de saída"),
  T("EXP-04", "/app/expedicao/romaneios/[id]", "Romaneio"),
  T("EXP-05", "/app/expedicao/retirada", "Retirada no balcão"),
  T("EXP-06", "/app/expedicao/[id]/etiquetas", "Etiquetas dos volumes"),
  T("PDV-01", "/app/caixa", "Caixa"),
  T("PDV-02", "/app/caixa/venda/[id]", "Recibo da venda"),
  T("PDV-03", "/app/caixa/movimento", "Sangria ou suprimento"),
  T("PDV-04", "/app/caixa/fechar", "Fechar o caixa"),
  T("PDV-05", "/app/caixa/historico", "Caixas anteriores"),
  T("PDV-06", "/app/caixa/historico/[id]", "Resumo do caixa"),
  T("FIN-01", "/app/financeiro", "Financeiro: contas a pagar e a receber"),
  T("FIN-02", "/app/financeiro/nova", "Nova conta"),
  T("FIN-03", "/app/financeiro/[id]", "Conta"),
  T("SUP-01", "/app/ajuda", "Preciso de ajuda"),
  T("SUP-03", "/app/ajuda/chamados", "Meus chamados"),
  T("SUP-04", "/app/ajuda/chamados/[id]", "Chamado"),
  T("CON-01", "/app/conta", "Minha conta"),
  T("EQU-01", "/app/equipe", "Equipe e convites"),
  T("PLA-01", "/app/plano", "Plano contratado"),
  T("CLI-01", "/app/clientes", "Clientes"),
  T("CLI-02", "/app/clientes/novo", "Novo cliente"),
  T("CLI-03", "/app/clientes/[id]", "Cliente"),
  T("FOR-01", "/app/fornecedores", "Fornecedores"),
  T("FOR-02", "/app/fornecedores/novo", "Novo fornecedor"),
  T("FOR-03", "/app/fornecedores/[id]", "Fornecedor"),
  T("EST-01", "/app/estoque", "Estoque"),
  T("EST-02", "/app/estoque/lancar", "Lançar no estoque"),
  T("EST-03", "/app/estoque/movimentos", "Histórico do estoque"),
  T("EST-04", "/app/estoque/movimentos/[id]", "Movimento do estoque"),
  T("PRE-01", "/app/precos", "Tabelas de preço"),
  T("PRE-02", "/app/precos/[id]", "Tabela de preço"),
  T("CFG-01", "/app/configuracoes", "Configurações"),
  T("CFG-02", "/app/configuracoes/empresa", "Empresa e WhatsApp"),
  T("CFG-03", "/app/configuracoes/pagamentos", "Pagamentos"),
  T("CFG-04", "/app/configuracoes/frete", "Frete"),
  T("CFG-05", "/app/configuracoes/entrega", "Formas de entrega"),
  T("CFG-06", "/app/configuracoes/pedidos", "Regras de pedidos"),
  T("CFG-07", "/app/configuracoes/automacoes", "Avisos automáticos"),
  T("MAR-01", "/app/marca", "Marca da loja"),
  T("LOJ-01", "/[loja]", "Vitrine da loja"),
  T("LOJ-02", "/[loja]/p/[codigo]", "Produto na loja"),
  T("LOJ-03", "/[loja]/sacola", "Sacola da loja"),
  T("LOJ-04", "/[loja]/finalizar", "Finalizar pedido"),
  T("LOJ-05", "/[loja]/pedido/[token]", "Pedido na loja"),
  T("LOJ-06", "/[loja]/privacidade", "Privacidade da loja"),
];

export const codigoCompleto = (t: Tela) => `${SIGLA_APP}-${t.codigo}`;

function casa(rota: string, caminho: string): boolean {
  const r = rota.split("/");
  const c = caminho.split("/");
  return r.length === c.length && r.every((seg, i) => (seg.startsWith("[") ? c[i] !== "" : seg === c[i]));
}

const parametros = (rota: string) => rota.split("/").filter((s) => s.startsWith("[")).length;

/** Tela do endereço atual; rota fixa ganha da rota com parâmetro. */
export function telaDoEndereco(pathname: string): Tela | null {
  const caminho = pathname.split(/[?#]/)[0]!.replace(/\/+$/, "") || "/";
  const achadas = TELAS.filter((t) => casa(t.rota, caminho));
  return achadas.sort((a, b) => parametros(a.rota) - parametros(b.rota))[0] ?? null;
}

/**
 * Texto que o selo copia para o suporte. Só identificadores técnicos: a rota modelo (nunca o id do
 * registro), sem senha, token ou dado pessoal.
 */
export function informacoesSuporte(i: {
  tela: Tela | null;
  versao: string | null;
  empresa: string | null;
  quando: Date;
  erro?: string | null;
}): string {
  const linhas = [
    `${NOME_APP} · informações para o suporte`,
    `Tela: ${i.tela ? `${codigoCompleto(i.tela)} · ${i.tela.nome}` : "sem código"}`,
    `Endereço: ${i.tela?.rota ?? "—"}`,
    `Versão: ${i.versao ?? "desconhecida"}`,
    `Empresa: ${i.empresa ?? "—"}`,
    `Data: ${i.quando.toLocaleString("pt-BR", { timeZone: "America/Sao_Paulo" })}`,
  ];
  if (i.erro) linhas.splice(2, 0, `Código do erro: ${i.erro}`);
  return linhas.join("\n");
}
