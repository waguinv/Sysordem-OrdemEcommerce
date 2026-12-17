/**
 * Chamadas à API pela mesma origem (ADR-0015). Toda chamada que altera dados leva o cabeçalho
 * `X-Requested-With: sysordem` (proteção contra CSRF). Erros chegam no envelope
 * `{code, message, details, request_id}` (spec 06).
 */
import type { components } from "./api-contrato";

export type Esquemas = components["schemas"];
export type Usuario = Esquemas["UserOut"];
export type Empresa = Esquemas["TenantOut"];
export type PlanoEmpresa = Esquemas["TenantPlanOut"];
export type DesafioMfa = Esquemas["MfaChallengeOut"];

export class ErroApi extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly requestId: string | null,
    readonly details: unknown = null,
  ) {
    super(message);
  }
}

const MENSAGEM_PADRAO = "Não foi possível concluir agora. Tente de novo em instantes.";

export async function lerErro(r: Response): Promise<ErroApi> {
  const requestId = r.headers.get("x-request-id");
  try {
    const b = (await r.json()) as Partial<Esquemas["ErrorBody"]>;
    if (typeof b.code === "string" && typeof b.message === "string") {
      return new ErroApi(r.status, b.code, b.message, b.request_id ?? requestId, b.details ?? null);
    }
  } catch {
    // corpo que não é JSON (ex.: proxy fora do ar)
  }
  return new ErroApi(r.status, "erro_inesperado", MENSAGEM_PADRAO, requestId);
}

type Metodo = "GET" | "POST" | "PUT" | "PATCH" | "DELETE";

export async function api<T>(metodo: Metodo, caminho: string, corpo?: unknown, extras?: Record<string, string>): Promise<T> {
  const headers: Record<string, string> = { ...extras, Accept: "application/json" };
  if (metodo !== "GET") headers["X-Requested-With"] = "sysordem";
  if (corpo !== undefined) headers["Content-Type"] = "application/json";
  let r: Response;
  try {
    r = await fetch(`/api/v1${caminho}`, {
      method: metodo,
      headers,
      body: corpo === undefined ? undefined : JSON.stringify(corpo),
      credentials: "same-origin",
      cache: "no-store",
    });
  } catch {
    throw new ErroApi(0, "sem_conexao", "Sem conexão com a internet. Confira e tente de novo.", null);
  }
  if (!r.ok) throw await lerErro(r);
  if (r.status === 204) return undefined as T;
  return (await r.json()) as T;
}

/** Mensagem para a pessoa: a da API, ou uma padrão. */
export function mensagemDe(e: unknown): string {
  return e instanceof ErroApi ? e.message : MENSAGEM_PADRAO;
}

export type Dashboard = Esquemas["DashboardOut"];
export type PeriodoDashboard = Dashboard["periodo"];

/** Envia um arquivo como corpo da requisição (ex.: logo da marca), com a proteção contra CSRF. */
export async function enviarArquivo<T>(caminho: string, arquivo: Blob): Promise<T> {
  let r: Response;
  try {
    r = await fetch(`/api/v1${caminho}`, {
      method: "POST",
      headers: {
        Accept: "application/json",
        "Content-Type": arquivo.type || "application/octet-stream",
        "X-Requested-With": "sysordem",
      },
      body: arquivo,
      credentials: "same-origin",
      cache: "no-store",
    });
  } catch {
    throw new ErroApi(0, "sem_conexao", "Sem conexão com a internet. Confira e tente de novo.", null);
  }
  if (!r.ok) throw await lerErro(r);
  return (await r.json()) as T;
}
