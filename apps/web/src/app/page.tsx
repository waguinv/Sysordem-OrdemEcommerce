import type { Metadata } from "next";
import Link from "next/link";
import type { ReactNode } from "react";

import { RetornoConexao } from "@/components/RetornoConexao";

import "./pagina-inicial.css";

/**
 * ECO-SIT-01. Página de apresentação (pública). Regra: só prometer o que o sistema faz. Cada recurso
 * leva a situação real: "Disponível" (tela pronta), "No núcleo" (regra pronta e testada na API, tela a
 * caminho), "Em homologação" (integração testada só no ambiente de testes do parceiro) e "Planejado".
 * Atualize as situações a cada entrega. Sem depoimentos, números de clientes ou prazos inventados.
 */

export const metadata: Metadata = {
  title: { absolute: "Ordem+ E-commerce · Gestão comercial pelo celular para MEIs e pequenas lojas" },
  description:
    "Produtos com grade, estoque sem furo, pedidos, caixa e painel de gestão no mesmo lugar, pelo celular. Teste grátis por 14 dias, sem cartão.",
  openGraph: {
    title: "Ordem+ E-commerce",
    description: "Venda, controle o estoque e acompanhe os números da sua loja pelo celular. 14 dias grátis, sem cartão.",
    type: "website",
    locale: "pt_BR",
  },
};

type Situacao = "disponivel" | "nucleo" | "homologacao" | "planejado";

const SITUACAO: Record<Situacao, string> = {
  disponivel: "Disponível",
  nucleo: "No núcleo · tela a caminho",
  homologacao: "Em homologação",
  planejado: "Planejado",
};

interface Recurso {
  titulo: string;
  texto: string;
  situacao: Situacao;
  icone: ReactNode;
}

const I = {
  grafico: <path d="M4 19V9m6 10V5m6 14v-7m4 7H2" />,
  etiqueta: <path d="M3 12V4h8l10 10-8 8L3 12zm5-4h.01" />,
  caixas: <path d="M3 7l9-4 9 4-9 4-9-4zm0 0v10l9 4m0-10v10m9-14v10l-9 4" />,
  pedido: <path d="M6 3h12l1 18H5L6 3zm3 5a3 3 0 006 0" />,
  pessoas: <path d="M16 20v-2a4 4 0 00-8 0v2m4-9a3 3 0 100-6 3 3 0 000 6zm7 9v-2a3 3 0 00-2-3m-1-9a3 3 0 010 6" />,
  caixa: <path d="M3 10h18v10H3V10zm2-6h14l2 6H3l2-6zm5 10h4" />,
  caminhao: <path d="M2 6h11v10H2V6zm11 4h4l3 3v3h-7v-6zM6 19a2 2 0 100-4 2 2 0 000 4zm11 0a2 2 0 100-4 2 2 0 000 4z" />,
  conversa: <path d="M21 12a8 8 0 01-11.6 7.1L4 20l1-4.6A8 8 0 1121 12z" />,
  pincel: <path d="M4 20c3 0 5-2 5-4a3 3 0 00-6 0c0 1-1 2-2 2m8-6L20 3l1 1-11 11" />,
  cartao: <path d="M2 6h20v12H2V6zm0 4h20M6 15h4" />,
  loja: <path d="M3 9l2-5h14l2 5M3 9v11h18V9M3 9h18M9 20v-6h6v6" />,
  camera: <path d="M4 7h3l2-3h6l2 3h3v13H4V7zm8 10a4 4 0 100-8 4 4 0 000 8z" />,
  dinheiro: <path d="M2 6h20v12H2V6zm10 9a3 3 0 100-6 3 3 0 000 6zM6 9v.01M18 15v.01" />,
  escudo: <path d="M12 2l8 3v6c0 5-3.4 9.4-8 11-4.6-1.6-8-6-8-11V5l8-3zm-3 10l2 2 4-4" />,
  raio: <path d="M13 2L4 14h7l-1 8 9-12h-7l1-8z" />,
  celular: <path d="M7 2h10v20H7V2zm4 17h2" />,
};

function Icone({ d }: { d: ReactNode }) {
  return (
    <svg className="pi-icone" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      {d}
    </svg>
  );
}

