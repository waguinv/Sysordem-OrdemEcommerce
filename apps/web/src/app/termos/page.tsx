import type { Metadata } from "next";
import Link from "next/link";

export const metadata: Metadata = { title: "Termos de uso" };

/** ECO-SIT-02: termos de uso do Ordem+. RASCUNHO até a revisão por um profissional. */
export default function Termos() {
  return (
    <article className="texto-legal texto-legal--pagina">
      <p className="texto-legal__rascunho" role="note">
        Rascunho em revisão jurídica. O texto final pode mudar.
      </p>
      <h1>Termos de uso do Ordem+ E-commerce</h1>
      <p>
        O Ordem+ E-commerce é um sistema de gestão comercial e loja virtual oferecido pela SysOrdem Soluções Digitais a microempreendedores e pequenas empresas. Ao criar uma
        conta, você concorda com estes termos.
      </p>
      <h2>Sua conta e sua empresa</h2>
      <ul>
        <li>Você é responsável pelos dados que cadastra e pelo acesso das pessoas que convida para a sua empresa.</li>
        <li>Guarde sua senha e use a verificação em duas etapas. Não compartilhe o acesso.</li>
        <li>Os dados de cada empresa ficam separados das outras empresas da plataforma.</li>
      </ul>
      <h2>Sua loja e seus clientes</h2>
      <ul>
        <li>Os produtos, preços, prazos e o atendimento da loja são de responsabilidade da sua empresa, que vende diretamente ao cliente.</li>
        <li>Sua empresa é a controladora dos dados dos seus clientes (LGPD); o Ordem+ trata esses dados em nome dela, só para fazer o sistema funcionar.</li>
        <li>Pagamentos e fretes passam pelos provedores que você conectar (como Mercado Pago e Melhor Envio), com os termos deles.</li>
      </ul>
      <h2>Plano, teste grátis e cobrança</h2>
      <ul>
        <li>A conta começa com um período de teste grátis. Depois, o uso segue o plano contratado.</li>
        <li>Com a mensalidade em atraso, o painel pode ficar limitado, mas a loja continua vendendo.</li>
        <li>Você pode cancelar quando quiser. Os dados podem ser exportados antes do encerramento.</li>
      </ul>
      <h2>Uso permitido</h2>
      <p>Não é permitido usar o sistema para vender produtos ilegais, enganar clientes, enviar mensagens em massa sem consentimento ou tentar acessar dados de outras empresas.</p>
      <h2>Disponibilidade</h2>
      <p>Trabalhamos para manter o sistema no ar e fazemos cópias de segurança. Atualizações podem acontecer a qualquer momento, avisadas no próprio painel.</p>
      <h2>Contato</h2>
      <p>Dúvidas sobre estes termos: pelo suporte do próprio painel.</p>
      <p>
        Veja também a <Link href="/privacidade">política de privacidade</Link>. <Link href="/">Voltar ao início</Link>
      </p>
    </article>
  );
}
