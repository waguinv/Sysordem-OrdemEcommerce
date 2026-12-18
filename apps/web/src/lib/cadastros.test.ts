import { describe, expect, it } from "vitest";

import {
  alteracoesCliente,
  alteracoesFornecedor,
  type Cliente,
  clienteParaForm,
  enderecosParaApi,
  enderecoVazio,
  formatarDocumento,
  formatarTelefone,
  type Fornecedor,
  fornecedorParaForm,
  linhaEndereco,
  linkWhatsapp,
  nomeExibido,
  novoClienteParaApi,
  problemaEndereco,
} from "./cadastros";

const endereco = {
  id: "e1",
  label: "Casa",
  zip_code: "01310100",
  street: "Av. Paulista",
  number: "1000",
  complement: null,
  district: "Bela Vista",
  city: "São Paulo",
  state: "SP" as const,
  is_default: true,
};

const cliente: Cliente = {
  id: "c1",
  kind: "pf",
  name: "Ana Souza",
  trade_name: null,
  document: "52998224725",
  document_masked: false,
  email: "ana@exemplo.com",
  phone: "11987654321",
  phone_is_whatsapp: true,
  notes: null,
  accepts_marketing: false,
  marketing_consent_at: null,
  price_list_id: null,
  status: "ativo",
  anonymized_at: null,
  addresses: [endereco],
  created_at: "2026-12-17T10:00:00Z",
  updated_at: "2026-12-17T10:00:00Z",
};

describe("formatação", () => {
  it("formata CPF, CNPJ numérico e alfanumérico; mascarado sai igual", () => {
    expect(formatarDocumento("52998224725")).toBe("529.982.247-25");
    expect(formatarDocumento("11222333000181")).toBe("11.222.333/0001-81");
    expect(formatarDocumento("12abc34501de35")).toBe("12.ABC.345/01DE-35");
    expect(formatarDocumento("***.982.247-**")).toBe("***.982.247-**");
    expect(formatarDocumento(null)).toBe("");
  });

  it("formata celular e fixo; monta o link do WhatsApp só com telefone válido", () => {
    expect(formatarTelefone("11987654321")).toBe("(11) 98765-4321");
    expect(formatarTelefone("1134567890")).toBe("(11) 3456-7890");
    expect(linkWhatsapp("11987654321")).toBe("https://wa.me/5511987654321");
    expect(linkWhatsapp("1134567890")).toBeNull(); // fixo não tem WhatsApp
    expect(linkWhatsapp("123")).toBeNull();
    expect(linkWhatsapp(null)).toBeNull();
  });

  it("monta a linha do endereço e o nome exibido", () => {
    expect(linhaEndereco(endereco)).toBe("Av. Paulista, 1000 · Bela Vista · São Paulo/SP · CEP 01310-100");
    expect(nomeExibido({ name: "Loja X Ltda", trade_name: "Loja X" })).toEqual({ principal: "Loja X", secundario: "Loja X Ltda" });
    expect(nomeExibido({ name: "Ana", trade_name: null })).toEqual({ principal: "Ana", secundario: null });
  });
});

describe("endereços", () => {
  it("aponta o primeiro problema em linguagem simples", () => {
    const a = { ...enderecoVazio(true), zip_code: "01310-100", street: "Rua A", number: "10", district: "Centro", city: "Rio" };
    expect(problemaEndereco(a)).toBe("escolha o estado");
    expect(problemaEndereco({ ...a, state: "RJ" })).toBeNull();
    expect(problemaEndereco({ ...a, state: "RJ", zip_code: "123" })).toBe("CEP com 8 dígitos");
  });

  it("garante um endereço principal e limpa o CEP", () => {
    const base = { ...enderecoVazio(false), zip_code: "01310-100", street: "Rua A", number: "10", district: "Centro", city: "Rio", state: "RJ" };
    const r = enderecosParaApi([base, { ...base, chave: "x" }]);
    expect(r.map((e) => e.is_default)).toEqual([true, false]);
    expect(r[0]!.zip_code).toBe("01310100");
    expect(r[0]!.complement).toBeNull();
  });
});

