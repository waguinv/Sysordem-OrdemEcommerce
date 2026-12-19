"use client";

import Link from "next/link";

import { usePode } from "@/components/Sessao";

const SECOES = [
  { href: "/app/configuracoes/empresa", titulo: "Empresa e WhatsApp", texto: "Nome da empresa e o WhatsApp que os clientes chamam.", permissao: "empresa.ver" },
  { href: "/app/configuracoes/pagamentos", titulo: "Pagamentos", texto: "Conectar o Mercado Pago para receber Pix e cartão.", permissao: "pagamentos.ver" },
  { href: "/app/configuracoes/frete", titulo: "Frete", texto: "Conectar o Melhor Envio e o CEP de onde os pacotes saem.", permissao: "empresa.ver" },
  { href: "/app/configuracoes/entrega", titulo: "Formas de entrega", texto: "Retirada, entrega própria por faixa de CEP, transportadora e frete grátis.", permissao: "empresa.ver" },
  { href: "/app/configuracoes/pedidos", titulo: "Pedidos", texto: "Prazo para pagar e desconto que a equipe pode dar.", permissao: "empresa.ver" },
  { href: "/app/configuracoes/automacoes", titulo: "Avisos automáticos", texto: "E-mail de pedido novo, pagamento, estoque baixo e resumo do dia.", permissao: "empresa.ver" },
] as const;

/** ECO-CFG-01. Configurações da empresa, por assunto. */
export default function Configuracoes() {
  const sessao = usePodeTodas();
  const secoes = SECOES.filter((s) => sessao(s.permissao));
  return (
    <section className="pagina">
      <h1 className="titulo-pagina">Configurações</h1>
      {secoes.length === 0 ? (
        <div className="cartao"><p>Seu acesso não inclui as configurações da empresa. Peça ao dono, se precisar mudar algo.</p></div>
      ) : (
        <ul className="lista">
          {secoes.map((s) => (
            <li key={s.href}>
              <Link className="item-cadastro cartao" href={s.href}>
                <span className="item-cadastro__titulo">{s.titulo}</span>
                <span className="small muted">{s.texto}</span>
              </Link>
            </li>
          ))}
        </ul>
      )}
      <p className="small muted">
        Marca e cores da loja ficam em <Link href="/app/marca">Marca</Link>. Veja também o <Link href="/app/plano">plano contratado</Link> e a{" "}
        <Link href="/app/conta">sua conta</Link> (verificação em duas etapas).
      </p>
    </section>
  );
}

function usePodeTodas() {
  const ver = usePode("empresa.ver");
  const pagamentos = usePode("pagamentos.ver");
  return (p: string) => (p === "pagamentos.ver" ? pagamentos : ver);
}
