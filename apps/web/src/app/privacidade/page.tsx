import type { Metadata } from "next";
import Link from "next/link";

export const metadata: Metadata = { title: "Política de privacidade" };

/** ECO-SIT-03: política de privacidade do Ordem+. RASCUNHO até a revisão por um profissional. */
export default function Privacidade() {
  return (
    <article className="texto-legal texto-legal--pagina">
      <p className="texto-legal__rascunho" role="note">
        Rascunho em revisão jurídica. O texto final pode mudar.
      </p>
      <h1>Política de privacidade do Ordem+ E-commerce</h1>
      <p>
        Esta política explica como a SysOrdem Soluções Digitais trata os dados de quem usa o Ordem+ E-commerce: as pessoas que criam conta e as empresas cadastradas. Os
        dados dos clientes de cada loja seguem a política daquela loja.
      </p>
      <h2>Quais dados usamos</h2>
      <ul>
        <li>Conta: nome, e-mail, senha (guardada só como código irreversível) e o segundo fator de acesso, se ligado.</li>
        <li>Empresa: nome, endereço da loja, marca, catálogo, estoque, pedidos e configurações.</li>
        <li>Segurança: registros de acesso e de ações no sistema (quem fez o quê e quando), sem senhas nem tokens.</li>
        <li>Suporte: o que você enviar ao pedir ajuda, com o código da tela e a versão do sistema.</li>
      </ul>
      <h2>Para que usamos</h2>
      <p>Para fazer o sistema funcionar, proteger as contas, prestar suporte, cobrar a assinatura e cumprir obrigações legais. Não vendemos dados.</p>
      <h2>Com quem compartilhamos</h2>
      <p>
        Só com os serviços necessários para o funcionamento: hospedagem e armazenamento, e os provedores que a própria empresa conectar (pagamento, frete, mensagens). Cada um recebe
        apenas o necessário.
      </p>
      <h2>Segurança</h2>
      <p>Os dados de cada empresa ficam isolados, as chaves de integração são guardadas cifradas e há cópias de segurança cifradas.</p>
      <h2>Seus direitos</h2>
      <p>Você pode pedir acesso, correção, exportação ou exclusão dos seus dados pelo suporte do painel.</p>
      <p>
        Veja também os <Link href="/termos">termos de uso</Link>. <Link href="/">Voltar ao início</Link>
      </p>
    </article>
  );
}
