"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { type FormEvent, useCallback, useEffect, useState } from "react";

import { Erro } from "@/components/Acesso";
import { usePode } from "@/components/Sessao";
import { api, mensagemDe } from "@/lib/api";
import { nomeSituacaoRomaneio, type ResumoRomaneio, type Romaneio } from "@/lib/expedicao";
import { formatarDataHora } from "@/lib/formato";

/** ECO-EXP-03. Romaneios de saída: abertos e os mais recentes, e criar um novo para um entregador. */
export default function Romaneios() {
  const router = useRouter();
  const pode = usePode("pedidos.expedir");
  const [lista, setLista] = useState<ResumoRomaneio[] | null>(null);
  const [erro, setErro] = useState<string | null>(null);
  const [quem, setQuem] = useState("");
  const [nota, setNota] = useState("");
  const [erroNovo, setErroNovo] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);

  const carregar = useCallback(async () => {
    setErro(null);
    try {
      setLista(await api<ResumoRomaneio[]>("GET", "/fulfillment/manifests"));
    } catch (e) {
      setErro(mensagemDe(e));
    }
  }, []);

  useEffect(() => { if (pode) void carregar(); }, [carregar, pode]);

  async function criar(e: FormEvent) {
    e.preventDefault();
    const nome = quem.trim();
    if (nome.length < 2) {
      setErroNovo("Escreva quem leva os volumes (pelo menos 2 letras).");
      return;
    }
    setOcupado(true);
    setErroNovo(null);
    try {
      const r = await api<Romaneio>("POST", "/fulfillment/manifests", { carrier: nome, note: nota.trim() || null });
      router.push(`/app/expedicao/romaneios/${r.id}`);
    } catch (err) {
      setErroNovo(mensagemDe(err));
      setOcupado(false);
    }
  }

  const voltar = <Link href="/app/expedicao">← Expedição</Link>;
  if (!pode) {
    return (
      <section className="pagina">
        {voltar}
        <div className="cartao"><p>Seu acesso não inclui a expedição.</p></div>
      </section>
    );
  }

  return (
    <section className="pagina">
      {voltar}
      <h1 className="titulo-pagina">Romaneios de saída</h1>
      <p className="small muted">
        Um romaneio é a lista dos volumes que saem com um entregador ou uma transportadora. Leia a etiqueta de cada volume
        antes de entregar: o pedido só sai com todos os volumes.
      </p>
      <form className="cartao form" onSubmit={(e) => void criar(e)}>
        <h2 className="subtitulo">Novo romaneio</h2>
        <div className="campo">
          <label htmlFor="quem">Quem leva</label>
          <input id="quem" value={quem} onChange={(e) => { setQuem(e.target.value); setErroNovo(null); }} maxLength={60} placeholder="Ex.: Motoboy João, Correios agência Centro" />
        </div>
        <div className="campo">
          <label htmlFor="nota">Observação (opcional)</label>
          <input id="nota" value={nota} onChange={(e) => setNota(e.target.value)} maxLength={200} />
        </div>
        <Erro texto={erroNovo} />
        <button type="submit" className="botao primario" disabled={ocupado}>Criar e ler volumes</button>
      </form>

      <h2 className="subtitulo">Recentes</h2>
      <Erro texto={erro} />
      {erro && <button type="button" className="botao" onClick={() => void carregar()}>Tentar de novo</button>}
      {lista === null ? (
        !erro && <p className="muted">Carregando…</p>
      ) : lista.length === 0 ? (
        <div className="cartao"><p>Nenhum romaneio ainda.</p></div>
      ) : (
        <ul className="lista">
          {lista.map((r) => (
            <li key={r.id}>
              <Link className="item-pedido cartao" href={`/app/expedicao/romaneios/${r.id}`}>
                <span className="item-pedido__titulo">
                  {r.carrier}
                  <span className={`etiqueta ${r.status === "aberto" ? "etiqueta--alerta" : r.status === "despachado" ? "etiqueta--ok" : "etiqueta--apagado"}`}>
                    {nomeSituacaoRomaneio(r.status)}
                  </span>
                </span>
                <span className="item-pedido__info small muted">
                  {r.orders_count} {r.orders_count === 1 ? "pedido" : "pedidos"} · {r.packages_count}{" "}
                  {r.packages_count === 1 ? "volume" : "volumes"} · {formatarDataHora(r.dispatched_at ?? r.created_at)}
                </span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
