"use client";

import Link from "next/link";
import { type ChangeEvent, type CSSProperties, useCallback, useEffect, useRef, useState } from "react";

import { Erro } from "@/components/Acesso";
import { usePode } from "@/components/Sessao";
import { api, enviarArquivo, type Esquemas, mensagemDe } from "@/lib/api";
import { CANTOS, type ConfigMarca, descreverAjuste, FONTES, IMAGENS, normalizarHex, type TipoImagem, urlImagem } from "@/lib/marca";

type Marca = Esquemas["BrandOut"];
type Tokens = Esquemas["BrandTokens"];
type Versao = Esquemas["BrandVersionSummary"];
type Imagem = Esquemas["BrandAssetOut"];
type Paleta = Esquemas["Palette"];

type CampoCor = "color_primary" | "color_secondary" | "color_background";
const CORES: { campo: CampoCor; nome: string; dica: string }[] = [
  { campo: "color_primary", nome: "Cor principal", dica: "Botões e destaques." },
  { campo: "color_secondary", nome: "Cor de apoio", dica: "Selos e detalhes." },
  { campo: "color_background", nome: "Fundo", dica: "Fundo das páginas. Branco combina com quase tudo." },
];

const dataHora = (iso: string) =>
  new Date(iso).toLocaleString("pt-BR", { day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit" });

/** Prévia da loja com os tokens calculados pelo backend (as mesmas cores que vão ao ar). */
function Previa({ t }: { t: Tokens }) {
  const estilo = {
    "--m-fundo": t.background,
    "--m-superficie": t.surface,
    "--m-texto": t.text,
    "--m-texto-2": t.text_muted,
    "--m-principal": t.primary,
    "--m-sobre-principal": t.on_primary,
    "--m-suave": t.primary_soft,
    "--m-apoio": t.secondary,
    "--m-sobre-apoio": t.on_secondary,
    "--m-link": t.link,
    "--m-foco": t.focus,
    "--m-raio": `${t.radius_px}px`,
  } as CSSProperties;
  return (
    <figure className="previa-marca" style={estilo} aria-label="Prévia da loja com a marca do rascunho">
      <div className="previa-marca__topo">
        {t.logo_light_url ? (
          // eslint-disable-next-line @next/next/no-img-element
          <img src={t.logo_light_url} alt={`Logo de ${t.display_name}`} className="previa-marca__logo" />
        ) : (
          <strong>{t.display_name}</strong>
        )}
        <span className="previa-marca__sacola" aria-hidden="true">Sacola · 2</span>
      </div>
      {t.slogan && <p className="previa-marca__slogan">{t.slogan}</p>}
      <div className="previa-marca__produto">
        <div className="previa-marca__foto" aria-hidden="true" />
        <div className="previa-marca__info">
          <span className="previa-marca__selo">Novidade</span>
          <b>Vestido Midi Linho</b>
          <span className="previa-marca__preco">R$ 159,90</span>
          <button type="button" className="previa-marca__botao" tabIndex={-1}>Adicionar à sacola</button>
          <span className="previa-marca__link">Ver tabela de medidas</span>
        </div>
      </div>
      <p className="previa-marca__status">
        <span style={{ color: t.success }}>● Em estoque</span>
        <span style={{ color: t.sold_out }}>● Esgotado</span>
      </p>
      <figcaption>Prévia. As cores de estoque e erro são fixas e não mudam com a marca.</figcaption>
    </figure>
  );
}

/** ECO-MAR-01. Marca da loja: rascunho com prévia, publicação e volta a versões anteriores (spec 20). */
export default function MarcaDaLoja() {
  const podeEditar = usePode("marca.editar");
  const [marca, setMarca] = useState<Marca | null>(null);
  const [config, setConfig] = useState<ConfigMarca | null>(null);
  const [textoCor, setTextoCor] = useState<Record<CampoCor, string>>({ color_primary: "", color_secondary: "", color_background: "" });
  const [versoes, setVersoes] = useState<Versao[]>([]);
  const [paletas, setPaletas] = useState<Paleta[]>([]);
  const [salvo, setSalvo] = useState<"salvo" | "salvando" | "pendente">("salvo");
  const [enviando, setEnviando] = useState<TipoImagem | null>(null);
  const [publicando, setPublicando] = useState(false);
  const [aviso, setAviso] = useState<string | null>(null);
  const [erro, setErro] = useState<string | null>(null);
  const sequencia = useRef(0);
  const temporizador = useRef<ReturnType<typeof setTimeout> | null>(null);

  const aplicarMarca = useCallback((m: Marca) => {
    setMarca(m);
    setConfig(m.draft);
    setTextoCor({ color_primary: m.draft.color_primary, color_secondary: m.draft.color_secondary, color_background: m.draft.color_background ?? "#ffffff" });
  }, []);

  const carregar = useCallback(async () => {
    setErro(null);
    try {
      const [m, v] = await Promise.all([api<Marca>("GET", "/brand"), api<Versao[]>("GET", "/brand/versions")]);
      aplicarMarca(m);
      setVersoes(v);
    } catch (e) {
      setErro(mensagemDe(e));
    }
  }, [aplicarMarca]);

  useEffect(() => {
    if (podeEditar) void carregar();
  }, [podeEditar, carregar]);

  useEffect(() => () => { if (temporizador.current) clearTimeout(temporizador.current); }, []);

  /** Salva o rascunho pouco depois da última mudança; respostas atrasadas são ignoradas. */
  function mudar(nova: ConfigMarca) {
    setConfig(nova);
    setAviso(null);
    setSalvo("pendente");
    if (temporizador.current) clearTimeout(temporizador.current);
    if (!nova.display_name.trim()) return;
    temporizador.current = setTimeout(async () => {
      const minha = ++sequencia.current;
      setSalvo("salvando");
      try {
        const m = await api<Marca>("PUT", "/brand/draft", { ...nova, display_name: nova.display_name.trim(), slogan: nova.slogan?.trim() || null });
        if (minha !== sequencia.current) return;
        setMarca(m);
        setSalvo("salvo");
        setErro(null);
      } catch (e) {
        if (minha !== sequencia.current) return;
        setSalvo("pendente");
        setErro(mensagemDe(e));
      }
    }, 600);
  }

  function mudarCor(campo: CampoCor, valor: string) {
    setTextoCor((t) => ({ ...t, [campo]: valor }));
    const hex = normalizarHex(valor);
    if (hex && config) mudar({ ...config, [campo]: hex });
  }

  async function enviarImagem(tipo: TipoImagem, campo: keyof ConfigMarca, e: ChangeEvent<HTMLInputElement>) {
    const arquivo = e.target.files?.[0];
    e.target.value = "";
    if (!arquivo || !config) return;
    setEnviando(tipo);
    setErro(null);
    try {
      const img = await enviarArquivo<Imagem>(`/brand/assets?kind=${tipo}`, arquivo);
      if (img.suggested_palettes.length) setPaletas(img.suggested_palettes);
      mudar({ ...config, [campo]: img.id });
    } catch (err) {
      setErro(mensagemDe(err));
    } finally {
      setEnviando(null);
    }
  }

  function usarPaleta(p: Paleta) {
    if (!config) return;
    setTextoCor({ color_primary: p.color_primary, color_secondary: p.color_secondary, color_background: p.color_background });
    mudar({ ...config, color_primary: p.color_primary, color_secondary: p.color_secondary, color_background: p.color_background });
  }

  async function publicar() {
    setPublicando(true);
    setErro(null);
    try {
      const v = await api<Esquemas["BrandVersionOut"]>("POST", "/brand/publish");
      await carregar();
      setAviso(`Marca publicada: versão ${v.version} no ar.`);
    } catch (e) {
      setErro(mensagemDe(e));
    } finally {
      setPublicando(false);
    }
  }

  async function restaurar(versao: number) {
    if (!window.confirm(`Voltar a loja para a versão ${versao}? Ela vira uma nova versão publicada.`)) return;
    setErro(null);
    try {
      const v = await api<Esquemas["BrandVersionOut"]>("POST", `/brand/versions/${versao}/restore`);
      await carregar();
      setAviso(`Versão ${versao} restaurada: agora no ar como versão ${v.version}.`);
    } catch (e) {
      setErro(mensagemDe(e));
    }
  }

  if (!podeEditar) {
    return (
      <section className="pagina">
        <Link href="/app" className="voltar">← Início</Link>
        <h1>Marca da loja</h1>
        <p className="cartao">Só o dono e os administradores mudam a marca da loja. Peça a um deles para ajustar o seu papel.</p>
      </section>
    );
  }

  if (!marca || !config) {
    return (
      <section className="pagina">
        <Link href="/app" className="voltar">← Início</Link>
        <h1>Marca da loja</h1>
        {erro ? (<><Erro texto={erro} /><button type="button" className="botao" onClick={() => void carregar()}>Tentar de novo</button></>) : <p className="muted" role="status">Carregando…</p>}
      </section>
    );
  }

  const imagemDe = (campo: keyof ConfigMarca) => config[campo] as string | null | undefined;
  const pendente = marca.has_unpublished_changes || salvo !== "salvo";

  return (
    <section className="pagina marca">
      <Link href="/app" className="voltar">← Início</Link>
      <div className="pagina__topo">
        <h1>Marca da loja</h1>
      </div>
      <p className="muted">
        Logo, cores, fonte e cantos da sua loja, do recibo e das mensagens. O layout não muda, e o sistema corrige
        sozinho a cor que ficaria difícil de ler.
      </p>

      <div className="marca__estado cartao" role="status">
        <span>
          {marca.published ? <>No ar: <b>versão {marca.published.version}</b>, de {dataHora(marca.published.published_at)}.</> : <>No ar: <b>tema padrão</b>. Nenhuma marca publicada ainda.</>}
        </span>
        <span className={`etiqueta${pendente ? " etiqueta--alerta" : ""}`}>
          {salvo === "salvando" ? "Salvando rascunho…" : salvo === "pendente" ? "Mudança não salva" : marca.has_unpublished_changes ? "Rascunho com mudanças" : "Tudo publicado"}
        </span>
      </div>

      {aviso && <p className="aviso ok" role="status">{aviso}</p>}
      <Erro texto={erro} />

      <div className="marca__grade">
        <div className="marca__previa">
          <Previa t={marca.draft_tokens} />
          <button type="button" className="botao primario" onClick={() => void publicar()} disabled={publicando || salvo !== "salvo" || !marca.has_unpublished_changes}>
            {publicando ? "Publicando…" : "Publicar na loja"}
          </button>
          {!marca.has_unpublished_changes && salvo === "salvo" && <p className="muted marca__dica">Mude algo nesta tela para publicar uma nova versão.</p>}
        </div>

        <div className="form marca__form">
          <fieldset className="cartao grade">
            <legend>Nome</legend>
            <label className="campo">
              <span>Nome da loja</span>
              <input value={config.display_name} maxLength={60} required onChange={(e) => mudar({ ...config, display_name: e.target.value })} />
              {!config.display_name.trim() && <small className="marca__erro">Informe o nome da loja.</small>}
            </label>
            <label className="campo">
              <span>Slogan</span>
              <input value={config.slogan ?? ""} maxLength={120} placeholder="Opcional" onChange={(e) => mudar({ ...config, slogan: e.target.value })} />
            </label>
          </fieldset>

          <fieldset className="cartao grade">
            <legend>Cores</legend>
            {CORES.map((c) => {
              const valida = normalizarHex(textoCor[c.campo]);
              return (
                <div key={c.campo} className="campo">
                  <label htmlFor={`cor-${c.campo}`}>{c.nome}</label>
                  <div className="marca__cor">
                    <input
                      type="color"
                      aria-label={`Escolher ${c.nome.toLowerCase()}`}
                      value={valida ?? config[c.campo] ?? "#ffffff"}
                      onChange={(e) => mudarCor(c.campo, e.target.value)}
                    />
                    <input
                      id={`cor-${c.campo}`}
                      value={textoCor[c.campo]}
                      inputMode="text"
                      autoCapitalize="off"
                      spellCheck={false}
                      maxLength={7}
                      aria-invalid={!valida}
                      onChange={(e) => mudarCor(c.campo, e.target.value)}
                    />
                  </div>
                  <small className={valida ? "muted" : "marca__erro"}>{valida ? c.dica : "Use o formato #1f6feb."}</small>
                </div>
              );
            })}
            {paletas.length > 0 && (
              <div className="marca__paletas">
                <p><b>Cores tiradas do seu logo</b></p>
                <div className="chips">
                  {paletas.map((p) => (
                    <button key={p.name} type="button" onClick={() => usarPaleta(p)}>
                      <span className="amostra" style={{ background: p.color_primary }} />
                      <span className="amostra" style={{ background: p.color_secondary }} />
                      {p.name}
                    </button>
                  ))}
                </div>
              </div>
            )}
            {marca.adjustments.length > 0 && (
              <ul className="marca__ajustes" aria-label="Cores corrigidas automaticamente">
                {marca.adjustments.map((a) => <li key={a.token}>{descreverAjuste(a)}</li>)}
              </ul>
            )}
          </fieldset>

          <fieldset className="cartao grade">
            <legend>Imagens</legend>
            {IMAGENS.map((i) => {
              const id = imagemDe(i.campo);
              return (
                <div key={i.tipo} className="marca__imagem">
                  <div className="marca__miniatura" aria-hidden={!id}>
                    {/* eslint-disable-next-line @next/next/no-img-element */}
                    {id ? <img src={urlImagem(id)} alt={i.nome} /> : <span>sem imagem</span>}
                  </div>
                  <div className="marca__imagem-texto">
                    <b>{i.nome}</b>
                    <small className="muted">{i.dica}</small>
                    <div className="marca__imagem-acoes">
                      <label className="botao marca__enviar">
                        {enviando === i.tipo ? "Enviando…" : id ? "Trocar" : "Enviar"}
                        <input type="file" accept="image/png,image/jpeg,image/webp" className="marca__arquivo" disabled={enviando !== null} onChange={(e) => void enviarImagem(i.tipo, i.campo, e)} />
                      </label>
                      {id && (
                        <button type="button" className="link-botao" onClick={() => mudar({ ...config, [i.campo]: null })}>Remover</button>
                      )}
                    </div>
                  </div>
                </div>
              );
            })}
          </fieldset>

          <fieldset className="cartao grade">
            <legend>Estilo</legend>
            <label className="campo">
              <span>Fonte</span>
              <select value={config.font_family} onChange={(e) => mudar({ ...config, font_family: e.target.value as ConfigMarca["font_family"] })}>
                {Object.entries(FONTES).map(([v, n]) => <option key={v} value={v}>{n}</option>)}
              </select>
            </label>
            <div className="campo">
              <span id="rotulo-cantos">Cantos</span>
              <div className="chips" role="group" aria-labelledby="rotulo-cantos">
                {Object.entries(CANTOS).map(([v, n]) => (
                  <button key={v} type="button" aria-pressed={config.radius === v} onClick={() => mudar({ ...config, radius: v as ConfigMarca["radius"] })}>{n}</button>
                ))}
              </div>
            </div>
          </fieldset>

          {versoes.length > 0 && (
            <details className="cartao marca__versoes">
              <summary>Versões publicadas ({versoes.length})</summary>
              <ul className="lista">
                {versoes.map((v) => (
                  <li key={v.version} className="marca__versao">
                    <span className="amostra" style={{ background: v.color_primary }} aria-hidden="true" />
                    <span>
                      <b>Versão {v.version}</b>{marca.published?.version === v.version ? " · no ar" : ""}
                      <small className="muted"> {dataHora(v.published_at)}{v.restored_from ? ` · cópia da versão ${v.restored_from}` : ""}</small>
                    </span>
                    {marca.published?.version !== v.version && (
                      <button type="button" className="link-botao" onClick={() => void restaurar(v.version)}>Voltar para esta</button>
                    )}
                  </li>
                ))}
              </ul>
            </details>
          )}
        </div>
      </div>
    </section>
  );
}