const RECURSOS: Recurso[] = [
  {
    titulo: "Painel de gestão",
    texto: "Receita líquida, ticket médio, margem estimada, vendas por canal e por forma de pagamento, horários de pico e produtos que vão faltar. Tudo comparado com o período anterior.",
    situacao: "disponivel",
    icone: I.grafico,
  },
  {
    titulo: "Produtos com grade",
    texto: "Cadastre um produto e escolha tamanhos e cores com um toque: o sistema cria cada variante com SKU automático. Modelo pronto para vestuário.",
    situacao: "disponivel",
    icone: I.etiqueta,
  },
  {
    titulo: "Código para peça sem código de barras",
    texto: "Cada variante ganha um código interno no padrão EAN-13, pronto para etiqueta e para busca pelo código lido.",
    situacao: "disponivel",
    icone: I.camera,
  },
  {
    titulo: "Estoque sem furo",
    texto: "Cada entrada, saída e reserva vira um lançamento registrado. Pedido reserva a peça na hora: você não vende o que não tem, e sabe quem mexeu em quê.",
    situacao: "disponivel",
    icone: I.caixas,
  },
  {
    titulo: "Pedidos de todos os canais",
    texto: "Balcão, WhatsApp e loja no mesmo fluxo: aguardando pagamento, pago, separado, enviado, entregue. Desconto com limite por empresa.",
    situacao: "disponivel",
    icone: I.pedido,
  },
  {
    titulo: "Atacado e varejo",
    texto: "Tabelas de preço e regras por quantidade: o mesmo produto com preço de varejo e de atacado, calculado pelo sistema, nunca na mão.",
    situacao: "disponivel",
    icone: I.dinheiro,
  },
  {
    titulo: "Caixa e venda rápida",
    texto: "Abra o caixa, venda pelo celular, registre sangria e suprimento e feche o dia. Funciona com a maquininha que você já tem.",
    situacao: "nucleo",
    icone: I.caixa,
  },
  {
    titulo: "Clientes e fornecedores",
    texto: "Cadastro com CPF ou CNPJ, consentimento registrado e dados pessoais protegidos conforme a LGPD.",
    situacao: "disponivel",
    icone: I.pessoas,
  },
  {
    titulo: "Expedição pelo celular",
    texto: "Separação, conferência por leitura de código e romaneio. Divergência aparece antes de o pacote sair.",
    situacao: "nucleo",
    icone: I.caminhao,
  },
  {
    titulo: "Avisos pelo WhatsApp",
    texto: "Mensagem do pedido para o cliente montada pelo sistema, e avisos automáticos de novo pedido, pagamento e estoque baixo.",
    situacao: "nucleo",
    icone: I.conversa,
  },
  {
    titulo: "A cara da sua marca",
    texto: "Logo e cores da sua empresa, com contraste ajustado automaticamente para tudo continuar legível.",
    situacao: "disponivel",
    icone: I.pincel,
  },
  {
    titulo: "Pix e cartão pelo Mercado Pago",
    texto: "Conecte a sua conta Mercado Pago e receba direto nela. O Ordem+ não toca no seu dinheiro.",
    situacao: "homologacao",
    icone: I.cartao,
  },
  {
    titulo: "Frete pelo Melhor Envio",
    texto: "Cotação e etiquetas com as transportadoras do Melhor Envio, além de retirada e entrega própria por faixa de CEP.",
    situacao: "homologacao",
    icone: I.caminhao,
  },
  {
    titulo: "Loja virtual com a sua marca",
    texto: "Catálogo, busca, sacola e pedido ligados ao mesmo estoque do balcão. Instalável no celular do cliente.",
    situacao: "planejado",
    icone: I.loja,
  },
  {
    titulo: "Cadastro de produto por foto",
    texto: "Tire a foto e a inteligência artificial sugere nome, descrição e categoria. Você revisa antes de salvar.",
    situacao: "planejado",
    icone: I.camera,
  },
];

const DORES = [
  {
    titulo: "A peça que já tinha saído",
    texto: "O estoque está no caderno ou na planilha, a venda veio pelo WhatsApp, e você descobre na hora de embalar que a peça acabou.",
  },
  {
    titulo: "O pedido que se perdeu na conversa",
    texto: "Pedido em áudio, endereço em print, pagamento em outro app. Basta um dia corrido para alguém ficar sem resposta.",
  },
  {
    titulo: "Vender muito e sobrar pouco",
    texto: "Sem custo e desconto no mesmo lugar, a margem real fica escondida. Você só percebe no fim do mês.",
  },
];

