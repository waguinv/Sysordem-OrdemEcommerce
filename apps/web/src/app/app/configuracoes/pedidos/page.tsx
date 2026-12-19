"use client";

import Link from "next/link";
import { type FormEvent, useCallback, useEffect, useState } from "react";

import { Erro } from "@/components/Acesso";
import { usePode } from "@/components/Sessao";
import { api, mensagemDe } from "@/lib/api";
import { type ConfigPedidos, opcoesPrazo, percentualParaApi, textoMinutos } from "@/lib/configuracoes";
import type { ConfigExpedicao } from "@/lib/expedicao";

/** ECO-CFG-06. Prazo para pagar (loja e balcão), desconto máximo da equipe e leitura obrigatória na expedição. */
export default function ConfigPedidosPagina() {
  const podeEditar = usePode("empresa.editar");
  const [cfg, setCfg] = useState<ConfigPedidos | null>(null);
  const [online, setOnline] = useState(30);
  const [manual, setManual] = useState(1440);
  const [desconto, setDesconto] = useState("");
  const [erro, setErro] = useState<string | null>(null);
  const [aviso, setAviso] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);

  const aplicar = (c: ConfigPedidos) => {
    setCfg(c);
    setOnline(c.pending_minutes_online);
    setManual(c.pending_minutes_manual);
    setDesconto(String(Number(c.team_discount_limit)).replace(".", ","));
  };

  const carregar = useCallback(async () => {
    try {
      aplicar(await api<ConfigPedidos>("GET", "/order-settings"));
    } catch (e) {
      setErro(mensagemDe(e));
    }
  }, []);

  useEffect(() => { void carregar(); }, [carregar]);

  async function salvar(e: FormEvent) {
    e.preventDefault();
    if (!cfg) return;
    setAviso(null);
    const d = percentualParaApi(desconto);
    if (d === null) {
      setErro("Desconto da equipe: de 0 a 100%.");
      return;
    }
    const corpo: Record<string, unknown> = {};
    if (online !== cfg.pending_minutes_online) corpo.pending_minutes_online = online;
    if (manual !== cfg.pending_minutes_manual) corpo.pending_minutes_manual = manual;
    if (Number(d) !== Number(cfg.team_discount_limit)) corpo.team_discount_limit = d;
    if (!Object.keys(corpo).length) {
      setAviso("Nada mudou.");
      return;
    }
    setErro(null);
    setOcupado(true);
    try {
      aplicar(await api<ConfigPedidos>("PATCH", "/order-settings", corpo));
      setAviso("Salvo. Vale para os próximos pedidos.");
    } catch (x) {
      setErro(mensagemDe(x));
    } finally {
      setOcupado(false);
    }
  }

  return (
    <section className="pagina">
      <Link className="voltar" href="/app/configuracoes">← Configurações</Link>
      <h1 className="titulo-pagina">Pedidos</h1>
      {aviso && <p className="aviso ok" role="status">{aviso}</p>}
      {cfg === null ? (
        erro ? <Erro texto={erro} /> : <p className="muted">Carregando…</p>
      ) : (
        <form className="form" onSubmit={(e) => void salvar(e)}>
          <p className="small muted">
            Enquanto o pedido espera o pagamento, as peças ficam reservadas e não podem ser vendidas para outra pessoa. Passado o prazo sem
            pagamento, o pedido é cancelado e as peças voltam para o estoque.
          </p>
          <div className="campo">
            <label htmlFor="online">Prazo para pagar na loja virtual</label>
            <select id="online" value={online} onChange={(e) => setOnline(Number(e.target.value))} disabled={!podeEditar}>
              {opcoesPrazo(cfg.pending_minutes_online).map((m) => <option key={m} value={m}>{textoMinutos(m)}</option>)}
            </select>
          </div>
          <div className="campo">
            <label htmlFor="manual">Prazo para pagar no balcão e no WhatsApp</label>
            <select id="manual" value={manual} onChange={(e) => setManual(Number(e.target.value))} disabled={!podeEditar}>
              {opcoesPrazo(cfg.pending_minutes_manual).map((m) => <option key={m} value={m}>{textoMinutos(m)}</option>)}
            </select>
          </div>
          <div className="campo">
            <label htmlFor="desconto">Desconto máximo que a equipe dá sozinha (%)</label>
            <input id="desconto" inputMode="decimal" value={desconto} onChange={(e) => setDesconto(e.target.value)} disabled={!podeEditar} />
            <p className="small muted">Acima disso, só o dono ou um administrador.</p>
          </div>
          {podeEditar ? (
            <div className="rodape-form">
              <Erro texto={erro} />
              <button type="submit" className="botao primario" disabled={ocupado}>{ocupado ? "Salvando…" : "Salvar"}</button>
            </div>
          ) : (
            <p className="small muted">Só o dono ou um administrador muda estas regras.</p>
          )}
        </form>
      )}
      <LeituraObrigatoria podeEditar={podeEditar} />
    </section>
  );
}

/** Expedição: exigir a leitura do código de cada peça (padrão) ou deixar confirmar o item sem ler. */
function LeituraObrigatoria({ podeEditar }: { podeEditar: boolean }) {
  const podeVer = usePode("pedidos.expedir");
  const [cfg, setCfg] = useState<ConfigExpedicao | null>(null);
  const [erro, setErro] = useState<string | null>(null);
  const [aviso, setAviso] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);

  useEffect(() => {
    if (!podeVer) return;
    api<ConfigExpedicao>("GET", "/fulfillment-settings").then(setCfg, (e: unknown) => setErro(mensagemDe(e)));
  }, [podeVer]);

  async function mudar(exigir: boolean) {
    setOcupado(true);
    setErro(null);
    setAviso(null);
    try {
      setCfg(await api<ConfigExpedicao>("PATCH", "/fulfillment-settings", { scan_required: exigir }));
      setAviso(exigir ? "Leitura obrigatória ligada." : "Agora a equipe pode confirmar a peça sem ler o código.");
    } catch (e) {
      setErro(mensagemDe(e));
    } finally {
      setOcupado(false);
    }
  }

  if (!podeVer) return null;
  return (
    <div className="cartao bloco-config">
      <h2 className="subtitulo">Expedição</h2>
      {cfg === null ? (
        erro ? <Erro texto={erro} /> : <p className="muted">Carregando…</p>
      ) : (
        <>
          <label className="caixa">
            <input type="checkbox" checked={cfg.scan_required} disabled={!podeEditar || ocupado} onChange={(e) => void mudar(e.target.checked)} />
            Exigir a leitura do código de cada peça na separação e na conferência
          </label>
          <p className="small muted">
            Com a leitura, a peça errada é barrada na hora. Desligada, a equipe pode confirmar o item sem ler, e isso fica registrado.
          </p>
          {!podeEditar && <p className="small muted">Só o dono ou um administrador muda esta regra.</p>}
          <Erro texto={erro} />
          {aviso && <p className="aviso ok" role="status">{aviso}</p>}
        </>
      )}
    </div>
  );
}