describe("cliente", () => {
  it("cadastro novo: campos vazios viram null e nome fantasia só vai para PJ", () => {
    const d = { ...clienteParaForm(cliente), fantasia: "Ignorado", email: " ", enderecos: [] };
    const r = novoClienteParaApi(d);
    expect(r.trade_name).toBeNull();
    expect(r.email).toBeNull();
    expect(r.addresses).toEqual([]);
  });

  it("alteração sem mudança não envia nada", () => {
    expect(alteracoesCliente(cliente, clienteParaForm(cliente))).toEqual({});
  });

  it("envia só o que mudou; telefone formatado igual não conta como mudança", () => {
    const d = { ...clienteParaForm(cliente), nome: "Ana Lima", telefone: "(11) 98765-4321", email: "" };
    expect(alteracoesCliente(cliente, d)).toEqual({ name: "Ana Lima", email: null });
  });

  it("CPF mascarado nunca volta para a API", () => {
    const mascarado = { ...cliente, document: "***.982.247-**", document_masked: true };
    const d = clienteParaForm(mascarado);
    expect(d.documento).toBe("");
    expect(alteracoesCliente(mascarado, d)).toEqual({});
  });

  it("endereços só vão quando a lista muda", () => {
    const d = clienteParaForm(cliente);
    d.enderecos = [{ ...d.enderecos[0]!, number: "2000" }];
    const mud = alteracoesCliente(cliente, d);
    expect(Object.keys(mud)).toEqual(["addresses"]);
    expect(mud.addresses![0]!.number).toBe("2000");
  });
});

describe("fornecedor", () => {
  const fornecedor: Fornecedor = {
    id: "f1",
    kind: "pj",
    name: "Tecidos Brasil Ltda",
    trade_name: "Tecidos Brasil",
    document: "11222333000181",
    contact_name: "Carlos",
    email: null,
    phone: "1134567890",
    notes: null,
    status: "ativo",
    created_at: "2026-12-17T10:00:00Z",
    updated_at: "2026-12-17T10:00:00Z",
  };

  it("sem mudança não envia nada; documento formatado igual não conta", () => {
    expect(alteracoesFornecedor(fornecedor, fornecedorParaForm(fornecedor))).toEqual({});
  });

  it("apagar o contato envia null", () => {
    const d = { ...fornecedorParaForm(fornecedor), contato: "" };
    expect(alteracoesFornecedor(fornecedor, d)).toEqual({ contact_name: null });
  });
});

describe("conferência antes de enviar", () => {
  it("valida CPF e CNPJ (numérico e alfanumérico) pela mesma regra do servidor", async () => {
    const { cpfValido, cnpjValido, normalizarDocumento } = await import("./cadastros");
    expect(cpfValido("52998224725")).toBe(true);
    expect(cpfValido("11111111111")).toBe(false);
    expect(cpfValido("52998224724")).toBe(false);
    expect(cnpjValido("11222333000181")).toBe(true);
    expect(cnpjValido("11222333000180")).toBe(false);
    expect(cnpjValido(normalizarDocumento("12.ABC.345/01DE-35"))).toBe(true);
  });

  it("aponta o campo com problema no cliente e no fornecedor", async () => {
    const { problemaCliente, problemaFornecedor, fornecedorParaForm } = await import("./cadastros");
    const base = clienteParaForm(cliente);
    expect(problemaCliente(base)).toBeNull();
    expect(problemaCliente({ ...base, documento: "111.111.111-11" })).toBe("CPF inválido: confira os números.");
    expect(problemaCliente({ ...base, documento: "111.111.111-11" }, true)).toBeNull();
    expect(problemaCliente({ ...base, telefone: "98765" })).toMatch(/^Telefone inválido/);
    expect(problemaCliente({ ...base, telefone: "+55 11 98765-4321" })).toBeNull();
    expect(problemaCliente({ ...base, email: "ana@" })).toBe("E-mail inválido.");
    const f = fornecedorParaForm({
      id: "f", kind: "pj", name: "Fornecedor", trade_name: null, document: null, contact_name: null,
      email: null, phone: null, notes: null, status: "ativo", created_at: "", updated_at: "",
    });
    expect(problemaFornecedor({ ...f, documento: "12.345.678/0001-00" })).toBe("CNPJ inválido: confira os números.");
  });
});
