/**
 * Regras de tela de clientes e fornecedores (PNL-002). Só formatam e montam o que vai para a API: o
 * servidor valida CPF/CNPJ, telefone, CEP e permissões de novo (CUS-001, ADR-0021).
 */
import type { Esquemas } from "./api";

export type Cliente = Esquemas["CustomerOut"];
export type ResumoCliente = Esquemas["CustomerSummary"];
export type PaginaClientes = Esquemas["CustomerPage"];
export type NovoCliente = Esquemas["CustomerCreate"];
export type AlteracaoCliente = Esquemas["CustomerUpdate"];
export type Endereco = Esquemas["AddressOut"];
export type EnderecoEnviado = Esquemas["AddressIn"];
export type Fornecedor = Esquemas["SupplierOut"];
export type ResumoFornecedor = Esquemas["SupplierSummary"];
export type PaginaFornecedores = Esquemas["SupplierPage"];
export type NovoFornecedor = Esquemas["SupplierCreate"];
export type AlteracaoFornecedor = Esquemas["SupplierUpdate"];
export type TipoPessoa = "pf" | "pj";
export type ListaPreco = Esquemas["PriceListOut"];

export const LIMITE_ENDERECOS = 5;

export const UFS = [
  "AC", "AL", "AM", "AP", "BA", "CE", "DF", "ES", "GO", "MA", "MG", "MS", "MT", "PA",
  "PB", "PE", "PI", "PR", "RJ", "RN", "RO", "RR", "RS", "SC", "SE", "SP", "TO",
] as const;

const digitos = (s: string) => s.replace(/\D/g, "");

/** "12345678901" → "123.456.789-01"; CNPJ → "12.345.678/0001-95". Mascarado ou fora do padrão sai como veio. */
export function formatarDocumento(doc: string | null | undefined): string {
  if (!doc) return "";
  if (doc.includes("*")) return doc;
  const d = doc.toUpperCase();
  if (/^\d{11}$/.test(d)) return `${d.slice(0, 3)}.${d.slice(3, 6)}.${d.slice(6, 9)}-${d.slice(9)}`;
  if (/^[0-9A-Z]{12}\d{2}$/.test(d)) {
    return `${d.slice(0, 2)}.${d.slice(2, 5)}.${d.slice(5, 8)}/${d.slice(8, 12)}-${d.slice(12)}`;
  }
  return doc;
}

export const nomeDocumento = (tipo: string) => (tipo === "pj" ? "CNPJ" : "CPF");

/** "11987654321" → "(11) 98765-4321"; fixo com 10 dígitos → "(11) 3456-7890". */
export function formatarTelefone(tel: string | null | undefined): string {
  if (!tel) return "";
  const d = digitos(tel);
  if (d.length === 11) return `(${d.slice(0, 2)}) ${d.slice(2, 7)}-${d.slice(7)}`;
  if (d.length === 10) return `(${d.slice(0, 2)}) ${d.slice(2, 6)}-${d.slice(6)}`;
  return tel;
}

/** Link para abrir a conversa no WhatsApp (sem texto pronto); só celular (11 dígitos com DDD). */
export function linkWhatsapp(tel: string | null | undefined): string | null {
  const d = digitos(tel ?? "");
  return d.length === 11 ? `https://wa.me/55${d}` : null;
}

export const formatarCep = (cep: string) => (/^\d{8}$/.test(cep) ? `${cep.slice(0, 5)}-${cep.slice(5)}` : cep);

/** Linha de endereço: "Rua A, 10 (apto 2) · Centro · Cidade/UF · CEP 01310-100". */
export function linhaEndereco(a: Pick<Endereco, "street" | "number" | "complement" | "district" | "city" | "state" | "zip_code">): string {
  const rua = `${a.street}, ${a.number}` + (a.complement ? ` (${a.complement})` : "");
  return [rua, a.district, `${a.city}/${a.state}`, `CEP ${formatarCep(a.zip_code)}`].join(" · ");
}

