/**
 * Regras de tela da expedição (FUL-002): separação, conferência, volumes, romaneio e retirada.
 * Só decidem o que mostrar e barram erro de digitação: o servidor confere permissão, dono da
 * tarefa, estado e quantidades de novo em cada leitura (ADR-0030 e ADR-0031).
 */
import type { Esquemas } from "./api";
import type { Passo } from "./pedidos";

export type Tarefa = Esquemas["TaskOut"];
export type ResumoTarefa = Esquemas["TaskSummary"];
export type ItemTarefa = Esquemas["TaskItemOut"];
export type SituacaoTarefa = Tarefa["status"];
export type Etapa = "separar" | "conferir" | "decidir" | "despachar";
export type MotivoFalta = Esquemas["ShortageIn"]["reason"];
export type Romaneio = Esquemas["ManifestOut"];
export type ResumoRomaneio = Esquemas["ManifestSummary"];
export type PedidoRomaneio = Esquemas["ManifestOrderOut"];
export type ConfigExpedicao = Esquemas["FulfillmentSettingsOut"];
export type VolumeApi = Esquemas["PackageIn"];

export const ETAPAS: readonly { valor: Etapa; nome: string; vazio: string }[] = [
  { valor: "separar", nome: "Separar", vazio: "Nenhum pedido para separar. Pedidos pagos entram aqui sozinhos." },
  { valor: "conferir", nome: "Conferir", vazio: "Nenhum pedido esperando conferência." },
  { valor: "decidir", nome: "Com falta", vazio: "Nenhum pedido com falta de peça." },
  { valor: "despachar", nome: "Embalados", vazio: "Nenhum pedido embalado esperando sair." },
];

const SITUACOES: Record<SituacaoTarefa, string> = {
  a_separar: "Para separar",
  separando: "Separando",
  com_falta: "Com falta",
  a_conferir: "Para conferir",
  conferindo: "Conferindo",
  embalado: "Embalado",
  despachado: "Despachado",
  retirado: "Retirado",
  cancelado: "Cancelado",
};
export const nomeSituacaoTarefa = (s: string) => SITUACOES[s as SituacaoTarefa] ?? s;

/** Cor da etiqueta da tarefa: pede ação (alerta), terminou (ok), cancelada (apagado). */
export function tomTarefa(s: string): "alerta" | "ok" | "apagado" | "normal" {
  if (s === "com_falta") return "alerta";
  if (s === "despachado" || s === "retirado") return "ok";
  if (s === "cancelado") return "apagado";
  return "normal";
}

export const MOTIVOS_FALTA: readonly { valor: MotivoFalta; nome: string }[] = [
  { valor: "sem_saldo", nome: "Não tem a peça" },
  { valor: "nao_encontrado", nome: "Não achei na prateleira" },
  { valor: "avariado", nome: "Peça com defeito" },
];
const NOMES_MOTIVO = Object.fromEntries(MOTIVOS_FALTA.map((m) => [m.valor, m.nome])) as Record<string, string>;
export const nomeMotivoFalta = (m: string) => NOMES_MOTIVO[m] ?? m;

/** Quantidades vêm como texto decimal ("2.000"): número para conta, texto curto para a tela. */
export const num = (q: string) => Number(q) || 0;
export const qtd = (q: string | number) =>
  (typeof q === "number" ? q : num(q)).toLocaleString("pt-BR", { maximumFractionDigits: 3 });

/** Nome do item na lista: "Vestido Lastex · M / Azul". */
export const nomeItemTarefa = (i: Pick<ItemTarefa, "product_name" | "options" | "internal_code">) =>
  [i.product_name ?? i.internal_code, i.options].filter(Boolean).join(" · ");

/** Quanto do item já passou na etapa atual (separado na separação, conferido na conferência). */
export function feitoNaEtapa(i: ItemTarefa, situacao: string): number {
  return situacao === "conferindo" || situacao === "a_conferir" ? num(i.checked) : num(i.picked);
}

/** O que ainda falta ler no item. Na separação, a falta registrada também conta como resolvida. */
export function faltaLer(i: ItemTarefa, situacao: string): number {
  const conferencia = situacao === "conferindo" || situacao === "a_conferir";
  const resolvido = conferencia ? num(i.checked) : num(i.picked) + num(i.short);
  return Math.max(0, num(i.quantity) - resolvido);
}

/** Progresso da etapa em peças: "3 de 5". */
export function progresso(t: Pick<Tarefa, "items" | "status">): { feito: number; total: number; completo: boolean } {
  let feito = 0;
  let total = 0;
  for (const i of t.items) {
    total += num(i.quantity);
    feito += num(i.quantity) - faltaLer(i, t.status);
  }
  return { feito, total, completo: total > 0 && feito >= total };
}

