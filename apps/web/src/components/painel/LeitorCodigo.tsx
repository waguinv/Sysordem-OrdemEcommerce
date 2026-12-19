"use client";

import { type FormEvent, useCallback, useEffect, useRef, useState } from "react";

/** Parte da API de leitura de código de barras do navegador (Chrome e Android). */
interface Detector {
  detect(fonte: HTMLVideoElement): Promise<{ rawValue: string }[]>;
}
type ConstrutorDetector = new (opcoes?: { formats?: string[] }) => Detector;

const FORMATOS = ["code_128", "ean_13", "ean_8", "upc_a", "upc_e", "code_39", "qr_code"];
/** O mesmo código visto de novo pela câmera nesse intervalo conta uma vez só. */
const PAUSA_MESMO_CODIGO_MS = 1500;

function detectorDoNavegador(): ConstrutorDetector | null {
  if (typeof window === "undefined") return null;
  const d = (window as unknown as { BarcodeDetector?: ConstrutorDetector }).BarcodeDetector;
  return d && typeof navigator.mediaDevices?.getUserMedia === "function" ? d : null;
}

interface Props {
  /** Rótulo do campo, ex.: "Código da peça". */
  rotulo: string;
  dica?: string;
  /** Recebe o código e devolve se aceitou (para limpar o campo). Erros ficam com a tela que chamou. */
  onLer: (codigo: string) => Promise<boolean> | boolean;
  ocupado?: boolean;
  inputMode?: "text" | "numeric";
  maxLength?: number;
  placeholder?: string;
}

/**
 * Campo de leitura: serve para leitor USB/Bluetooth (que digita e aperta Enter), teclado e, onde o
 * navegador tiver leitura de código de barras, a câmera do celular.
 */
export function LeitorCodigo({ rotulo, dica, onLer, ocupado, inputMode = "text", maxLength = 40, placeholder }: Props) {
  const [texto, setTexto] = useState("");
  const [camera, setCamera] = useState(false);
  const [erroCamera, setErroCamera] = useState<string | null>(null);
  const [temCamera, setTemCamera] = useState(false);
  const campo = useRef<HTMLInputElement>(null);
  const video = useRef<HTMLVideoElement>(null);
  const ultimo = useRef<{ codigo: string; quando: number } | null>(null);
  const ler = useRef(onLer);
  ler.current = onLer;

  useEffect(() => setTemCamera(detectorDoNavegador() !== null), []);

  async function enviar(e: FormEvent) {
    e.preventDefault();
    const c = texto.trim();
    if (!c || ocupado) return;
    if (await ler.current(c)) setTexto("");
    campo.current?.focus();
  }

  const parar = useCallback(() => setCamera(false), []);

  useEffect(() => {
    if (!camera) return;
    const Detector = detectorDoNavegador();
    if (!Detector) return;
    let ativo = true;
    let fluxo: MediaStream | null = null;
    let espera: ReturnType<typeof setTimeout> | undefined;
    const detector = new Detector({ formats: FORMATOS });

    async function procurar() {
      if (!ativo || !video.current) return;
      try {
        const achados = await detector.detect(video.current);
        const codigo = achados[0]?.rawValue?.trim();
        const agora = Date.now();
        const repetido = ultimo.current && ultimo.current.codigo === codigo && agora - ultimo.current.quando < PAUSA_MESMO_CODIGO_MS;
        if (codigo && !repetido) {
          ultimo.current = { codigo, quando: agora };
          navigator.vibrate?.(60);
          await ler.current(codigo);
        }
      } catch {
        // Quadro sem imagem ainda (câmera abrindo): tenta no próximo.
      }
      if (ativo) espera = setTimeout(() => void procurar(), 250);
    }

    void (async () => {
      try {
        fluxo = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment" }, audio: false });
        if (!ativo || !video.current) return;
        video.current.srcObject = fluxo;
        await video.current.play();
        void procurar();
      } catch {
        setErroCamera("Não foi possível abrir a câmera. Confira se o navegador tem permissão para usá-la.");
        setCamera(false);
      }
    })();

    return () => {
      ativo = false;
      clearTimeout(espera);
      fluxo?.getTracks().forEach((t) => t.stop());
    };
  }, [camera]);

  const id = `leitor-${rotulo.replace(/\W+/g, "-").toLowerCase()}`;
  return (
    <div className="leitor">
      <form className="leitor__linha" onSubmit={(e) => void enviar(e)}>
        <div className="campo">
          <label htmlFor={id}>{rotulo}</label>
          <input
            ref={campo}
            id={id}
            value={texto}
            onChange={(e) => setTexto(e.target.value)}
            inputMode={inputMode}
            autoComplete="off"
            autoCapitalize="off"
            spellCheck={false}
            enterKeyHint="send"
            maxLength={maxLength}
            placeholder={placeholder}
            aria-describedby={dica ? `${id}-dica` : undefined}
          />
        </div>
        <button type="submit" className="botao primario" disabled={ocupado || !texto.trim()}>
          OK
        </button>
      </form>
      {dica && <p id={`${id}-dica`} className="small muted">{dica}</p>}
      {temCamera ? (
        camera ? (
          <div className="leitor__camera">
            <video ref={video} muted playsInline aria-label="Imagem da câmera" />
            <button type="button" className="botao" onClick={parar}>Fechar a câmera</button>
          </div>
        ) : (
          <button type="button" className="botao" onClick={() => { setErroCamera(null); setCamera(true); }}>
            Ler com a câmera
          </button>
        )
      ) : (
        <p className="small muted">
          Este navegador não lê código pela câmera. Use um leitor USB ou Bluetooth, ou digite o código.
        </p>
      )}
      {erroCamera && <p className="aviso erro" role="alert">{erroCamera}</p>}
    </div>
  );
}