/** Nome que aparece nas listas: nome fantasia, quando houver, com a razão social menor ao lado. */
export function nomeExibido(p: { name: string; trade_name: string | null }): { principal: string; secundario: string | null } {
  return p.trade_name ? { principal: p.trade_name, secundario: p.name } : { principal: p.name, secundario: null };
}

/** Endereço em edição no formulário: tudo texto, como nos campos. */
export interface EnderecoForm {
  chave: string;
  label: string;
  zip_code: string;
  street: string;
  number: string;
  complement: string;
  district: string;
  city: string;
  state: string;
  is_default: boolean;
}

let sequencia = 0;
export const enderecoVazio = (principal: boolean): EnderecoForm => ({
  chave: `novo-${++sequencia}`,
  label: "",
  zip_code: "",
  street: "",
  number: "",
  complement: "",
  district: "",
  city: "",
  state: "",
  is_default: principal,
});

export const enderecoParaForm = (a: Endereco): EnderecoForm => ({
  chave: a.id,
  label: a.label ?? "",
  zip_code: formatarCep(a.zip_code),
  street: a.street,
  number: a.number,
  complement: a.complement ?? "",
  district: a.district,
  city: a.city,
  state: a.state,
  is_default: a.is_default,
});

/** Primeiro problema que impede enviar o endereço, em linguagem simples; `null` se está bom. */
export function problemaEndereco(a: EnderecoForm): string | null {
  if (digitos(a.zip_code).length !== 8) return "CEP com 8 dígitos";
  if (a.street.trim().length < 2) return "informe a rua";
  if (!a.number.trim()) return 'informe o número (ou "S/N")';
  if (a.district.trim().length < 2) return "informe o bairro";
  if (a.city.trim().length < 2) return "informe a cidade";
  if (!(UFS as readonly string[]).includes(a.state)) return "escolha o estado";
  return null;
}

const vazioParaNull = (s: string) => (s.trim() ? s.trim() : null);

/** Lista do formulário → corpo da API. Garante um principal: o marcado ou, sem nenhum, o primeiro. */
export function enderecosParaApi(lista: EnderecoForm[]): EnderecoEnviado[] {
  const temPrincipal = lista.some((a) => a.is_default);
  return lista.map((a, i) => ({
    label: vazioParaNull(a.label),
    zip_code: digitos(a.zip_code),
    street: a.street.trim(),
    number: a.number.trim(),
    complement: vazioParaNull(a.complement),
    district: a.district.trim(),
    city: a.city.trim(),
    state: a.state as EnderecoEnviado["state"],
    is_default: temPrincipal ? a.is_default : i === 0,
  }));
}

/** Campos de texto do cliente, como estão no formulário. */
export interface DadosCliente {
  tipo: TipoPessoa;
  nome: string;
  fantasia: string;
  documento: string;
  email: string;
  telefone: string;
  whatsapp: boolean;
  observacoes: string;
  ofertas: boolean;
  lista: string;
  enderecos: EnderecoForm[];
}

export function clienteParaForm(c: Cliente): DadosCliente {
  return {
    tipo: c.kind,
    nome: c.name,
    fantasia: c.trade_name ?? "",
    documento: c.document_masked ? "" : formatarDocumento(c.document),
    email: c.email ?? "",
    telefone: formatarTelefone(c.phone),
    whatsapp: c.phone_is_whatsapp,
    observacoes: c.notes ?? "",
    ofertas: c.accepts_marketing,
    lista: c.price_list_id ?? "",
    enderecos: c.addresses.map(enderecoParaForm),
  };
}

export function novoClienteParaApi(d: DadosCliente): NovoCliente {
  return {
    kind: d.tipo,
    name: d.nome.trim(),
    trade_name: d.tipo === "pj" ? vazioParaNull(d.fantasia) : null,
    document: vazioParaNull(d.documento),
    email: vazioParaNull(d.email),
    phone: vazioParaNull(d.telefone),
    phone_is_whatsapp: d.whatsapp,
    notes: vazioParaNull(d.observacoes),
    accepts_marketing: d.ofertas,
    price_list_id: d.lista || null,
    addresses: enderecosParaApi(d.enderecos),
  };
}

const mesmoTexto = (a: string | null | undefined, b: string | null) => (a ?? null) === b;

