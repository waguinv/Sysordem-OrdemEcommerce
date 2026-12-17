const DATA = new Intl.DateTimeFormat("pt-BR", { timeZone: "America/Sao_Paulo", dateStyle: "short" });

/** "2026-12-15" ou data e hora ISO → "15/12/2026". Datas puras não mudam de dia pelo fuso. */
export function formatarData(iso: string): string {
  const pura = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso);
  if (pura) return `${pura[3]}/${pura[2]}/${pura[1]}`;
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : DATA.format(d);
}

/** Lê o `#token=` do endereço (o token fica no fragmento e não vai para servidores nem logs). */
export function tokenDoFragmento(hash: string): string | null {
  const t = new URLSearchParams(hash.replace(/^#/, "")).get("token");
  return t && t.length >= 20 ? t : null;
}

/** Nome da empresa → endereço da loja sugerido ("Ateliê da Ana" → "atelie-da-ana"). */
export function sugerirEndereco(nome: string): string {
  return nome
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 40)
    .replace(/-+$/g, "");
}

const DATA_HORA = new Intl.DateTimeFormat("pt-BR", { timeZone: "America/Sao_Paulo", dateStyle: "short", timeStyle: "short" });

/** Data e hora no horário de Brasília: "17/12/2026, 13:16". */
export function formatarDataHora(iso: string): string {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : DATA_HORA.format(d);
}
