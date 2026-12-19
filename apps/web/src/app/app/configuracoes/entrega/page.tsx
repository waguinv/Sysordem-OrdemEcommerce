"use client";

import Link from "next/link";
import { type FormEvent, type ReactNode, useCallback, useEffect, useState } from "react";

import { Erro } from "@/components/Acesso";
import { usePode } from "@/components/Sessao";
import { api, ErroApi, mensagemDe } from "@/lib/api";
import { formatarCep } from "@/lib/cadastros";
import {
  type ContaFrete,
  type Entrega,
  entregaParaForm,
  type Faixa,
  faixaParaForm,
  faixaVazia,
  type FormEntrega,
  type FormFaixa,
  formParaEntrega,
  formParaFaixa,
  prazoDias,
  type ServicoTransportadora,
} from "@/lib/configuracoes";
import { moeda } from "@/lib/painel";

/** ECO-CFG-05. Formas de entrega: retirada, entrega própria por faixa de CEP, transportadora e frete grátis. */
export default function ConfigEntrega() {
  const podeEditar = usePode("empresa.editar");
  const [form, setForm] = useState<FormEntrega | null>(null);
  const [conta, setConta] = useState<ContaFrete | null>(null);
  const [servicos, setServicos] = useState<ServicoTransportadora[] | null>(null);
  const [erroServicos, setErroServicos] = useState<string | null>(null);
  const [erro, setErro] = useState<string | null>(null);
  const [erroSalvar, setErroSalvar] = useState<string | null>(null);
  const [aviso, setAviso] = useState<string | null>(null);
  const [salvando, setSalvando] = useState(false);

  const carregar = useCallback(async () => {
    setErro(null);
    try {
      const [e, c] = await Promise.all([api<Entrega>("GET", "/delivery-settings"), api<ContaFrete>("GET", "/shipping/account")]);
      setForm(entregaParaForm(e));
      setConta(c);
      if (c.status === "conectada") {
        try {
          setServicos((await api<{ services: ServicoTransportadora[] }>("GET", "/delivery-settings/carrier-services")).services);
        } catch (x) {
          setErroServicos(mensagemDe(x));
        }
      }
    } catch (e) {
      setErro(mensagemDe(e));
    }
  }, []);

  useEffect(() => { void carregar(); }, [carregar]);

  if (!form) {
    return (
      <section className="pagina">
        <Link className="voltar" href="/app/configuracoes">← Configurações</Link>
        <h1 className="titulo-pagina">Formas de entrega</h1>
        {erro ? <Erro texto={erro} /> : <p className="muted">Carregando…</p>}
      </section>
    );
  }

  const muda = <K extends keyof FormEntrega>(k: K, v: FormEntrega[K]) => {
    setAviso(null);
    setErroSalvar(null);
    setForm((f) => (f ? { ...f, [k]: v } : f));
  };

  async function salvar(e: FormEvent) {
    e.preventDefault();
    if (!form) return;
    const r = formParaEntrega(form);
    if ("problema" in r) {
      setErroSalvar(r.problema);
      return;
    }
    setErroSalvar(null);
    setSalvando(true);
    try {
      setForm(entregaParaForm(await api<Entrega>("PUT", "/delivery-settings", r.corpo)));
      setAviso("Formas de entrega salvas. A loja já mostra as opções novas.");
    } catch (x) {
      setErroSalvar(mensagemDe(x));
    } finally {
      setSalvando(false);
    }
  }

  const transportadoraPronta = conta?.status === "conectada";

  return (
    <section className="pagina">
      <Link className="voltar" href="/app/configuracoes">← Configurações</Link>
      <h1 className="titulo-pagina">Formas de entrega</h1>
      {aviso && <p className="aviso ok" role="status">{aviso}</p>}
      <form className="form" onSubmit={(e) => void salvar(e)}>
        <fieldset className="form" disabled={!podeEditar}>
          <Bloco titulo="Retirada na loja" ligado={form.retirada} onLigar={(v) => muda("retirada", v)}>
            <div className="campo">
              <label htmlFor="ret-instr">Endereço e horário para retirar</label>
              <textarea id="ret-instr" value={form.retiradaInstrucoes} onChange={(e) => muda("retiradaInstrucoes", e.target.value)} maxLength={300} placeholder="Ex.: Rua das Flores, 120. Seg a sex, 9h às 18h." />
            </div>
            <div className="campo">
              <label htmlFor="ret-dias">Fica pronto em quantos dias</label>
              <input id="ret-dias" inputMode="numeric" value={form.retiradaDias} onChange={(e) => muda("retiradaDias", e.target.value)} placeholder="0 = no mesmo dia" />
            </div>
          </Bloco>

          <Bloco titulo="Entrega própria (motoboy, carro)" ligado={form.propria} onLigar={(v) => muda("propria", v)}>
            <p className="small muted">Vale só para os CEPs das faixas abaixo, com a taxa e o prazo de cada faixa.</p>
          </Bloco>

          <Bloco titulo="Transportadora (Correios e outras)" ligado={form.transportadora} onLigar={(v) => muda("transportadora", v)}>
            {!transportadoraPronta && (
              <p className="aviso alerta small">
                Conecte o Melhor Envio para mostrar o frete das transportadoras. <Link href="/app/configuracoes/frete">Ir para Frete</Link>
              </p>
            )}
            {servicos && servicos.length > 0 && (
              <fieldset className="campo">
                <legend className="rotulo">Serviços que aparecem na loja (nenhum marcado = todos)</legend>
                {servicos.map((s) => (
                  <label key={s.service_id} className="caixa">
                    <input
                      type="checkbox"
                      checked={form.servicos.includes(s.service_id)}
                      onChange={(e) => muda("servicos", e.target.checked ? [...form.servicos, s.service_id] : form.servicos.filter((x) => x !== s.service_id))}
                    />
                    {s.company ? `${s.company} · ${s.service}` : s.service}
                  </label>
                ))}
              </fieldset>
            )}
            <Erro texto={erroServicos} />
            <div className="form__duas">
              <div className="campo">
                <label htmlFor="car-dias">Dias a mais para postar</label>
                <input id="car-dias" inputMode="numeric" value={form.diasExtra} onChange={(e) => muda("diasExtra", e.target.value)} />
              </div>
              <div className="campo">
                <label htmlFor="car-taxa">Acréscimo por envio (R$)</label>
                <input id="car-taxa" inputMode="decimal" value={form.taxaExtra} onChange={(e) => muda("taxaExtra", e.target.value)} placeholder="0,00" />
              </div>
            </div>
          </Bloco>

          <Bloco titulo="Pacote padrão" ligado={form.pacote} onLigar={(v) => muda("pacote", v)}>
            <p className="small muted">Peso e medidas de um pacote comum seu, usados para calcular o frete da transportadora.</p>
            <div className="form__duas">
              <div className="campo">
                <label htmlFor="pac-peso">Peso (gramas)</label>
                <input id="pac-peso" inputMode="numeric" value={form.peso} onChange={(e) => muda("peso", e.target.value)} placeholder="300" />
              </div>
              <div className="campo">
                <label htmlFor="pac-alt">Altura (cm)</label>
                <input id="pac-alt" inputMode="numeric" value={form.altura} onChange={(e) => muda("altura", e.target.value)} placeholder="4" />
              </div>
              <div className="campo">
                <label htmlFor="pac-lar">Largura (cm)</label>
                <input id="pac-lar" inputMode="numeric" value={form.largura} onChange={(e) => muda("largura", e.target.value)} placeholder="20" />
              </div>
              <div className="campo">
                <label htmlFor="pac-com">Comprimento (cm)</label>
                <input id="pac-com" inputMode="numeric" value={form.comprimento} onChange={(e) => muda("comprimento", e.target.value)} placeholder="30" />
              </div>
            </div>
          </Bloco>

          <Bloco titulo="Frete grátis" ligado={form.freteGratis} onLigar={(v) => muda("freteGratis", v)}>
            <div className="campo">
              <label htmlFor="fg-min">A partir de (R$ em produtos)</label>
              <input id="fg-min" inputMode="decimal" value={form.freteMinimo} onChange={(e) => muda("freteMinimo", e.target.value)} placeholder="199,90" />
            </div>
            <label className="caixa">
              <input type="checkbox" checked={form.gratisPropria} onChange={(e) => muda("gratisPropria", e.target.checked)} />
              Na entrega própria (a taxa da faixa vira zero)
            </label>
            <label className="caixa">
              <input type="checkbox" checked={form.gratisTransportadora} onChange={(e) => muda("gratisTransportadora", e.target.checked)} />
              Na transportadora (só a opção mais barata vira zero)
            </label>
          </Bloco>
        </fieldset>

        {podeEditar ? (
          <div className="rodape-form">
            <Erro texto={erroSalvar} />
            <button type="submit" className="botao primario" disabled={salvando}>{salvando ? "Salvando…" : "Salvar formas de entrega"}</button>
          </div>
        ) : (
          <p className="small muted">Só o dono ou um administrador muda as formas de entrega.</p>
        )}
      </form>

      <Faixas podeEditar={podeEditar} />
    </section>
  );
}