/**
 * Só o que mudou, para o PATCH. Documento mascarado nunca vai de volta (quem não vê o CPF inteiro
 * não consegue trocá-lo); endereços só vão se a lista mudou (o servidor troca a lista inteira).
 */
export function alteracoesCliente(original: Cliente, d: DadosCliente): AlteracaoCliente {
  const novo = novoClienteParaApi(d);
  const mud: AlteracaoCliente = {};
  if (novo.name !== original.name) mud.name = novo.name;
  if (original.kind === "pj" && !mesmoTexto(original.trade_name, novo.trade_name ?? null)) mud.trade_name = novo.trade_name ?? null;
  if (!original.document_masked) {
    const doc = novo.document ? novo.document.replace(/[^0-9A-Za-z]/g, "").toUpperCase() : null;
    if (!mesmoTexto(original.document, doc)) mud.document = novo.document ?? null;
  }
  if (!mesmoTexto(original.email, novo.email ?? null)) mud.email = novo.email ?? null;
  const tel = novo.phone ? digitos(novo.phone) : null;
  if (!mesmoTexto(original.phone, tel)) mud.phone = novo.phone ?? null;
  if (novo.phone_is_whatsapp !== original.phone_is_whatsapp) mud.phone_is_whatsapp = novo.phone_is_whatsapp;
  if (!mesmoTexto(original.notes, novo.notes ?? null)) mud.notes = novo.notes ?? null;
  if (novo.accepts_marketing !== original.accepts_marketing) mud.accepts_marketing = novo.accepts_marketing;
  if (!mesmoTexto(original.price_list_id, novo.price_list_id ?? null)) mud.price_list_id = novo.price_list_id ?? null;
  const antes = JSON.stringify(enderecosParaApi(original.addresses.map(enderecoParaForm)));
  if (JSON.stringify(novo.addresses) !== antes) mud.addresses = novo.addresses;
  return mud;
}

/** Campos do fornecedor, como estão no formulário. */
export interface DadosFornecedor {
  tipo: TipoPessoa;
  nome: string;
  fantasia: string;
  documento: string;
  contato: string;
  email: string;
  telefone: string;
  observacoes: string;
}

export const fornecedorParaForm = (f: Fornecedor): DadosFornecedor => ({
  tipo: f.kind,
  nome: f.name,
  fantasia: f.trade_name ?? "",
  documento: formatarDocumento(f.document),
  contato: f.contact_name ?? "",
  email: f.email ?? "",
  telefone: formatarTelefone(f.phone),
  observacoes: f.notes ?? "",
});

export function novoFornecedorParaApi(d: DadosFornecedor): NovoFornecedor {
  return {
    kind: d.tipo,
    name: d.nome.trim(),
    trade_name: vazioParaNull(d.fantasia),
    document: vazioParaNull(d.documento),
    contact_name: vazioParaNull(d.contato),
    email: vazioParaNull(d.email),
    phone: vazioParaNull(d.telefone),
    notes: vazioParaNull(d.observacoes),
  };
}

export function alteracoesFornecedor(original: Fornecedor, d: DadosFornecedor): AlteracaoFornecedor {
  const novo = novoFornecedorParaApi(d);
  const mud: AlteracaoFornecedor = {};
  if (novo.name !== original.name) mud.name = novo.name;
  if (!mesmoTexto(original.trade_name, novo.trade_name ?? null)) mud.trade_name = novo.trade_name ?? null;
  const doc = novo.document ? novo.document.replace(/[^0-9A-Za-z]/g, "").toUpperCase() : null;
  if (!mesmoTexto(original.document, doc)) mud.document = novo.document ?? null;
  if (!mesmoTexto(original.contact_name, novo.contact_name ?? null)) mud.contact_name = novo.contact_name ?? null;
  if (!mesmoTexto(original.email, novo.email ?? null)) mud.email = novo.email ?? null;
  const tel = novo.phone ? digitos(novo.phone) : null;
  if (!mesmoTexto(original.phone, tel)) mud.phone = novo.phone ?? null;
  if (!mesmoTexto(original.notes, novo.notes ?? null)) mud.notes = novo.notes ?? null;
  return mud;
}

