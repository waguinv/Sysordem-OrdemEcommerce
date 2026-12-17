import Link from "next/link";

/** Endereço que não existe (ou loja fora do ar): sempre com um caminho de volta. */
export default function NaoEncontrado() {
  return (
    <main className="nao-encontrado">
      <h1>Página não encontrada</h1>
      <p>O endereço pode estar errado, ou a loja não está mais no ar.</p>
      <Link href="/" className="botao primario">
        Ir para o Ordem+
      </Link>
    </main>
  );
}
