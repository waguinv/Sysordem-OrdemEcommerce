/**
 * Ajudas da tela de marca (BRD-002). A conta de contraste e as cores corrigidas são do backend
 * (spec 20 §5): aqui só validamos o que a pessoa digita e traduzimos os nomes para a tela.
 */
import type { Esquemas } from "./api";

export type ConfigMarca = Esquemas["BrandSettings"];
export type Ajuste = Esquemas["Adjustment"];
export type TipoImagem = Esquemas["BrandAssetOut"]["kind"];

/** "#1F6FEB", "1f6feb" ou "#1f6" → "#1f6feb"; inválido → null. */
export function normalizarHex(entrada: string): string | null {
  let s = entrada.trim().toLowerCase();
  if (s.startsWith("#")) s = s.slice(1);
  if (/^[0-9a-f]{3}$/.test(s)) s = [...s].map((c) => c + c).join("");
  return /^[0-9a-f]{6}$/.test(s) ? `#${s}` : null;
}

export const FONTES: Record<ConfigMarca["font_family"] & string, string> = {
  inter: "Inter (moderna)",
  roboto: "Roboto (neutra)",
  nunito: "Nunito (amigável)",
  montserrat: "Montserrat (marcante)",
  lora: "Lora (clássica, com serifa)",
};

export const CANTOS: Record<ConfigMarca["radius"] & string, string> = {
  reto: "Retos",
  suave: "Suaves",
  arredondado: "Arredondados",
};

const NOME_TOKEN: Record<Ajuste["token"], string> = {
  primary: "cor principal (botões)",
  secondary: "cor de apoio",
  link: "cor dos links",
  focus: "contorno de foco",
  text: "cor do texto",
};

const razao = (n: number) => `${n.toFixed(1).replace(".", ",")}:1`;

/** Frase simples para o aviso de cor corrigida. */
export function descreverAjuste(a: Ajuste): string {
  return `A ${NOME_TOKEN[a.token]} ${a.chosen} tem pouco contraste (${razao(a.ratio_chosen)}; o mínimo é ${razao(a.minimum)}). Na loja vamos usar ${a.used} (${razao(a.ratio_used)}).`;
}

export const IMAGENS: { tipo: TipoImagem; campo: keyof ConfigMarca; nome: string; dica: string }[] = [
  { tipo: "logo_light", campo: "logo_light_id", nome: "Logo para fundo claro", dica: "PNG, JPG ou WebP, até 2 MB." },
  { tipo: "logo_dark", campo: "logo_dark_id", nome: "Logo para fundo escuro", dica: "Opcional. Versão clara do logo." },
  { tipo: "logo_mono", campo: "logo_mono_id", nome: "Logo preto e branco", dica: "Opcional. Para recibo e etiqueta." },
  { tipo: "icon_square", campo: "icon_square_id", nome: "Ícone quadrado", dica: "Mínimo 512 × 512. Ícone do app e da aba." },
];

/** Endereço da imagem pela API (mesma origem, com a sessão). */
export const urlImagem = (id: string) => `/api/v1/brand/assets/${encodeURIComponent(id)}`;
