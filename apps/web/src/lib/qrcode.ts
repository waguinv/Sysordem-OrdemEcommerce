/**
 * QR Code (ISO/IEC 18004), modo byte e correção de erro nível M, versões 1 a 40.
 * Usado para ativar a verificação em duas etapas (endereço otpauth://) sem biblioteca externa.
 * Conferido contra a biblioteca qrcode (python-qrcode 8) (Python) em `qrcode.test.ts`.
 */

// Por versão (índice 0 sem uso), nível M.
const ECC_POR_BLOCO = [
  -1, 10, 16, 26, 18, 24, 16, 18, 22, 22, 26, 30, 22, 22, 24, 24, 28, 28, 26, 26, 26, 26, 28, 28, 28, 28, 28, 28, 28, 28,
  28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28,
];
const BLOCOS = [
  -1, 1, 1, 1, 2, 2, 4, 4, 4, 5, 5, 5, 8, 9, 9, 10, 10, 11, 13, 14, 16, 17, 17, 18, 20, 21, 23, 25, 26, 28, 29, 31, 33, 35,
  37, 38, 40, 43, 45, 47, 49,
];
const FORMATO_M = 0;

export interface QrCode {
  versao: number;
  mascara: number;
  tamanho: number;
  /** modulos[y][x]: true = escuro */
  modulos: boolean[][];
}

function modulosBrutos(v: number): number {
  let r = (16 * v + 128) * v + 64;
  if (v >= 2) {
    const n = Math.floor(v / 7) + 2;
    r -= (25 * n - 10) * n - 55;
    if (v >= 7) r -= 36;
  }
  return r;
}

const palavrasDeDados = (v: number) => Math.floor(modulosBrutos(v) / 8) - ECC_POR_BLOCO[v]! * BLOCOS[v]!;

function multiplicar(x: number, y: number): number {
  let z = 0;
  for (let i = 7; i >= 0; i--) {
    z = (z << 1) ^ ((z >>> 7) * 0x11d);
    z ^= ((y >>> i) & 1) * x;
  }
  return z;
}

function divisor(grau: number): number[] {
  const r = new Array<number>(grau).fill(0);
  r[grau - 1] = 1;
  let raiz = 1;
  for (let i = 0; i < grau; i++) {
    for (let j = 0; j < r.length; j++) {
      r[j] = multiplicar(r[j]!, raiz);
      if (j + 1 < r.length) r[j] = r[j]! ^ r[j + 1]!;
    }
    raiz = multiplicar(raiz, 0x02);
  }
  return r;
}

function resto(dados: number[], div: number[]): number[] {
  const r = new Array<number>(div.length).fill(0);
  for (const b of dados) {
    const fator = b ^ r.shift()!;
    r.push(0);
    div.forEach((c, i) => { r[i] = r[i]! ^ multiplicar(c, fator); });
  }
  return r;
}

function comCorrecao(dados: number[], v: number): number[] {
  const nBlocos = BLOCOS[v]!;
  const eccLen = ECC_POR_BLOCO[v]!;
  const brutas = Math.floor(modulosBrutos(v) / 8);
  const curtos = nBlocos - (brutas % nBlocos);
  const curto = Math.floor(brutas / nBlocos);
  const div = divisor(eccLen);
  const blocos: number[][] = [];
  for (let i = 0, k = 0; i < nBlocos; i++) {
    const d = dados.slice(k, k + curto - eccLen + (i < curtos ? 0 : 1));
    k += d.length;
    const ecc = resto(d, div);
    if (i < curtos) d.push(0);
    blocos.push(d.concat(ecc));
  }
  const r: number[] = [];
  for (let i = 0; i < blocos[0]!.length; i++) {
    blocos.forEach((b, j) => {
      if (i !== curto - eccLen || j >= curtos) r.push(b[i]!);
    });
  }
  return r;
}

function posicoesAlinhamento(v: number): number[] {
  if (v === 1) return [];
  const n = Math.floor(v / 7) + 2;
  const passo = Math.floor((v * 8 + n * 3 + 5) / (n * 4 - 4)) * 2;
  const r = [6];
  for (let p = v * 4 + 10; r.length < n; p -= passo) r.splice(1, 0, p);
  return r;
}

const bit = (x: number, i: number) => ((x >>> i) & 1) !== 0;

function inverte(m: number, x: number, y: number): boolean {
  switch (m) {
    case 0: return (x + y) % 2 === 0;
    case 1: return y % 2 === 0;
    case 2: return x % 3 === 0;
    case 3: return (x + y) % 3 === 0;
    case 4: return (Math.floor(x / 3) + Math.floor(y / 2)) % 2 === 0;
    case 5: return ((x * y) % 2) + ((x * y) % 3) === 0;
    case 6: return (((x * y) % 2) + ((x * y) % 3)) % 2 === 0;
    default: return (((x + y) % 2) + ((x * y) % 3)) % 2 === 0;
  }
}