/** Quem está com a tarefa nesta etapa (separando ou conferindo). */
export function responsavel(t: Pick<Tarefa, "status" | "picker_id" | "packer_id">): string | null {
  if (t.status === "separando") return t.picker_id;
  if (t.status === "conferindo") return t.packer_id;
  return null;
}

/** "comigo": a pessoa pode ler; "outra": precisa assumir; "livre": pode começar; null: etapa sem leitura. */
export function posse(t: Pick<Tarefa, "status" | "picker_id" | "packer_id">, eu: string): "comigo" | "outra" | "livre" | null {
  if (t.status === "a_separar" || t.status === "a_conferir") return "livre";
  const dono = responsavel(t);
  if (t.status !== "separando" && t.status !== "conferindo") return null;
  return dono === eu ? "comigo" : "outra";
}

/** Código lido pela câmera, leitor ou teclado: sem espaços nas pontas, até 40 caracteres. */
export function codigoLido(texto: string): string | null {
  const c = texto.trim();
  return c.length >= 1 && c.length <= 40 ? c : null;
}

/** Quantidade de uma leitura ou falta: inteiro de 1 a 9999 (peças), ou com até 3 casas se a unidade permitir. */
export function quantidadeLeitura(texto: string): string | null {
  const t = texto.trim().replace(",", ".");
  if (!/^\d{1,4}(\.\d{1,3})?$/.test(t)) return null;
  const n = Number(t);
  return n > 0 ? String(n) : null;
}

/** Código de retirada: 6 dígitos (aceita espaço ou traço no meio, como o cliente costuma digitar). */
export function codigoRetirada(texto: string): string | null {
  const d = texto.replace(/[\s-]/g, "");
  return /^\d{6}$/.test(d) ? d : null;
}

/** Código do volume na etiqueta: "1042-2". */
export function codigoVolume(texto: string): string | null {
  const c = texto.trim();
  return /^\d{1,9}-\d{1,2}$/.test(c) ? c : null;
}

export interface FormVolume {
  peso: string;
  altura: string;
  largura: string;
  comprimento: string;
}
export const volumeVazio = (): FormVolume => ({ peso: "", altura: "", largura: "", comprimento: "" });

function inteiroOpcional(texto: string, max: number): number | null | undefined {
  const t = texto.trim();
  if (!t) return null;
  if (!/^\d+$/.test(t)) return undefined;
  const n = Number(t);
  return n >= 1 && n <= max ? n : undefined;
}

/** Volumes para fechar a embalagem: de 1 a 20, peso (g) e medidas (cm) opcionais. */
export function volumesParaApi(vols: FormVolume[]): { ok: VolumeApi[] } | { erro: string } {
  if (vols.length < 1 || vols.length > 20) return { erro: "Informe de 1 a 20 volumes." };
  const out: VolumeApi[] = [];
  for (const [n, v] of vols.entries()) {
    const peso = inteiroOpcional(v.peso, 1_000_000);
    const altura = inteiroOpcional(v.altura, 500);
    const largura = inteiroOpcional(v.largura, 500);
    const comprimento = inteiroOpcional(v.comprimento, 500);
    if (peso === undefined) return { erro: `Volume ${n + 1}: peso em gramas, número inteiro (ex.: 350).` };
    if (altura === undefined || largura === undefined || comprimento === undefined) {
      return { erro: `Volume ${n + 1}: medidas em centímetros, de 1 a 500.` };
    }
    out.push({ weight_grams: peso, height_cm: altura, width_cm: largura, length_cm: comprimento });
  }
  return { ok: out };
}

/** Volumes que ainda faltam ler de um pedido no romaneio: [2, 3] de 3. */
export function volumesFaltando(p: Pick<PedidoRomaneio, "packages_scanned" | "packages_total">): number[] {
  const lidos = new Set(p.packages_scanned);
  return Array.from({ length: p.packages_total }, (_, i) => i + 1).filter((n) => !lidos.has(n));
}

/** O romaneio pode sair: tem pedido e todos os volumes de todos os pedidos foram lidos. */
export const romaneioPronto = (r: Pick<Romaneio, "orders">) => r.orders.length > 0 && r.orders.every((o) => o.complete);

const ROMANEIOS: Record<Romaneio["status"], string> = { aberto: "Aberto", despachado: "Saiu", cancelado: "Cancelado" };
export const nomeSituacaoRomaneio = (s: string) => ROMANEIOS[s as Romaneio["status"]] ?? s;

/**
 * Passos manuais do pedido quando ele tem tarefa de expedição: separar e embalar são feitos na
 * expedição; despachar sai no romaneio e a retirada embalada usa o código. Continuam o balcão
 * (retirada entregue direto, antes de separar) e a confirmação de entrega depois do despacho.
 */
export function passosComTarefa(passos: Passo[], status: string): Passo[] {
  return passos.filter((p) => (status === "confirmado" && p.para === "entregue") || status === "despachado");
}