function Bloco({ titulo, ligado, onLigar, children }: { titulo: string; ligado: boolean; onLigar: (v: boolean) => void; children: ReactNode }) {
  return (
    <div className="cartao ficha bloco-config">
      <label className="caixa bloco-config__titulo">
        <input type="checkbox" checked={ligado} onChange={(e) => onLigar(e.target.checked)} />
        <strong>{titulo}</strong>
      </label>
      {ligado && children}
    </div>
  );
}

function Faixas({ podeEditar }: { podeEditar: boolean }) {
  const [faixas, setFaixas] = useState<Faixa[] | null>(null);
  const [erro, setErro] = useState<string | null>(null);
  /** id da faixa em edição, "nova" ou null */
  const [editando, setEditando] = useState<string | null>(null);

  const carregar = useCallback(async () => {
    setErro(null);
    try {
      setFaixas(await api<Faixa[]>("GET", "/delivery-zones"));
    } catch (e) {
      setErro(mensagemDe(e));
    }
  }, []);

  useEffect(() => { void carregar(); }, [carregar]);

  return (
    <div className="form">
      <h2 className="subtitulo">Faixas de CEP da entrega própria</h2>
      <Erro texto={erro} />
      {faixas === null ? (
        !erro && <p className="muted">Carregando…</p>
      ) : faixas.length === 0 && editando !== "nova" ? (
        <p className="small muted">Nenhuma faixa ainda. Cadastre os bairros ou regiões que você entrega, com a taxa de cada um.</p>
      ) : (
        <ul className="lista">
          {faixas.map((z) =>
            editando === z.id ? (
              <li key={z.id}>
                <EditorFaixa faixa={z} onFim={(mudou) => { setEditando(null); if (mudou) void carregar(); }} />
              </li>
            ) : (
              <li key={z.id} className="cartao item-cadastro">
                <span className="item-cadastro__titulo">
                  {z.name}
                  {!z.active && <span className="etiqueta etiqueta--apagado">Pausada</span>}
                </span>
                <span className="small muted">
                  CEP {formatarCep(z.zip_start)} a {formatarCep(z.zip_end)} · {Number(z.fee) ? moeda(z.fee) : "grátis"} · {prazoDias(z.days_min, z.days_max)}
                </span>
                {podeEditar && editando === null && (
                  <button type="button" className="link-botao" onClick={() => setEditando(z.id)}>Editar</button>
                )}
              </li>
            ),
          )}
        </ul>
      )}
      {editando === "nova" && <EditorFaixa onFim={(mudou) => { setEditando(null); if (mudou) void carregar(); }} />}
      {podeEditar && editando === null && (
        <button type="button" className="botao" onClick={() => setEditando("nova")}>Adicionar faixa</button>
      )}
    </div>
  );
}