class Matriz {
  readonly tamanho: number;
  readonly m: boolean[][];
  readonly fixo: boolean[][];

  constructor(readonly versao: number) {
    this.tamanho = versao * 4 + 17;
    this.m = Array.from({ length: this.tamanho }, () => new Array<boolean>(this.tamanho).fill(false));
    this.fixo = Array.from({ length: this.tamanho }, () => new Array<boolean>(this.tamanho).fill(false));
  }

  private por(x: number, y: number, escuro: boolean) {
    this.m[y]![x] = escuro;
    this.fixo[y]![x] = true;
  }

  padroes() {
    const t = this.tamanho;
    for (let i = 0; i < t; i++) {
      this.por(6, i, i % 2 === 0);
      this.por(i, 6, i % 2 === 0);
    }
    for (const [cx, cy] of [[3, 3], [t - 4, 3], [3, t - 4]] as const) {
      for (let dy = -4; dy <= 4; dy++) {
        for (let dx = -4; dx <= 4; dx++) {
          const d = Math.max(Math.abs(dx), Math.abs(dy));
          const x = cx + dx;
          const y = cy + dy;
          if (x >= 0 && x < t && y >= 0 && y < t) this.por(x, y, d !== 2 && d !== 4);
        }
      }
    }
    const pos = posicoesAlinhamento(this.versao);
    const n = pos.length;
    for (let i = 0; i < n; i++) {
      for (let j = 0; j < n; j++) {
        if ((i === 0 && j === 0) || (i === 0 && j === n - 1) || (i === n - 1 && j === 0)) continue;
        for (let dy = -2; dy <= 2; dy++) {
          for (let dx = -2; dx <= 2; dx++) this.por(pos[i]! + dx, pos[j]! + dy, Math.max(Math.abs(dx), Math.abs(dy)) !== 1);
        }
      }
    }
    this.formato(0);
    if (this.versao >= 7) {
      let r = this.versao;
      for (let i = 0; i < 12; i++) r = (r << 1) ^ ((r >>> 11) * 0x1f25);
      const bits = (this.versao << 12) | r;
      for (let i = 0; i < 18; i++) {
        const a = t - 11 + (i % 3);
        const b = Math.floor(i / 3);
        this.por(a, b, bit(bits, i));
        this.por(b, a, bit(bits, i));
      }
    }
  }

  formato(mascara: number) {
    const t = this.tamanho;
    const dados = (FORMATO_M << 3) | mascara;
    let r = dados;
    for (let i = 0; i < 10; i++) r = (r << 1) ^ ((r >>> 9) * 0x537);
    const bits = ((dados << 10) | r) ^ 0x5412;
    for (let i = 0; i <= 5; i++) this.por(8, i, bit(bits, i));
    this.por(8, 7, bit(bits, 6));
    this.por(8, 8, bit(bits, 7));
    this.por(7, 8, bit(bits, 8));
    for (let i = 9; i < 15; i++) this.por(14 - i, 8, bit(bits, i));
    for (let i = 0; i < 8; i++) this.por(t - 1 - i, 8, bit(bits, i));
    for (let i = 8; i < 15; i++) this.por(8, t - 15 + i, bit(bits, i));
    this.por(8, t - 8, true);
  }

  palavras(dados: number[]) {
    const t = this.tamanho;
    let i = 0;
    for (let direita = t - 1; direita >= 1; direita -= 2) {
      if (direita === 6) direita = 5;
      for (let vert = 0; vert < t; vert++) {
        for (let j = 0; j < 2; j++) {
          const x = direita - j;
          const subindo = ((direita + 1) & 2) === 0;
          const y = subindo ? t - 1 - vert : vert;
          if (!this.fixo[y]![x] && i < dados.length * 8) {
            this.m[y]![x] = bit(dados[i >>> 3]!, 7 - (i & 7));
            i++;
          }
        }
      }
    }
  }

  mascarar(mascara: number) {
    for (let y = 0; y < this.tamanho; y++) {
      for (let x = 0; x < this.tamanho; x++) {
        if (!this.fixo[y]![x] && inverte(mascara, x, y)) this.m[y]![x] = !this.m[y]![x];
      }
    }
  }

