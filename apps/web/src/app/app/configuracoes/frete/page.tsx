"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { type FormEvent, Suspense, useCallback, useEffect, useState } from "react";

import { Erro } from "@/components/Acesso";
import { Conexao } from "@/components/painel/Conexao";
import { usePode } from "@/components/Sessao";
import { api, mensagemDe } from "@/lib/api";
import { formatarCep } from "@/lib/cadastros";
import { cepParaApi, type ContaFrete, type ProvedorFrete, retornoConexao } from "@/lib/configuracoes";

/** ECO-CFG-04. Frete: conta do Melhor Envio e CEP de origem dos pacotes. */
export default function ConfigFrete() {
  return (
    <Suspense fallback={<p className="muted">Carregando…</p>}>
      <Frete />
    </Suspense>
  );
}

function Frete() {
  const params = useSearchParams();
  const podeConectar = usePode("pagamentos.configurar");
  const podeEditar = usePode("empresa.editar");
  const [conta, setConta] = useState<ContaFrete | null>(null);
  const [provedores, setProvedores] = useState<ProvedorFrete[]>([]);
  const [cep, setCep] = useState("");
  const [cepSalvo, setCepSalvo] = useState<string | null>(null);
  const [erro, setErro] = useState<string | null>(null);
  const [erroCep, setErroCep] = useState<string | null>(null);
  const [aviso, setAviso] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);
  const retorno = retornoConexao(params.get("frete"), params.get("motivo"));

  const carregar = useCallback(async () => {
    setErro(null);
    try {
      const [c, p, s] = await Promise.all([
        api<ContaFrete>("GET", "/shipping/account"),
        api<ProvedorFrete[]>("GET", "/shipping/providers"),
        api<{ origin_zip_code: string | null }>("GET", "/shipping-settings"),
      ]);
      setConta(c);
      setProvedores(p);
      setCepSalvo(s.origin_zip_code);
      setCep(s.origin_zip_code ? formatarCep(s.origin_zip_code) : "");
    } catch (e) {
      setErro(mensagemDe(e));
    }
  }, []);

  useEffect(() => { void carregar(); }, [carregar]);

  async function salvarCep(e: FormEvent) {
    e.preventDefault();
    setAviso(null);
    const c = cepParaApi(cep);
    if (c === null) {
      setErroCep("CEP com 8 números.");
      return;
    }
    if (c === cepSalvo) return;
    setErroCep(null);
    setOcupado(true);
    try {
      const s = await api<{ origin_zip_code: string | null }>("PATCH", "/shipping-settings", { origin_zip_code: c });
      setCepSalvo(s.origin_zip_code);
      setAviso("CEP de origem salvo.");
    } catch (e) {
      setErroCep(mensagemDe(e));
    } finally {
      setOcupado(false);
    }
  }

  return (
    <section className="pagina">
      <Link className="voltar" href="/app/configuracoes">← Configurações</Link>
      <h1 className="titulo-pagina">Frete</h1>
      {retorno && <p className={`aviso ${retorno.ok ? "ok" : "erro"}`} role="status">{retorno.texto}</p>}
      {aviso && <p className="aviso ok" role="status">{aviso}</p>}
      <Erro texto={erro} />
      {conta === null ? (
        !erro && <p className="muted">Carregando…</p>
      ) : (
        <>
          <h2 className="subtitulo">Conta de frete</h2>
          <p className="small muted">Com o Melhor Envio conectado, a loja mostra o preço e o prazo dos Correios e transportadoras, e você gera as etiquetas pelo painel.</p>
          <Conexao
            base="/shipping"
            conta={conta}
            provedores={provedores}
            podeConectar={podeConectar}
            semPlataforma="O frete por transportadora ainda está sendo liberado pela SysOrdem. Enquanto isso, use retirada e entrega própria em Formas de entrega."
            onMudou={() => void carregar()}
          />
          <form className="form cartao ficha" onSubmit={(e) => void salvarCep(e)}>
            <div className="campo">
              <label htmlFor="cep">CEP de onde os pacotes saem</label>
              <input id="cep" inputMode="numeric" value={cep} onChange={(e) => setCep(e.target.value)} placeholder="01310-100" maxLength={9} disabled={!podeEditar} autoComplete="postal-code" />
            </div>
            <Erro texto={erroCep} />
            {podeEditar && <button type="submit" className="botao" disabled={ocupado}>Salvar CEP</button>}
          </form>
          <Link className="botao" href="/app/configuracoes/entrega">Formas de entrega e frete grátis</Link>
        </>
      )}
    </section>
  );
}
