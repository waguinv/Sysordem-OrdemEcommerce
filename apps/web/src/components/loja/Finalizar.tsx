"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { type FormEvent, useCallback, useEffect, useRef, useState } from "react";

import { gravarSacola, lerSacolaGuardada } from "@/components/loja/ContadorSacola";
import { api, ErroApi, mensagemDe } from "@/lib/api";
import {
  aplicarConferencia,
  chavePedidos,
  type Conferencia,
  type EntregaLoja,
  lembrarPedido,
  lerPedidos,
  type PedidoCriado,
  prazoDaOpcao,
  reais,
} from "@/lib/loja";

const UFS = "AC AL AP AM BA CE DF ES GO MA MT MS MG PA PB PR PE PI RJ RN RS RO RR SC SP SE TO".split(" ");

type Pagamento = "pix" | "combinar";

interface Props {
  slug: string;
  nomeLoja: string;
  pix: boolean;
  sandbox: boolean;
  whatsapp: string | null;
}

/** Finalizar o pedido (ECO-LOJ-04): dados, entrega, pagamento e o total calculado no servidor. */
export function Finalizar({ slug, nomeLoja, pix, sandbox, whatsapp }: Props) {
  const router = useRouter();
  const base = `/${slug}`;
  const caminho = `/storefront/${encodeURIComponent(slug)}`;
  const [sacola, setSacola] = useState<Conferencia | null>(null);
  const [vazia, setVazia] = useState(false);
  const [entrega, setEntrega] = useState<EntregaLoja | null>(null);
  const [cep, setCep] = useState("");
  const [opcao, setOpcao] = useState<string>("");
  const [pagamento, setPagamento] = useState<Pagamento>(pix ? "pix" : "combinar");
  const [calculando, setCalculando] = useState(false);
  const [enviando, setEnviando] = useState(false);
  const [aviso, setAviso] = useState<string | null>(null);
  const [erro, setErro] = useState<string | null>(null);
  const chave = useRef<string>("");

  const itensAtuais = useCallback(() => lerSacolaGuardada(slug), [slug]);

  /** Confere a sacola e as opções de entrega (para o CEP, se houver). */
  const carregar = useCallback(
    async (cepAtual: string) => {
      const itens = itensAtuais();
      if (itens.length === 0) {
        setVazia(true);
        return;
      }
      setCalculando(true);
      try {
        const c = await api<Conferencia>("POST", `${caminho}/cart/quote`, { items: itens });
        const corrigida = aplicarConferencia(itens, c);
        gravarSacola(slug, corrigida);
        if (corrigida.length === 0) {
          setVazia(true);
          return;
        }
        if (c.changed) setAviso("Alguns itens mudaram de estoque e a sacola foi ajustada. Confira antes de confirmar.");
        const cepLimpo = cepAtual.replace(/\D/g, "");
        const e = await api<EntregaLoja>("POST", `${caminho}/delivery-options`, {
          items: corrigida,
          zip_code: cepLimpo.length === 8 ? cepLimpo : null,
        });
        setSacola(c.changed ? await api<Conferencia>("POST", `${caminho}/cart/quote`, { items: corrigida }) : c);
        setEntrega(e);
        setOpcao((atual) => (e.options.some((o) => o.id === atual) ? atual : (e.options[0]?.id ?? "")));
      } catch (e) {
        setErro(mensagemDe(e));
      } finally {
        setCalculando(false);
      }
    },
    [caminho, itensAtuais, slug],
  );

  useEffect(() => {
    void carregar("");
  }, [carregar]);

  if (vazia) {
    return (
      <div className="loja__vazio">
        <p>Sua sacola está vazia.</p>
        <Link href={base} className="loja__botao">
          Ver produtos
        </Link>
      </div>
    );
  }
  if (!sacola || !entrega) {
    return erro ? (
      <div className="loja__vazio" role="alert">
        <p>{erro}</p>
        <button type="button" className="loja__botao" onClick={() => void carregar(cep)}>
          Tentar de novo
        </button>
      </div>
    ) : (
      <p className="loja__carregando">Preparando seu pedido…</p>
    );
  }

  const escolhida = entrega.options.find((o) => o.id === opcao) ?? null;
  const total = Number(sacola.subtotal) + Number(escolhida?.price ?? 0);
  const leva = escolhida !== null && escolhida.kind !== "retirada";
  const cepDaEntrega = entrega.zip_code ?? "";

  async function enviar(ev: FormEvent<HTMLFormElement>) {
    ev.preventDefault();
    if (!escolhida) {
      setErro("Escolha como quer receber o pedido.");
      return;
    }
    const f = new FormData(ev.currentTarget);
    const texto = (k: string) => {
      const v = String(f.get(k) ?? "").trim();
      return v === "" ? null : v;
    };
    const corpo = {
      items: itensAtuais(),
      customer: { name: texto("nome"), whatsapp: texto("whatsapp"), email: texto("email"), cpf: texto("cpf") },
      delivery: {
        option_id: escolhida.id,
        ...(leva
          ? {
              address: {
                zip_code: cepDaEntrega,
                street: texto("rua"),
                number: texto("numero"),
                complement: texto("complemento"),
                district: texto("bairro"),
                city: texto("cidade"),
                state: texto("uf"),
              },
            }
          : {}),
      },
      payment: pagamento,
      notes: texto("obs"),
      expected_total: total.toFixed(2),
    };
    if (!chave.current) chave.current = crypto.randomUUID();
    setEnviando(true);
    setErro(null);
    setAviso(null);
    try {
      const p = await api<PedidoCriado>("POST", `${caminho}/orders`, corpo, { "Idempotency-Key": chave.current });
      gravarSacola(slug, []);
      try {
        const guardados = lerPedidos(localStorage.getItem(chavePedidos(slug)));
        localStorage.setItem(chavePedidos(slug), JSON.stringify(lembrarPedido(guardados, { token: p.token, number: p.number })));
      } catch {
        // aparelho sem espaço: o link do pedido continua valendo
      }
      router.push(`${base}/pedido/${p.token}`);
    } catch (e) {
      // Sem resposta (rede), o pedido pode ter sido criado: a mesma chave devolve o mesmo pedido.
      // Com resposta de erro, nada foi criado: a próxima tentativa é um pedido novo.
      if (!(e instanceof ErroApi && e.status === 0)) chave.current = "";
      if (e instanceof ErroApi && e.status === 409) {
        if (e.code === "total_mudou") setAviso("O valor do pedido mudou. Confira o novo total antes de confirmar.");
        else if (e.code === "pix_indisponivel") {
          setPagamento("combinar");
          setAviso("O Pix online desta loja não está disponível agora. Você pode combinar o pagamento pelo WhatsApp.");
        } else if (e.code === "entrega_indisponivel") setAviso("Essa forma de entrega não está mais disponível para o seu CEP. Escolha outra.");
        else setAviso(e.message);
        await carregar(cep);
      } else {
        setErro(mensagemDe(e));
      }
    } finally {
      setEnviando(false);
    }
  }

  return (
    <form className="finalizar" onSubmit={(e) => void enviar(e)} aria-busy={enviando || calculando}>
      {aviso ? (
        <p className="finalizar__aviso" role="status">
          {aviso}
        </p>
      ) : null}

      <fieldset className="finalizar__bloco">
        <legend>Seus dados</legend>
        <label className="campo">
          <span>Nome completo</span>
          <input name="nome" required minLength={2} maxLength={120} autoComplete="name" />
        </label>
        <label className="campo">
          <span>WhatsApp com DDD</span>
          <input name="whatsapp" required inputMode="tel" autoComplete="tel-national" placeholder="(11) 98765-4321" minLength={10} maxLength={20} />
        </label>
        <label className="campo">
          <span>E-mail {pagamento === "pix" ? "" : <small>(opcional)</small>}</span>
          <input name="email" type="email" required={pagamento === "pix"} autoComplete="email" maxLength={320} />
          {pagamento === "pix" ? <small className="campo__ajuda">O Pix online pede um e-mail.</small> : null}
        </label>
        <label className="campo">
          <span>
            CPF <small>(opcional)</small>
          </span>
          <input name="cpf" inputMode="numeric" maxLength={14} placeholder="000.000.000-00" />
        </label>
      </fieldset>

      <fieldset className="finalizar__bloco">
        <legend>Entrega</legend>
        <div className="finalizar__cep">
          <label className="campo">
            <span>CEP para calcular a entrega</span>
            <input value={cep} onChange={(e) => setCep(e.target.value)} inputMode="numeric" autoComplete="postal-code" maxLength={9} placeholder="00000-000" />
          </label>
          <button type="button" className="loja__botao loja__botao--contorno" disabled={calculando || cep.replace(/\D/g, "").length !== 8} onClick={() => void carregar(cep)}>
            {calculando ? "Calculando…" : "Calcular"}
          </button>
        </div>
        {entrega.options.length === 0 ? (
          <p className="finalizar__nada">
            {entrega.zip_code ? "A loja não entrega neste CEP." : "Informe o CEP para ver as formas de entrega."}
            {whatsapp ? " Se preferir, fale com a loja pelo WhatsApp." : ""}
          </p>
        ) : (
          <div className="finalizar__opcoes" role="radiogroup" aria-label="Formas de entrega">
            {entrega.options.map((o) => {
              const prazo = prazoDaOpcao(o);
              return (
                <label key={o.id} className="opcao">
                  <input type="radio" name="opcao" value={o.id} checked={opcao === o.id} onChange={() => setOpcao(o.id)} />
                  <span className="opcao__texto">
                    <strong>{o.label}</strong>
                    {o.company ? <span>{o.company}</span> : null}
                    {prazo ? <span>{prazo}</span> : null}
                    {o.instructions ? <span>{o.instructions}</span> : null}
                  </span>
                  <span className="opcao__preco">
                    {o.free ? "Grátis" : reais(o.price)}
                    {o.original_price ? <s>{reais(o.original_price)}</s> : null}
                  </span>
                </label>
              );
            })}
          </div>
        )}
        {leva ? (
          <div className="finalizar__endereco">
            <p className="campo__ajuda">Entrega no CEP {cepDaEntrega.slice(0, 5)}-{cepDaEntrega.slice(5)}. Para outro CEP, calcule de novo.</p>
            <label className="campo campo--largo">
              <span>Rua</span>
              <input name="rua" required minLength={2} maxLength={120} autoComplete="address-line1" />
            </label>
            <label className="campo">
              <span>Número</span>
              <input name="numero" required maxLength={10} placeholder="S/N" />
            </label>
            <label className="campo">
              <span>
                Complemento <small>(opcional)</small>
              </span>
              <input name="complemento" maxLength={60} autoComplete="address-line2" />
            </label>
            <label className="campo">
              <span>Bairro</span>
              <input name="bairro" required minLength={2} maxLength={60} />
            </label>
            <label className="campo">
              <span>Cidade</span>
              <input name="cidade" required minLength={2} maxLength={60} autoComplete="address-level2" />
            </label>
            <label className="campo">
              <span>Estado</span>
              <select name="uf" required defaultValue="">
                <option value="" disabled>
                  Escolha
                </option>
                {UFS.map((uf) => (
                  <option key={uf} value={uf}>
                    {uf}
                  </option>
                ))}
              </select>
            </label>
          </div>
        ) : null}
      </fieldset>

      <fieldset className="finalizar__bloco">
        <legend>Pagamento</legend>
        {pix ? (
          <label className="opcao">
            <input type="radio" name="pagamento" checked={pagamento === "pix"} onChange={() => setPagamento("pix")} />
            <span className="opcao__texto">
              <strong>Pix</strong>
              <span>O código aparece logo depois do pedido. A confirmação é automática.</span>
              {sandbox ? <span className="finalizar__teste">Pix de teste: não cobra de verdade.</span> : null}
            </span>
          </label>
        ) : null}
        <label className="opcao">
          <input type="radio" name="pagamento" checked={pagamento === "combinar"} onChange={() => setPagamento("combinar")} />
          <span className="opcao__texto">
            <strong>Combinar com a loja</strong>
            <span>{whatsapp ? "Depois do pedido, você combina o pagamento pelo WhatsApp da loja." : "A loja entra em contato pelo seu WhatsApp para combinar o pagamento."}</span>
          </span>
        </label>
      </fieldset>

      <label className="campo finalizar__obs">
        <span>
          Observação para a loja <small>(opcional)</small>
        </span>
        <textarea name="obs" maxLength={500} rows={2} />
      </label>

      <div className="finalizar__resumo">
        <p>
          <span>Produtos ({sacola.item_count} {sacola.item_count === 1 ? "peça" : "peças"})</span>
          <span>{reais(sacola.subtotal)}</span>
        </p>
        <p>
          <span>Entrega</span>
          <span>{escolhida ? (Number(escolhida.price) === 0 ? "Grátis" : reais(escolhida.price)) : "—"}</span>
        </p>
        <p className="finalizar__total">
          <span>Total</span>
          <strong>{reais(total)}</strong>
        </p>
        {erro ? (
          <p className="finalizar__erro" role="alert">
            {erro}
          </p>
        ) : null}
        <button type="submit" className="loja__botao finalizar__confirmar" disabled={enviando || calculando || !escolhida}>
          {enviando ? "Enviando pedido…" : `Fazer pedido · ${reais(total)}`}
        </button>
        <p className="finalizar__privacidade">
          Seus dados servem só para {nomeLoja} entregar e combinar este pedido. Veja a <Link href={`${base}/privacidade`}>política de privacidade</Link>.
        </p>
        <Link href={`${base}/sacola`} className="loja__link">
          Voltar para a sacola
        </Link>
      </div>
    </form>
  );
}
