"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { FormCliente } from "@/components/painel/FormCliente";
import { usePode } from "@/components/Sessao";
import { api, ErroApi, mensagemDe } from "@/lib/api";
import { type Cliente, type DadosCliente, idDuplicado, type ListaPreco, novoClienteParaApi } from "@/lib/cadastros";

const INICIAL: DadosCliente = {
  tipo: "pf",
  nome: "",
  fantasia: "",
  documento: "",
  email: "",
  telefone: "",
  whatsapp: true,
  observacoes: "",
  ofertas: false,
  lista: "",
  enderecos: [],
};

/** ECO-CLI-02. Cadastro de cliente: no balcão, nome e WhatsApp bastam. */
export default function NovoCliente() {
  const router = useRouter();
  const podeEditar = usePode("clientes.editar");
  const verListas = usePode("catalogo.ver");
  const [listas, setListas] = useState<ListaPreco[]>([]);
  const [duplicado, setDuplicado] = useState<string | null>(null);

  useEffect(() => {
    if (verListas) api<ListaPreco[]>("GET", "/price-lists").then(setListas, () => setListas([]));
  }, [verListas]);

  async function salvar(d: DadosCliente): Promise<string | null> {
    setDuplicado(null);
    try {
      const c = await api<Cliente>("POST", "/customers", novoClienteParaApi(d));
      router.replace(`/app/clientes/${c.id}?novo=1`);
      return null;
    } catch (e) {
      if (e instanceof ErroApi) setDuplicado(idDuplicado(e.code, e.details));
      return mensagemDe(e);
    }
  }

  if (!podeEditar) {
    return (
      <section className="pagina">
        <Link className="voltar" href="/app/clientes">← Clientes</Link>
        <p className="aviso alerta">Seu papel nesta empresa só permite consultar clientes. Peça ao dono ou a um administrador.</p>
      </section>
    );
  }

  return (
    <section className="pagina">
      <Link className="voltar" href="/app/clientes">← Clientes</Link>
      <h1 className="titulo-pagina">Novo cliente</h1>
      {duplicado && (
        <p className="aviso alerta" role="status">
          Esse documento já está cadastrado. <Link href={`/app/clientes/${duplicado}`}>Abrir o cadastro existente</Link>
        </p>
      )}
      <FormCliente inicial={INICIAL} listas={listas} rotulo="Cadastrar cliente" onSalvar={salvar} />
    </section>
  );
}