/** Cores do exemplo de grade: [nome, cor da peça, texto legível sobre ela]. */
const CORES_EXEMPLO = [
  ["Preto", "#1a1a1a", "#ffffff"],
  ["Areia", "#d8c3a5", "#1a1a1a"],
  ["Verde", "#2e7d32", "#ffffff"],
] as const;

const PASSOS = [
  { titulo: "Crie a sua conta", texto: "Nome, e-mail e senha. Sem cartão de crédito." },
  { titulo: "Abra a sua empresa", texto: "Escolha o endereço da loja. Os 14 dias de teste começam aqui." },
  { titulo: "Cadastre e venda", texto: "Aplique o modelo de vestuário, cadastre os produtos com a grade e acompanhe tudo no painel." },
];

const SEGURANCA = [
  { titulo: "Cada empresa isolada no banco", texto: "Isolamento por empresa direto no PostgreSQL (Row Level Security), com testes automáticos de acesso cruzado a cada versão." },
  { titulo: "Login protegido", texto: "Sessão em cookie protegido, limite de tentativas contra robôs e verificação em duas etapas por aplicativo autenticador." },
  { titulo: "Backup cifrado e testado", texto: "Cópia cifrada do banco antes de cada atualização, e a restauração é ensaiada de verdade num banco separado." },
  { titulo: "LGPD desde o início", texto: "Registros sem dados pessoais, CPF mascarado para quem não precisa ver e anonimização de clientes quando pedido." },
  { titulo: "Quem fez o quê", texto: "Ações sensíveis vão para a auditoria: preço, estoque, cancelamento, permissões." },
  { titulo: "Papéis e permissões", texto: "Dono, administrador e equipe. A equipe vende e consulta, mas não vê custo nem margem." },
];

const STACK = [
  ["Next.js 16 + React 19", "telas rápidas, geradas no servidor"],
  ["FastAPI (Python)", "regras de negócio com contrato OpenAPI"],
  ["PostgreSQL 17", "dados com isolamento por empresa"],
  ["Redis", "limites de tentativas e sessões curtas"],
  ["Docker + nginx", "implantação com cabeçalhos de segurança"],
  ["Integração contínua", "cada versão passa por centenas de testes antes de entrar no ar"],
] as const;

const PERGUNTAS = [
  {
    p: "Preciso de cartão de crédito para testar?",
    r: "Não. Você cria a conta, abre a empresa e usa por 14 dias. Nada é cobrado automaticamente, porque não pedimos cartão.",
  },
  {
    p: "Funciona no celular?",
    r: "Foi feito primeiro para o celular e funciona também no computador, pelo navegador. Não precisa instalar nada.",
  },
  {
    p: "E se o pagamento atrasar?",
    r: "A sua loja continua vendendo para os clientes. Depois da tolerância, ficam bloqueados só os cadastros novos no painel até a situação ser regularizada.",
  },
  {
    p: "Serve para quem vende roupa com tamanho e cor?",
    r: "Sim, é o primeiro segmento pronto: grade de tamanhos e cores, código interno para peças sem código de barras e SKU automático. A grade é configurável para outros segmentos.",
  },
  {
    p: "Minha equipe pode usar?",
    r: "Sim. Os papéis dono, administrador e equipe já valem no sistema, e cada um vê só o que o papel permite. O convite por e-mail está pronto no núcleo; a tela de equipe chega numa das próximas versões.",
  },
  {
    p: "O sistema emite nota fiscal?",
    r: "Ainda não. A emissão fiscal está planejada para depois do lançamento, por um provedor homologado e com regras revisadas por profissional.",
  },
  {
    p: "O que quer dizer “no núcleo” e “em homologação”?",
    r: "No núcleo: a regra já está pronta e testada no sistema, e a tela está a caminho. Em homologação: a integração funciona no ambiente de testes do parceiro e ainda não foi liberada com dinheiro real. Preferimos mostrar a situação exata de cada recurso.",
  },
  {
    p: "Quem está por trás do Ordem+?",
    r: "A SysOrdem Soluções Digitais, que desenvolve sistemas de gestão para pequenos negócios. O suporte é feito pela própria equipe da SysOrdem.",
  },
];