export const vazio = (o: object) => Object.keys(o).length === 0;

/** `id` do cadastro que já tem o documento (409 `documento_ja_cadastrado`), para oferecer o link. */
export function idDuplicado(code: string, details: unknown): string | null {
  if (code !== "documento_ja_cadastrado" || !details || typeof details !== "object") return null;
  const id = (details as Record<string, unknown>).id;
  return typeof id === "string" && /^[0-9a-f-]{36}$/i.test(id) ? id : null;
}

// ---------- conferência antes de enviar (a mesma regra do servidor, parties/documents.py) ----------
// O servidor responde 422 sem dizer o campo quando a regra envolve mais de um campo (ex.: CPF
// que não confere com o tipo de pessoa), para não devolver o que foi digitado. Por isso a tela
// confere antes e aponta o campo; o servidor confere tudo de novo.

export const normalizarDocumento = (doc: string) => doc.replace(/[\s./-]/g, "").toUpperCase();

function dv(valores: number[], pesos: number[]): number {
  const resto = valores.reduce((s, v, i) => s + v * pesos[i]!, 0) % 11;
  return resto < 2 ? 0 : 11 - resto;
}

export function cpfValido(doc: string): boolean {
  if (!/^\d{11}$/.test(doc) || new Set(doc).size === 1) return false;
  const n = [...doc].map(Number);
  const p = (de: number) => Array.from({ length: de - 1 }, (_, i) => de - i);
  return n[9] === dv(n.slice(0, 9), p(10)) && n[10] === dv(n.slice(0, 10), p(11));
}

const CNPJ_P1 = [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2];
const CNPJ_P2 = [6, ...CNPJ_P1];

/** CNPJ numérico ou alfanumérico (IN RFB 2.229/2024): valor de cada caractere = código ASCII − 48. */
export function cnpjValido(doc: string): boolean {
  if (!/^[0-9A-Z]{12}\d{2}$/.test(doc) || new Set(doc).size === 1) return false;
  const v = [...doc].map((c) => c.charCodeAt(0) - 48);
  return v[12] === dv(v.slice(0, 12), CNPJ_P1) && v[13] === dv(v.slice(0, 13), CNPJ_P2);
}

/** Com DDD (10 ou 11 dígitos), aceita +55 na frente. */
export function telefoneValido(tel: string): boolean {
  let d = digitos(tel);
  if ((d.length === 12 || d.length === 13) && d.startsWith("55")) d = d.slice(2);
  return (d.length === 10 || d.length === 11) && d[0] !== "0";
}

const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

function problemaComum(tipo: TipoPessoa, documento: string, telefone: string, email: string): string | null {
  const doc = normalizarDocumento(documento);
  if (doc) {
    if (tipo === "pf" && !cpfValido(doc)) return "CPF inválido: confira os números.";
    if (tipo === "pj" && !cnpjValido(doc)) return "CNPJ inválido: confira os números.";
  }
  if (telefone.trim() && !telefoneValido(telefone)) return "Telefone inválido: use o DDD, por exemplo (11) 98765-4321.";
  if (email.trim() && !EMAIL.test(email.trim())) return "E-mail inválido.";
  return null;
}

/** Primeiro problema do cliente antes de enviar; `null` se está bom. Documento mascarado não é conferido. */
export function problemaCliente(d: DadosCliente, documentoMascarado = false): string | null {
  if (d.nome.trim().length < 2) return "Informe o nome (pelo menos 2 letras).";
  const comum = problemaComum(d.tipo, documentoMascarado ? "" : d.documento, d.telefone, d.email);
  if (comum) return comum;
  const i = d.enderecos.findIndex((a) => problemaEndereco(a));
  return i >= 0 ? `Endereço ${i + 1}: ${problemaEndereco(d.enderecos[i]!)}.` : null;
}

export function problemaFornecedor(d: DadosFornecedor): string | null {
  if (d.nome.trim().length < 2) return "Informe o nome (pelo menos 2 letras).";
  return problemaComum(d.tipo, d.documento, d.telefone, d.email);
}