function EditorFaixa({ faixa, onFim }: { faixa?: Faixa; onFim: (mudou: boolean) => void }) {
  const [f, setF] = useState<FormFaixa>(faixa ? faixaParaForm(faixa) : faixaVazia());
  const [erro, setErro] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);
  const [apagar, setApagar] = useState(false);
  const muda = <K extends keyof FormFaixa>(k: K, v: FormFaixa[K]) => {
    setErro(null);
    setF((x) => ({ ...x, [k]: v }));
  };

  async function salvar(e: FormEvent) {
    e.preventDefault();
    e.stopPropagation();
    const r = formParaFaixa(f);
    if ("problema" in r) {
      setErro(r.problema);
      return;
    }
    setErro(null);
    setOcupado(true);
    try {
      if (faixa) await api("PUT", `/delivery-zones/${encodeURIComponent(faixa.id)}`, r.corpo);
      else await api("POST", "/delivery-zones", r.corpo);
      onFim(true);
    } catch (x) {
      if (x instanceof ErroApi && x.code === "faixa_sobreposta") {
        const d = x.details as { name?: string } | null;
        setErro(d?.name ? `Esses CEPs já estão na faixa "${d.name}". Ajuste o intervalo.` : x.message);
      } else setErro(mensagemDe(x));
      setOcupado(false);
    }
  }

  async function excluir() {
    if (!faixa) return;
    setOcupado(true);
    try {
      await api("DELETE", `/delivery-zones/${encodeURIComponent(faixa.id)}`);
      onFim(true);
    } catch (x) {
      setErro(mensagemDe(x));
      setOcupado(false);
    }
  }

  return (
    <form className="form cartao ficha" onSubmit={(e) => void salvar(e)}>
      <div className="campo">
        <label htmlFor="fx-nome">Nome da faixa</label>
        <input id="fx-nome" value={f.nome} onChange={(e) => muda("nome", e.target.value)} maxLength={60} placeholder="Ex.: Centro" autoComplete="off" />
      </div>
      <div className="form__duas">
        <div className="campo">
          <label htmlFor="fx-ini">CEP inicial</label>
          <input id="fx-ini" inputMode="numeric" value={f.cepInicio} onChange={(e) => muda("cepInicio", e.target.value)} placeholder="01000-000" maxLength={9} />
        </div>
        <div className="campo">
          <label htmlFor="fx-fim">CEP final</label>
          <input id="fx-fim" inputMode="numeric" value={f.cepFim} onChange={(e) => muda("cepFim", e.target.value)} placeholder="01099-999" maxLength={9} />
        </div>
        <div className="campo">
          <label htmlFor="fx-taxa">Taxa (R$)</label>
          <input id="fx-taxa" inputMode="decimal" value={f.taxa} onChange={(e) => muda("taxa", e.target.value)} placeholder="8,00" />
        </div>
        <div className="campo">
          <label htmlFor="fx-prazo">Prazo (dias)</label>
          <div className="acoes-linha prazo-faixa">
            <input id="fx-prazo" aria-label="Prazo mínimo" inputMode="numeric" value={f.diasMin} onChange={(e) => muda("diasMin", e.target.value)} />
            <span>a</span>
            <input aria-label="Prazo máximo" inputMode="numeric" value={f.diasMax} onChange={(e) => muda("diasMax", e.target.value)} />
          </div>
        </div>
      </div>
      <label className="caixa">
        <input type="checkbox" checked={f.ativa} onChange={(e) => muda("ativa", e.target.checked)} />
        Faixa ativa (desmarque para pausar sem apagar)
      </label>
      <Erro texto={erro} />
      <div className="acoes-linha">
        <button type="submit" className="botao primario" disabled={ocupado}>{faixa ? "Salvar faixa" : "Adicionar faixa"}</button>
        <button type="button" className="botao" disabled={ocupado} onClick={() => onFim(false)}>Cancelar</button>
      </div>
      {faixa &&
        (apagar ? (
          <div className="acoes-linha">
            <button type="button" className="botao botao--perigo" disabled={ocupado} onClick={() => void excluir()}>Confirmar: apagar faixa</button>
            <button type="button" className="botao" onClick={() => setApagar(false)}>Não apagar</button>
          </div>
        ) : (
          <button type="button" className="link-botao" onClick={() => setApagar(true)}>Apagar esta faixa</button>
        ))}
    </form>
  );
}