function Chip({ s }: { s: Situacao }) {
  return <span className={`pi-chip pi-chip--${s}`}>{SITUACAO[s]}</span>;
}

function Chamada({ secundaria = true }: { secundaria?: boolean }) {
  return (
    <div className="pi-chamada">
      <Link className="pi-botao pi-botao--principal" href="/cadastro">
        Testar grátis por 14 dias
      </Link>
      {secundaria && (
        <Link className="pi-botao pi-botao--secundario" href="/entrar">
          Já tenho conta
        </Link>
      )}
    </div>
  );
}

/** Exemplo ilustrativo do painel, com números fictícios (marcado como exemplo). */
function Vitrine() {
  const barras = [38, 52, 44, 61, 58, 73, 66, 80, 71, 88, 79, 94];
  return (
    <figure className="pi-vitrine" aria-label="Exemplo ilustrativo do painel de gestão, com números fictícios">
      <div className="pi-vitrine__topo">
        <span>Painel de gestão</span>
        <span className="pi-vitrine__exemplo">exemplo</span>
      </div>
      <div className="pi-vitrine__kpis">
        <div className="pi-kpi pi-kpi--destaque">
          <span>Receita líquida</span>
          <strong>R$ 25.115</strong>
          <em>▲ 37,4% vs. período anterior</em>
        </div>
        <div className="pi-kpi">
          <span>Margem estimada</span>
          <strong>41,7%</strong>
        </div>
        <div className="pi-kpi">
          <span>Ticket médio</span>
          <strong>R$ 95</strong>
        </div>
      </div>
      <div className="pi-vitrine__grafico" aria-hidden="true">
        {barras.map((h, i) => (
          <span key={i} style={{ height: `${h}%` }} />
        ))}
      </div>
      <ul className="pi-vitrine__alertas">
        <li><b>2</b> produtos que vendem bem acabam em menos de 7 dias</li>
        <li><b>9</b> pedidos pagos esperando separação</li>
      </ul>
    </figure>
  );
}