  penalidade(): number {
    const t = this.tamanho;
    let r = 0;
    const historico = (h: number[], corrida: number) => {
      if (h[0] === 0) corrida += t;
      h.pop();
      h.unshift(corrida);
    };
    const padroes = (h: number[]) => {
      const n = h[1]!;
      const nucleo = n > 0 && h[2] === n && h[3] === n * 3 && h[4] === n && h[5] === n;
      return (nucleo && h[0]! >= n * 4 && h[6]! >= n ? 1 : 0) + (nucleo && h[6]! >= n * 4 && h[0]! >= n ? 1 : 0);
    };
    const linha = (valor: (a: number, b: number) => boolean) => {
      for (let a = 0; a < t; a++) {
        let cor = false;
        let corrida = 0;
        const h = [0, 0, 0, 0, 0, 0, 0];
        for (let b = 0; b < t; b++) {
          if (valor(a, b) === cor) {
            corrida++;
            if (corrida === 5) r += 3;
            else if (corrida > 5) r++;
          } else {
            historico(h, corrida);
            if (!cor) r += padroes(h) * 40;
            cor = valor(a, b);
            corrida = 1;
          }
        }
        if (cor) {
          historico(h, corrida);
          corrida = 0;
        }
        historico(h, corrida + t);
        r += padroes(h) * 40;
      }
    };
    linha((y, x) => this.m[y]![x]!);
    linha((x, y) => this.m[y]![x]!);
    for (let y = 0; y < t - 1; y++) {
      for (let x = 0; x < t - 1; x++) {
        const c = this.m[y]![x];
        if (c === this.m[y]![x + 1] && c === this.m[y + 1]![x] && c === this.m[y + 1]![x + 1]) r += 3;
      }
    }
    const escuros = this.m.reduce((s, l) => s + l.filter(Boolean).length, 0);
    const total = t * t;
    r += (Math.ceil(Math.abs(escuros * 20 - total * 10) / total) - 1) * 10;
    return r;
  }
}

function bytesUtf8(texto: string): number[] {
  return Array.from(new TextEncoder().encode(texto));
}

/** Gera o QR Code do texto (até 2331 bytes). `mascara` fixa a máscara (só para teste); senão escolhe a de menor penalidade. */
export function gerarQr(texto: string, opcoes: { versao?: number; mascara?: number } = {}): QrCode {
  const dados = bytesUtf8(texto);
  let versao = opcoes.versao ?? 0;
  if (!versao) {
    for (let v = 1; v <= 40; v++) {
      const bitsContagem = v <= 9 ? 8 : 16;
      if (4 + bitsContagem + dados.length * 8 <= palavrasDeDados(v) * 8) {
        versao = v;
        break;
      }
    }
    if (!versao) throw new Error("Texto longo demais para um QR Code.");
  }
  const capacidade = palavrasDeDados(versao) * 8;
  const bits: number[] = [];
  const por = (valor: number, n: number) => { for (let i = n - 1; i >= 0; i--) bits.push((valor >>> i) & 1); };
  por(0b0100, 4);
  por(dados.length, versao <= 9 ? 8 : 16);
  dados.forEach((b) => por(b, 8));
  if (bits.length > capacidade) throw new Error("Texto longo demais para esta versão.");
  por(0, Math.min(4, capacidade - bits.length));
  por(0, (8 - (bits.length % 8)) % 8);
  for (let p = 0xec; bits.length < capacidade; p ^= 0xec ^ 0x11) por(p, 8);
  const palavras: number[] = [];
  for (let i = 0; i < bits.length; i += 8) palavras.push(bits.slice(i, i + 8).reduce((s, b) => (s << 1) | b, 0));

  const final = comCorrecao(palavras, versao);
  const base = new Matriz(versao);
  base.padroes();
  base.palavras(final);

  const montar = (mascara: number) => {
    const q = new Matriz(versao);
    q.m.forEach((l, y) => l.forEach((_, x) => { q.m[y]![x] = base.m[y]![x]!; q.fixo[y]![x] = base.fixo[y]![x]!; }));
    q.mascarar(mascara);
    q.formato(mascara);
    return q;
  };
  let mascara = opcoes.mascara ?? -1;
  if (mascara < 0) {
    let menor = Infinity;
    for (let k = 0; k < 8; k++) {
      const p = montar(k).penalidade();
      if (p < menor) {
        menor = p;
        mascara = k;
      }
    }
  }
  const q = montar(mascara);
  return { versao, mascara, tamanho: q.tamanho, modulos: q.m };
}

/** Caminho SVG (um retângulo por módulo escuro), com margem de 4 módulos. */
export function caminhoQr(qr: QrCode, margem = 4): { d: string; lado: number } {
  const partes: string[] = [];
  qr.modulos.forEach((l, y) => l.forEach((escuro, x) => { if (escuro) partes.push(`M${x + margem} ${y + margem}h1v1h-1z`); }));
  return { d: partes.join(""), lado: qr.tamanho + margem * 2 };
}