export default function PaginaInicial() {
  const disponiveis = RECURSOS.filter((r) => r.situacao === "disponivel").length;
  return (
    <div className="pi">
      <RetornoConexao />
      <a className="pi-pular" href="#conteudo">Pular para o conteúdo</a>
      <header className="pi-topo">
        <div className="pi-largura pi-topo__linha">
          <Link href="/" className="pi-marca" aria-label="Ordem+ E-commerce, início">
            Ordem<span>+</span> <small>E-commerce</small>
          </Link>
          <nav className="pi-menu" aria-label="Seções">
            <a href="#recursos">Recursos</a>
            <a href="#como-funciona">Como funciona</a>
            <a href="#seguranca">Segurança</a>
            <a href="#preco">Preço</a>
            <a href="#perguntas">Perguntas</a>
          </nav>
          <div className="pi-topo__acoes">
            <Link href="/entrar" className="pi-link-entrar">Entrar</Link>
            <Link href="/cadastro" className="pi-botao pi-botao--principal pi-botao--pequeno">Começar grátis</Link>
          </div>
        </div>
      </header>

      <main id="conteudo">
        {/* ---------- herói */}
        <section className="pi-heroi">
          <div className="pi-largura pi-heroi__grade">
            <div className="pi-heroi__texto">
              <p className="pi-sobretitulo">Para MEIs e pequenas lojas de varejo e atacado</p>
              <h1>
                Sua loja <span>organizada</span> no celular: produto, estoque, pedido e lucro no mesmo lugar.
              </h1>
              <p className="pi-heroi__sub">
                Pare de juntar caderno, planilha e conversa de WhatsApp. O Ordem+ cuida da grade, avisa o que vai
                faltar e mostra quanto sobra de cada venda, para você decidir com número e não no achismo.
              </p>
              <Chamada />
              <ul className="pi-garantias">
                <li>Sem cartão de crédito</li>
                <li>Pronto em 2 minutos</li>
                <li>A loja não para se o pagamento atrasar</li>
              </ul>
            </div>
            <Vitrine />
          </div>
        </section>

        {/* ---------- dor */}
        <section className="pi-secao pi-secao--suave" aria-labelledby="dor">
          <div className="pi-largura">
            <h2 id="dor" className="pi-titulo">Quanto custa vender no improviso?</h2>
            <p className="pi-subtitulo">Não aparece na conta do mês, mas sai do seu bolso todo dia.</p>
            <div className="pi-grade pi-grade--3">
              {DORES.map((d) => (
                <article key={d.titulo} className="pi-cartao pi-dor">
                  <h3>{d.titulo}</h3>
                  <p>{d.texto}</p>
                </article>
              ))}
            </div>
            <p className="pi-virada">
              O Ordem+ junta tudo num lugar só, com as regras no servidor: <b>preço, desconto, estoque e permissões são
              conferidos pelo sistema</b>, não pela memória de quem está no balcão.
            </p>
          </div>
        </section>

        {/* ---------- recursos */}
        <section id="recursos" className="pi-secao" aria-labelledby="t-recursos">
          <div className="pi-largura">
            <h2 id="t-recursos" className="pi-titulo">Tudo que a sua loja precisa, com transparência total</h2>
            <p className="pi-subtitulo">
              Cada recurso mostra a situação real. Hoje são {disponiveis} prontos no painel, e o restante já está
              construído e testado no núcleo do sistema, chegando às telas a cada versão.
            </p>
            <ul className="pi-legenda" aria-label="Legenda das situações">
              {(Object.keys(SITUACAO) as Situacao[]).map((s) => <li key={s}><Chip s={s} /></li>)}
            </ul>
            <div className="pi-grade pi-grade--recursos">
              {RECURSOS.map((r) => (
                <article key={r.titulo} className={`pi-cartao pi-recurso pi-recurso--${r.situacao}`}>
                  <div className="pi-recurso__topo">
                    <Icone d={r.icone} />
                    <Chip s={r.situacao} />
                  </div>
                  <h3>{r.titulo}</h3>
                  <p>{r.texto}</p>
                </article>
              ))}
            </div>
          </div>
        </section>

        {/* ---------- vestuário */}
        <section className="pi-secao pi-secao--escura" aria-labelledby="t-moda">
          <div className="pi-largura pi-dupla">
            <div>
              <p className="pi-sobretitulo">Feito para quem vende moda</p>
              <h2 id="t-moda" className="pi-titulo">Um vestido, 3 cores, 5 tamanhos: 15 variantes em um toque.</h2>
              <p>
                Escolha as cores e os tamanhos, informe o preço e pronto: cada combinação ganha SKU, código interno para a
                etiqueta e preço próprio quando precisar. Sem planilha de grade, sem digitar 15 vezes.
              </p>
              <Chamada secundaria={false} />
            </div>
            <div className="pi-grade-demo" aria-label="Exemplo de grade: cores Preto, Areia e Verde; tamanhos PP a GG">
              <div className="pi-grade-demo__linha">
                {CORES_EXEMPLO.map(([c, fundo, texto]) => (
                  <span key={c} className="pi-pilula pi-pilula--cor" style={{ background: fundo, color: texto }}>{c}</span>
                ))}
              </div>
              <div className="pi-grade-demo__linha">
                {["PP", "P", "M", "G", "GG"].map((t) => <span key={t} className="pi-pilula pi-pilula--ligada">{t}</span>)}
              </div>
              <p className="pi-grade-demo__total"><b>15 variantes</b> criadas · SKU 12-PRETO-M · código 2000000001207</p>
            </div>
          </div>
        </section>

        {/* ---------- como funciona */}
        <section id="como-funciona" className="pi-secao" aria-labelledby="t-passos">
          <div className="pi-largura">
            <h2 id="t-passos" className="pi-titulo">Comece hoje, em três passos</h2>
            <ol className="pi-passos">
              {PASSOS.map((p, i) => (
                <li key={p.titulo} className="pi-cartao">
                  <span className="pi-passos__numero" aria-hidden="true">{i + 1}</span>
                  <h3>{p.titulo}</h3>
                  <p>{p.texto}</p>
                </li>
              ))}
            </ol>
          </div>
        </section>

        {/* ---------- painel */}
        <section className="pi-secao pi-secao--suave" aria-labelledby="t-painel">
          <div className="pi-largura pi-dupla">
            <div>
              <p className="pi-sobretitulo">Decida com número</p>
              <h2 id="t-painel" className="pi-titulo">Os indicadores que gestores usam, sem precisar de analista.</h2>
              <ul className="pi-lista-check">
                <li><b>Receita líquida e margem estimada</b> por período, comparadas com o período anterior.</li>
                <li><b>Ticket médio, clientes atendidos e cancelamentos</b> com seta e texto, não só cor.</li>
                <li><b>Canais e formas de pagamento</b> em ranking: onde você vende mais.</li>
                <li><b>Mapa de calor por dia e hora</b> para escalar a equipe no pico.</li>
                <li><b>Estoque crítico</b>: o que vai acabar em menos de 14 dias no ritmo atual.</li>
                <li><b>O que pede atenção agora</b>: pedidos parados, estoque negativo, caixa aberto.</li>
              </ul>
            </div>
            <div className="pi-cartao pi-destaque-numero">
              <p className="pi-destaque-numero__rotulo">Custo e margem só para quem pode ver</p>
              <p className="pi-destaque-numero__texto">
                A equipe acompanha vendas e operação. Custo, margem e valor do estoque ficam com o dono e os administradores.
              </p>
            </div>
          </div>
        </section>

        {/* ---------- segurança e tecnologia */}
        <section id="seguranca" className="pi-secao" aria-labelledby="t-seg">
          <div className="pi-largura">
            <h2 id="t-seg" className="pi-titulo">Segurança de sistema grande, no tamanho do seu negócio</h2>
            <p className="pi-subtitulo">Os seus dados e os dos seus clientes são tratados como devem.</p>
            <div className="pi-grade pi-grade--3">
              {SEGURANCA.map((s) => (
                <article key={s.titulo} className="pi-cartao pi-seg">
                  <Icone d={I.escudo} />
                  <h3>{s.titulo}</h3>
                  <p>{s.texto}</p>
                </article>
              ))}
            </div>
            <h3 className="pi-titulo-menor" id="tecnologia">A tecnologia por trás</h3>
            <ul className="pi-stack">
              {STACK.map(([nome, para]) => (
                <li key={nome}>
                  <b>{nome}</b>
                  <span>{para}</span>
                </li>
              ))}
            </ul>
          </div>
        </section>

        {/* ---------- preço */}
        <section id="preco" className="pi-secao pi-secao--suave" aria-labelledby="t-preco">
          <div className="pi-largura">
            <h2 id="t-preco" className="pi-titulo">Experimente antes de decidir</h2>
            <div className="pi-preco pi-cartao">
              <div>
                <p className="pi-preco__plano">Teste grátis</p>
                <p className="pi-preco__valor">14 dias</p>
                <p className="muted">Todos os recursos disponíveis, sem cartão de crédito.</p>
              </div>
              <ul className="pi-lista-check">
                <li>Conta e empresa criadas por você, em minutos</li>
                <li>Suporte da equipe SysOrdem</li>
                <li>Nenhuma cobrança automática no fim do teste</li>
                <li>Se o pagamento atrasar, a loja continua vendendo</li>
              </ul>
              <Chamada secundaria={false} />
            </div>
          </div>
        </section>

        {/* ---------- perguntas */}
        <section id="perguntas" className="pi-secao" aria-labelledby="t-faq">
          <div className="pi-largura pi-estreita">
            <h2 id="t-faq" className="pi-titulo">Perguntas frequentes</h2>
            <div className="pi-faq">
              {PERGUNTAS.map((q) => (
                <details key={q.p}>
                  <summary>{q.p}</summary>
                  <p>{q.r}</p>
                </details>
              ))}
            </div>
          </div>
        </section>

        {/* ---------- chamada final */}
        <section className="pi-secao pi-final" aria-labelledby="t-final">
          <div className="pi-largura pi-estreita">
            <h2 id="t-final" className="pi-titulo">Cada dia no improviso é uma venda que pode escapar.</h2>
            <p className="pi-subtitulo">Comece agora: em 2 minutos a sua loja está no Ordem+, e os 14 dias são por nossa conta.</p>
            <Chamada />
          </div>
        </section>
      </main>

      <footer className="pi-rodape">
        <div className="pi-largura pi-rodape__linha">
          <p>
            <b>Ordem+ E-commerce</b> · SysOrdem Soluções Digitais
          </p>
          <nav aria-label="Acesso">
            <Link href="/entrar">Entrar</Link>
            <Link href="/cadastro">Criar conta</Link>
            <Link href="/termos">Termos de uso</Link>
            <Link href="/privacidade">Privacidade</Link>
          </nav>
        </div>
      </footer>
    </div>
  );
}
