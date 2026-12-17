"""Leitura por código de autos judiciais em geral: PJe, e-SAJ, eproc, Projudi e PDFs compilados.

Aceita um PDF único (autos integrais ou peça avulsa), Markdown, texto, imagem ou uma pasta com peças.
Usa Poppler (`pdftotext`/`pdfinfo`/`pdftoppm`) quando disponível e faz fallback automático para PyMuPDF.
Nada neste módulo chama modelos de IA.
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import tempfile
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import ids_estaveis

IMAGENS = {".png", ".jpg", ".jpeg"}
TEXTOS = {".md", ".txt"}
MIN_TEXTO_PAGINA = 40      # página de PDF com menos letras que isso é tratada como imagem
MAX_BLOCO = 1500           # bloco maior é dividido em frases

# --- Delimitadores PJe ---
CABECALHO_PJE = re.compile(r"^\s*Documento\s+id\s+(\d+)\s*[-–]\s*(.+?)\s*$", re.I)
RODAPE_PJE = re.compile(r"Num\.\s*(\d+)\s*[-–]\s*P[áa]g\.\s*\d+", re.I)
ASSINATURA_ELETRONICA = re.compile(
    r"\bassinado (?:eletronicamente|digitalmente) por[ \t]*:?[ \t]*"
    r"([^\W\d_]+(?:[ \t'-]+[^\W\d_]+){1,14}?)(?=[ \t]*(?:$|[,:(\d]|[-–] |em \d|Num\.))", re.I | re.M)
LIXO_PJE = re.compile(
    r"Assinado eletronicamente por:|^\s*https?://pje\S*\s*$|^\s*Número do documento: \d+\s*$|Num\. \d+ - Pág\. \d+"
)

# --- Delimitadores e-SAJ / eproc / Projudi / autos em geral ---
LIXO_ESAJ = re.compile(
    r"Este documento é cópia do original,?\s+assinado digitalmente|"
    r"Para conferir o original, acesse o site https?://esaj\S*|"
    r"^\s*fls\.\s*\d+\s*$",
    re.I,
)
LIXO_EPROC = re.compile(
    r"^\s*Evento\s+\d+,\s+[\w\s/-]+,\s+P[áa]gina\s+\d+\s*$|"
    r"Confer[êe]ncia de documento digital disponível no endereço|"
    r"^\s*Assinado eletronicamente via eproc",
    re.I,
)
EVENTO_EPROC = re.compile(r"^\s*(?:Processo\s+[^,]+,\s*)?Evento\s+(\d+)\s*[-–,]\s*(.+?)(?:,\s*P[áa]gina\s+\d+)?\s*$", re.I)
CABECALHO_ESAJ_FLS = re.compile(r"protocolad[oa]\s+em\s+(\d{2}/\d{2}/\d{4})|liberado nos autos em\s+(\d{2}/\d{2}/\d{4})", re.I)

# Aberturas típicas de peça em autos compilados sem índice estruturado (e-SAJ, Projudi, PDFs mesclados)
ABERTURA_PECA_GENERICA = re.compile(
    r"^(?:\s*EXCELENT[ÍI]SSIM[OA]\s+SENHOR(?:\(A\))?|"
    r"\s*AO\s+JU[ÍI]ZO\s+DA\s+\d|"
    r"\s*MM\.?\s+JUIZ|"
    r"\s*ILUSTR[ÍI]SSIM[OA]\s+SENHOR|"
    r"\s*(?:PETI[ÇC][ÃA]O\s+INICIAL|CONTESTA[ÇC][ÃA]O|R[ÉE]PLICA|IMPUGNA[ÇC][ÃA]O\s+[ÀA]\s+CONTESTA[ÇC][ÃA]O|"
    r"SENTEN[ÇC]A|DECIS[ÃA]O(?:\s+INTERLOCUT[ÓO]RIA)?|DESPACHO|AC[ÓO]RD[ÃA]O|"
    r"APELA[ÇC][ÃA]O|CONTRARRAZ[ÕO]ES|AGRAVO\s+DE\s+INSTRUMENTO|EMBARGOS\s+DE\s+DECLARA[ÇC][ÃA]O|"
    r"PROCURA[ÇC][ÃA]O|CERTID[ÃA]O|LAUDO\s+PERICIAL|PARECER\s+T[ÉE]CNICO)\s*$)",
    re.I,
)
CABECALHO_TRIBUNAL = re.compile(r"PODER\s+JUDICI[ÁA]RIO|TRIBUNAL\s+DE\s+JUSTI[ÇC]A|JUSTI[ÇC]A\s+FEDERAL|TRIBUNAL\s+REGIONAL", re.I)

PAGINA_N = re.compile(r"^\s*P[áa]gina\s+\d+\s+(?:de|/)\s+\d+\s*$", re.I)
LINHA_CAPA = re.compile(r"^\s*(\d{9,12})\s+(\d{2}/\d{2}/\d{4})\s+\d{2}:\d{2}\s*(.*)$")
POLOS = ("Polo ativo", "Polo passivo", "Interno", "Outros participantes", "Terceiro")
INICIO_ITEM = re.compile(r"^\s*(?:\d{1,3}[.)]|[IVXLC]{1,6}[.)]|[a-z][.)]|[ivx]{1,4}[.)]|[•\-–])\s+\S")
ABREVIATURA = re.compile(
    r"\b(?:n|nº|art|arts|fl|fls|p|pp|inc|cf|ex|dr|dra|sr|sra|min|rel|des|proc|doc|docs|id|ids|tel|av|ed|vol|cap)\.$",
    re.I,
)
FAIXA_MINIMA = 20
FIM_FRASE = re.compile(r"[.!?:;][\"”’)\]]*$")
_REPAROS_PDF: dict[str, tuple[tempfile.TemporaryDirectory, Path]] = {}


def _pymupdf():
    try:
        import pymupdf
    except ImportError:
        import fitz as pymupdf  # nome usado nas versões iniciais da série 1.24
    return pymupdf


def extrator_pdf_disponivel() -> str | None:
    """Informa qual extrator de PDF está disponível ('poppler', 'pymupdf' ou None)."""
    if _usar_poppler():
        return "poppler"
    try:
        _pymupdf()
        return "pymupdf"
    except ImportError:
        return None


def _usar_poppler() -> bool:
    return bool(shutil.which("pdftotext") and shutil.which("pdfinfo") and shutil.which("pdftoppm"))


def verificar_classe_criminal(capa: str) -> str | None:
    """Detecta classe criminal na capa e devolve aviso amigável (sem bloquear o advogado)."""
    m = re.search(r"^\s*Classe(?: judicial)?\s*:\s*(.+)$", capa, re.M | re.I)
    classe = m.group(1).strip() if m else ""
    codigo = re.search(r"^\s*(?:Código (?:da classe|TPU)|Classe (?:processual|judicial)?\s*\(?código\)?)\s*:\s*(\d+)", capa, re.M | re.I)
    codigos = [codigo.group(1)] if codigo else []
    codigos += re.findall(r"\((\d+)\)", classe)
    if classe.isdigit():
        codigos.append(classe)
    inicial = re.match(r"(\d+)\s*[-–]", classe)
    if inicial:
        codigos.append(inicial.group(1))
    tpu_path = Path(__file__).with_name("tpu_criminais.json")
    tpu = json.loads(tpu_path.read_text(encoding="utf-8"))["classes"] if tpu_path.exists() else {}
    normal = unicodedata.normalize("NFKD", classe).encode("ascii", "ignore").decode().lower()
    criminal = any(c in tpu for c in codigos) or re.search(
        r"criminal|criminais|habeas corpus|acao penal|inquerito|execucao penal|execucao da pena|prisao|liberdade provisoria|queixa.crime|termo circunstanciado",
        normal,
    )
    if criminal:
        return (
            f"Aviso: a classe detectada ({classe or tpu.get(codigos[0], 'criminal')}) parece criminal. "
            "Este modelo foi validado principalmente em processos cíveis e administrativos; confira o resultado com atenção redobrada."
        )
    return None


def validar_entrada(entrada: Path) -> list[str]:
    """Verifica pré-requisitos de extração e devolve eventuais avisos (ex.: classe criminal)."""
    avisos: list[str] = []
    arquivos = sorted(entrada.rglob("*")) if entrada.is_dir() else [entrada]
    pdfs = [a for a in arquivos if a.is_file() and a.suffix.lower() == ".pdf"]
    if pdfs and extrator_pdf_disponivel() is None:
        raise RuntimeError(
            "Nenhum extrator de PDF encontrado. Instale o Poppler (pdftotext/pdfinfo/pdftoppm) "
            "ou rode `pip install pymupdf`."
        )
    for arquivo in pdfs:
        capa = _texto_primeiras_paginas(arquivo, 2)
        aviso = verificar_classe_criminal(capa)
        if aviso:
            avisos.append(aviso)
    for arquivo in arquivos:
        if arquivo.is_file() and arquivo.suffix.lower() in TEXTOS:
            aviso = verificar_classe_criminal(arquivo.read_text(encoding="utf-8", errors="replace")[:4000])
            if aviso:
                avisos.append(aviso)
    return avisos


def sha256(caminho: Path) -> str:
    return hashlib.sha256(caminho.read_bytes()).hexdigest()


def normalizar(texto: str) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", texto)).strip().lower()


# ---------------------------------------------------------------- páginas

def _texto_primeiras_paginas(arquivo: Path, limite: int = 2) -> str:
    if _usar_poppler():
        r = subprocess.run(["pdftotext", "-f", "1", "-l", str(limite), str(arquivo), "-"],
                           capture_output=True, encoding="utf-8", errors="replace")
        if r.returncode == 0:
            return r.stdout
    with _pymupdf().open(str(arquivo)) as doc:
        return "\n".join(doc[i].get_text("text") for i in range(min(limite, len(doc))))


def _paginas_pdf(arquivo: Path, pasta_imagens: Path, converter_tudo: bool = True) -> list[dict]:
    partes = _texto_das_paginas(arquivo)
    origem = str(_pdf_para_renderizar(arquivo))
    paginas = []
    for n, texto in enumerate(partes, 1):
        limpo = "\n".join(_linhas_uteis(texto))
        sem_texto = sum(c.isalpha() for c in limpo) < MIN_TEXTO_PAGINA
        paginas.append({
            "arquivo": arquivo.name, "pagina": n, "texto": texto, "imagem": None,
            "em_imagem": sem_texto, "origem": origem,
        })
    if converter_tudo:
        converter([p for p in paginas if p["em_imagem"]], pasta_imagens)
    return paginas


def _texto_das_paginas_pymupdf(arquivo: Path) -> list[str]:
    with _pymupdf().open(str(arquivo)) as doc:
        return [page.get_text("text") for page in doc]


def _texto_das_paginas(arquivo: Path) -> list[str]:
    if not _usar_poppler():
        return _texto_das_paginas_pymupdf(arquivo)

    def faixa(caminho: Path, inicio: int, fim: int) -> list[str]:
        cmd = ["pdftotext", "-layout"] + (["-f", str(inicio), "-l", str(fim)] if fim else []) + [str(caminho), "-"]
        r = subprocess.run(cmd, capture_output=True, check=True)
        if b"Failed to create page" in r.stderr:
            detalhe = r.stderr.decode("utf-8", "replace").strip().replace("\n", " ")
            raise ValueError(f"PDF incompleto na extração: {caminho.name}; {detalhe}")
        partes = r.stdout.decode("utf-8", "replace").split("\f")
        if partes and not partes[-1]:
            partes.pop()
        esperado = fim - inicio + 1 if fim else total
        if esperado and len(partes) != esperado:
            raise ValueError(f"Extração incompleta de {caminho.name}")
        return partes

    total = _total_paginas(arquivo)

    def extrair(caminho: Path) -> list[str]:
        if total < 2 * FAIXA_MINIMA:
            return faixa(caminho, 1, 0)
        tamanho = max(FAIXA_MINIMA, -(-total // 8))
        faixas = [(i, min(i + tamanho - 1, total)) for i in range(1, total + 1, tamanho)]
        with ThreadPoolExecutor(max_workers=8) as pool:
            pedacos = list(pool.map(lambda f: faixa(caminho, *f), faixas))
        return [texto for pedaco in pedacos for texto in pedaco]

    try:
        return extrair(arquivo)
    except (ValueError, subprocess.CalledProcessError) as falha:
        if not arquivo.is_file():
            raise
        reparado, quantidade = _reparar_anotacoes_invalidas(arquivo.read_bytes())
        if reparado is None:
            try:
                return _texto_das_paginas_pymupdf(arquivo)
            except ImportError:
                raise falha
        temporario = tempfile.TemporaryDirectory(prefix="mapa-pdf-reparado-")
        copia = Path(temporario.name) / arquivo.name
        try:
            copia.write_bytes(reparado)
            if _total_paginas(copia) != total:
                raise ValueError(f"PDF incompleto após reparar anotações: {arquivo.name}") from falha
            paginas = extrair(copia)
        except Exception:
            temporario.cleanup()
            raise
        _REPAROS_PDF[str(arquivo.resolve())] = (temporario, copia)
        print(f"PDF reparado em cópia temporária: {quantidade} referência(s) de anotação inválida(s) removida(s); {arquivo.name}")
        return paginas


def _pdf_para_renderizar(arquivo: Path) -> Path:
    reparo = _REPAROS_PDF.get(str(arquivo.resolve()))
    return reparo[1] if reparo else arquivo


def _reparar_anotacoes_invalidas(dados: bytes) -> tuple[bytes | None, int]:
    cabecalho_objeto = re.compile(rb"(?m)^(\d+)\s+(\d+)\s+obj\b")
    tipo_pagina = re.compile(rb"/Type\s*/Page(?!s)\b")
    referencia_anotacoes = re.compile(rb"/Annots\s+(\d+)\s+(\d+)\s+R\b")
    inicio_stream = re.compile(rb"\bstream(?:\r\n|\r|\n)")

    objetos: dict[tuple[int, int], tuple[bytes, bool]] = {}
    cabecalhos = list(cabecalho_objeto.finditer(dados))
    for cabecalho in cabecalhos:
        fim = dados.find(b"endobj", cabecalho.end())
        if fim < 0:
            continue
        corpo = dados[cabecalho.end():fim]
        stream = inicio_stream.search(corpo)
        objetos[(int(cabecalho.group(1)), int(cabecalho.group(2)))] = (
            corpo[:stream.start()] if stream else corpo,
            stream is not None,
        )

    alteracoes = []
    for cabecalho in cabecalhos:
        fim = dados.find(b"endobj", cabecalho.end())
        if fim < 0:
            continue
        corpo = dados[cabecalho.end():fim]
        if inicio_stream.search(corpo) or not tipo_pagina.search(corpo):
            continue
        anotacoes = referencia_anotacoes.search(corpo)
        if not anotacoes:
            continue
        alvo = objetos.get((int(anotacoes.group(1)), int(anotacoes.group(2))))
        if not alvo or (not alvo[1] and alvo[0].lstrip()[:1] == b"["):
            continue
        inicio = cabecalho.end() + anotacoes.start()
        fim_ref = cabecalho.end() + anotacoes.end()
        substituto = b"/Annots []" + b" " * (fim_ref - inicio - len(b"/Annots []"))
        if len(substituto) == fim_ref - inicio:
            alteracoes.append((inicio, fim_ref, substituto))

    if not alteracoes:
        return None, 0
    reparado = bytearray(dados)
    for inicio, fim, substituto in alteracoes:
        reparado[inicio:fim] = substituto
    return bytes(reparado), len(alteracoes)


def converter(paginas: list[dict], pasta_imagens: Path) -> None:
    pendentes = [p for p in paginas if p.get("em_imagem") and not p["imagem"]]
    if not pendentes:
        return
    with ThreadPoolExecutor(max_workers=min(8, len(pendentes))) as pool:
        for p, png in zip(pendentes, pool.map(lambda p: _renderizar(Path(p["origem"]), p["pagina"], pasta_imagens), pendentes)):
            p["imagem"] = png


def _total_paginas(arquivo: Path) -> int:
    if _usar_poppler():
        saida = subprocess.run(["pdfinfo", str(arquivo)], capture_output=True).stdout.decode("utf-8", "replace")
        m = re.search(r"^Pages:\s+(\d+)", saida, re.M)
        return int(m.group(1)) if m else 0
    with _pymupdf().open(str(arquivo)) as doc:
        return len(doc)


def _renderizar(arquivo: Path, n: int, pasta: Path) -> str:
    pasta.mkdir(parents=True, exist_ok=True)
    origem = hashlib.sha256(str(arquivo.resolve()).encode()).hexdigest()[:12]
    base = pasta / f"{arquivo.stem}_{origem}_p{n:04d}"
    if _usar_poppler():
        resultado = subprocess.run(
            ["pdftoppm", "-f", str(n), "-l", str(n), "-png", "-singlefile", "-scale-to", "1400", str(arquivo), str(base)],
            capture_output=True,
        )
        if resultado.returncode == 0 and Path(f"{base}.png").is_file():
            return f"{base}.png"
    with _pymupdf().open(str(arquivo)) as doc:
        page = doc[n - 1]
        escala = 1400 / max(page.rect.width, page.rect.height, 1)
        pix = page.get_pixmap(matrix=_pymupdf().Matrix(escala, escala))
        destino = f"{base}.png"
        pix.save(destino)
        return destino


def paginas_de(entrada: Path, pasta_imagens: Path, converter_tudo: bool = True) -> tuple[list[dict], list[dict]]:
    arquivos = sorted(p for p in entrada.rglob("*") if p.is_file()) if entrada.is_dir() else [entrada]
    paginas, lidos = [], []
    for arq in arquivos:
        ext = arq.suffix.lower()
        if ext == ".pdf":
            novas = _paginas_pdf(arq, pasta_imagens, converter_tudo)
        elif ext in TEXTOS:
            partes = arq.read_text(encoding="utf-8", errors="replace").split("\f")
            novas = [{"arquivo": arq.name, "pagina": n, "texto": t, "imagem": None}
                     for n, t in enumerate(partes, 1) if t.strip()]
        elif ext in IMAGENS:
            novas = [{"arquivo": arq.name, "pagina": 1, "texto": "", "imagem": str(arq), "em_imagem": True}]
        else:
            continue
        nome = arq.relative_to(entrada).as_posix() if entrada.is_dir() else arq.name
        lidos.append({"arquivo": nome, "sha256": sha256(arq), "paginas": len(novas)})
        for pagina in novas:
            pagina["arquivo"] = nome
            pagina["arquivo_sha256"] = lidos[-1]["sha256"]
        paginas += novas
    return paginas, lidos


# ---------------------------------------------------------------- peças (PJe + autos em geral)

def _indice_partido(texto: str) -> dict:
    linhas = texto.splitlines()
    inicio = re.compile(r"^\s*(\d{6,10})\s+(\d{2}/\d{2}/\d{4})\s+(.*)$")
    tabela = {}
    for i, linha in enumerate(linhas):
        m = inicio.match(linha)
        if not m or i + 1 >= len(linhas):
            continue
        fim = re.match(r"^\s*(\d+)\s+(\d{2}:\d{2})(?:\s|$)", linhas[i + 1])
        if not fim:
            continue
        celulas = list(re.finditer(r"\S(?:.*?\S)?(?=\s{2,}|$)", m.group(3)))
        if not celulas:
            continue
        movimento = len(celulas) >= 3
        doc = celulas[1 if movimento else 0]
        tipo = celulas[-1]
        offset = m.start(3)
        corte = offset + tipo.start()
        nome_inicio = offset + doc.start()
        info = {"data": m.group(2), "nome_na_capa": doc.group(),
                "tipo_na_capa": tipo.group(), "polo": ""}
        for continuacao in linhas[i + 1:]:
            if inicio.match(continuacao):
                break
            continuacao = re.sub(r"^(\s*\d+\s+\d{2}:\d{2})", lambda x: " " * len(x.group()), continuacao)
            if not continuacao.strip():
                continue
            partes = list(re.finditer(r"\S(?:.*?\S)?(?=\s{2,}|$)", continuacao))
            for c in partes:
                campo = "tipo_na_capa" if c.start() >= corte - 8 else "nome_na_capa"
                if c.start() >= nome_inicio:
                    info[campo] += " " + c.group()
        tabela[m.group(1) + fim.group(1)] = info
    return tabela


def _capa_pje(paginas: list[dict]) -> tuple[str, dict] | None:
    capa, tabela, atual = [], {}, None
    for p in paginas:
        if CABECALHO_PJE.match(p["texto"].lstrip().split("\n", 1)[0]) or RODAPE_PJE.search(p["texto"]):
            break
        capa.append(p["texto"])
        for linha in p["texto"].splitlines():
            m = LINHA_CAPA.match(linha)
            if m:
                linha_capa = m.group(3).strip()
                polo = next((x for x in POLOS if linha_capa.endswith(x)), "")
                resto = [c.strip() for c in re.split(r"\s{2,}", linha_capa[:len(linha_capa) - len(polo)]) if c.strip()]
                atual = {"data": m.group(2), "tipo_na_capa": " ".join(resto), "polo": polo, "nome_na_capa": ""}
                tabela[m.group(1)] = atual
            elif atual is not None and linha.strip():
                celulas = [c.strip() for c in re.split(r"\s{2,}", linha.strip()) if c.strip()]
                if celulas[-1] in POLOS:
                    polo = celulas.pop()
                    atual["polo"] = atual["polo"] or polo
                    if not celulas:
                        continue
                atual["nome_na_capa"] = (atual["nome_na_capa"] + " " + celulas[0]).strip()
                if len(celulas) > 1:
                    atual["tipo_na_capa"] = (atual["tipo_na_capa"] + " " + " ".join(celulas[1:])).strip()
    else:
        return None
    texto = "\n".join(capa)
    tabela.update(_indice_partido(texto))
    return texto, tabela


def _detectar_abertura_generica(pag: dict) -> tuple[str, str] | None:
    """Detecta abertura de nova peça em autos não-PJe (eproc, e-SAJ, Projudi, PDF compilado)."""
    linhas = [l.strip() for l in pag["texto"].splitlines() if l.strip()]
    if not linhas:
        return None
    topo = linhas[:8]
    # 1. eproc: "Evento 12, SENT1, Página 1"
    for l in topo[:3]:
        m = EVENTO_EPROC.match(l)
        if m:
            return f"eproc:{m.group(1)}:{normalizar(m.group(2))}", f"Evento {m.group(1)} - {m.group(2).strip()}"
    # 2. Abertura explícita de peça ou cabeçalho de tribunal + título de decisão/petição
    cab_tribunal = any(CABECALHO_TRIBUNAL.search(l) for l in topo[:4])
    for l in topo[:6]:
        if ABERTURA_PECA_GENERICA.match(l):
            rotulo = re.sub(r"\s+", " ", l)[:70]
            return f"abertura:{pag['arquivo']}:{pag['pagina']}", rotulo
        if cab_tribunal and re.match(r"^(SENTEN[ÇC]A|DECIS[ÃA]O|DESPACHO|AC[ÓO]RD[ÃA]O|CERTID[ÃA]O|ATA DE AUDI[ÊE]NCIA)\b", l, re.I):
            return f"tribunal:{pag['arquivo']}:{pag['pagina']}", re.sub(r"\s+", " ", l)[:70]
    return None


def _extrair_data_esaj(pag: dict) -> str:
    m = CABECALHO_ESAJ_FLS.search(pag["texto"])
    return (m.group(1) or m.group(2) or "") if m else ""


def _separar_pecas_geral(paginas: list[dict]) -> tuple[str, list[dict]]:
    """Separa peças quando o PDF não segue o formato PJe (e-SAJ, eproc, Projudi, autos compilados ou pasta)."""
    # PDF único fora do PJe: tenta segmentar por eproc ou aberturas de peça quando tiver mais de 1 página.
    pecas = []
    capa_candidata = "\n".join(p["texto"] for p in paginas[:2])
    aberturas = [_detectar_abertura_generica(p) for p in paginas]
    tem_eproc = any(d and d[0].startswith("eproc:") for d in aberturas)

    for p, det in zip(paginas, aberturas):
        nova_chave = None
        novo_nome = Path(p["arquivo"]).stem
        if det and (not tem_eproc or det[0].startswith("eproc:")):
            nova_chave, novo_nome = det
        data = _extrair_data_esaj(p)
        if not tem_eproc and not nova_chave and pecas and data and pecas[-1]["data"] and data != pecas[-1]["data"]:
            nova_chave = f"esaj:{p['pagina']}"
        if not pecas or (nova_chave and pecas[-1]["chave"] != nova_chave):
            pecas.append({
                "ordem": len(pecas) + 1, "chave": nova_chave or f"arquivo:{p['arquivo']}:1", "id_pje": None,
                "arquivo": p["arquivo"], "nome": novo_nome, "tipo_na_capa": "", "polo": "",
                "data": data, "paginas": [p],
            })
        else:
            pecas[-1]["paginas"].append(p)
            if data and not pecas[-1]["data"]:
                pecas[-1]["data"] = data
    return capa_candidata, pecas


def separar_pecas(paginas: list[dict]) -> tuple[str, list[dict]]:
    """Agrupa páginas em peças: PJe pelo ID do documento; fora do PJe, eproc/e-SAJ/autos compilados/arquivos."""
    arquivos = {}
    for pag in paginas:
        arquivos.setdefault(pag["arquivo"], []).append(pag)
    if len(arquivos) > 1:
        todas = []
        for grupo in arquivos.values():
            _, do_arquivo = separar_pecas(grupo)
            for peca in do_arquivo:
                peca["ordem"] = len(todas) + 1
                todas.append(peca)
        return "\n".join(p["texto"] for p in paginas[:2]), todas

    indice = _capa_pje(paginas)
    if indice is None:
        return _separar_pecas_geral(paginas)
    capa, tabela = indice

    pecas: list[dict] = []
    for p in paginas:
        primeira = p["texto"].lstrip().split("\n", 1)[0]
        cab = CABECALHO_PJE.match(primeira)
        rod = RODAPE_PJE.search(p["texto"])
        id_pje = cab.group(1) if cab else rod.group(1) if rod else None
        if id_pje is None and capa and not pecas:
            continue
        chave = id_pje or f"arquivo:{p['arquivo']}"
        if not pecas or pecas[-1]["chave"] != chave:
            if id_pje is None and pecas and pecas[-1]["arquivo"] == p["arquivo"] and pecas[-1]["id_pje"]:
                chave = pecas[-1]["chave"]
            else:
                info = tabela.get(id_pje or "", {})
                pecas.append({
                    "ordem": len(pecas) + 1, "chave": chave, "id_pje": id_pje, "arquivo": p["arquivo"],
                    "nome": (cab.group(2) if cab else info.get("nome_na_capa") or Path(p["arquivo"]).stem),
                    "tipo_na_capa": info.get("tipo_na_capa", ""), "polo": info.get("polo", ""),
                    "data": info.get("data", ""), "paginas": [],
                })
        pecas[-1]["paginas"].append(p)
    return capa, pecas


# ---------------------------------------------------------------- blocos

def _linhas_uteis(texto: str, repetidas: set[str] = frozenset()) -> list[str]:
    linhas = []
    for linha in texto.splitlines():
        limpa = RODAPE_PJE.sub("", linha)
        if limpa.strip() or not linha.strip():
            linhas.append(limpa)
    return [
        l for l in linhas
        if not LIXO_PJE.search(l)
        and not LIXO_ESAJ.search(l)
        and not LIXO_EPROC.search(l)
        and not EVENTO_EPROC.match(l)
        and not CABECALHO_PJE.match(l)
        and not PAGINA_N.match(l)
        and l.strip() not in repetidas
    ]


def _repetidas(peca: dict) -> set[str]:
    contagem: dict[str, int] = {}
    for pag in peca["paginas"]:
        # Sem a certificação do sistema, o timbre do escritório passa a ocupar as bordas da página.
        linhas = [l.strip() for l in _linhas_uteis(pag["texto"]) if l.strip()]
        for linha in set(linhas[:2] + linhas[-2:]):
            contagem[linha] = contagem.get(linha, 0) + 1
    minimo = max(3, len(peca["paginas"]) // 2)
    # Frase curta e completa que fecha várias páginas, como “Resposta: Sim.”, é conteúdo; avisos de rodapé são mais longos.
    return {l for l, n in contagem.items() if n >= minimo and len(l) <= 120 and not (len(l) <= 20 and FIM_FRASE.search(l))}


def _blocos_da_pagina(texto: str, repetidas: set[str] = frozenset()) -> list[tuple[str, str]]:
    linhas = _linhas_uteis(texto, repetidas)
    cheias = [i for i, l in enumerate(linhas) if l.strip()]
    if not cheias:
        return []
    margem = min(len(l) - len(l.lstrip()) for l in (linhas[i] for i in cheias))
    blocos, atual, brancos = [], [], 0
    for linha in linhas:
        if not linha.strip():
            brancos += 1
            continue
        recuo = len(linha) - len(linha.lstrip())
        anterior = atual[-1] if atual else ""
        fim = bool(FIM_FRASE.search(anterior.strip())) and not ABREVIATURA.search(anterior.strip())
        novo = bool(atual) and (
            brancos >= 2
            or INICIO_ITEM.match(linha)
            or linha.lstrip().startswith("#")
            or (brancos == 1 and (fim or _titulo(anterior) != _titulo(linha.strip())
                                  or max(len(anterior), len(linha.strip())) > 160))
            or (brancos == 0 and recuo > margem + 3 and fim)
        )
        if novo:
            blocos.append(" ".join(atual))
            atual = []
        atual.append(re.sub(r"\s+", " ", linha.strip()))
        brancos = 0
    if atual:
        blocos.append(" ".join(atual))
    return [(b, "") for b in blocos if sum(c.isalnum() for c in b) >= 3]


def _titulo(bloco: str) -> bool:
    letras = [c for c in bloco if c.isalpha()]
    return len(bloco) <= 120 and len(letras) >= 4 and sum(c.isupper() for c in letras) > 0.8 * len(letras)


def _dividir(bloco: str) -> list[str]:
    if len(bloco) <= MAX_BLOCO:
        return [bloco]
    partes, atual = [], ""
    for frase in re.split(r"(?<=[.!?;])\s+(?=[A-ZÁÉÍÓÚÂÊÔÃÕÇ0-9\"“(])", bloco):
        if atual and len(atual) + len(frase) > MAX_BLOCO and not ABREVIATURA.search(atual):
            partes.append(atual)
            atual = ""
        atual = (atual + " " + frase).strip()
    if atual:
        partes.append(atual)
    finais = []
    for parte in partes:
        while len(parte) > 2 * MAX_BLOCO:
            corte = parte.rfind(" ", 0, MAX_BLOCO)
            corte = corte if corte > 0 else MAX_BLOCO
            finais.append(parte[:corte])
            parte = parte[corte:].strip()
        finais.append(parte)
    return finais


def signatarios(peca: dict) -> list[str]:
    nomes = []
    for campo in ("signatarios", "signatario", "assinaturas", "assinatura"):
        valor = peca.get(campo)
        for nome in valor if isinstance(valor, list) else [valor]:
            if isinstance(nome, dict):
                nome = nome.get("nome") or nome.get("signatario")
            if isinstance(nome, str) and nome.strip():
                nomes.append(" ".join(nome.split()))
    return nomes


def blocos_das_pecas(pecas: list[dict]) -> list[dict]:
    blocos: list[dict] = []
    for peca in pecas:
        secao, da_peca, repetidas = "", [], _repetidas(peca)
        # Guarde só os nomes antes de descartar os rodapés repetidos e os dados de certificação.
        nomes = [m.group(1) for pag in peca["paginas"] for m in ASSINATURA_ELETRONICA.finditer(pag["texto"])]
        if nomes:
            peca["signatarios"] = list(dict.fromkeys(signatarios(peca) + nomes))
        for pag in peca["paginas"]:
            for i, (texto, _) in enumerate(_blocos_da_pagina(pag["texto"], repetidas)):
                if i == 0 and texto[:1].islower():
                    anterior = da_peca[-1] if da_peca else None
                    if (anterior and anterior["pagina"] + 1 == pag["pagina"]
                            and not _titulo(anterior["texto"]) and not FIM_FRASE.search(anterior["texto"])):
                        anterior["texto"] += " " + texto
                        continue
                da_peca.append({"pagina": pag["pagina"], "arquivo": pag["arquivo"], "texto": texto})
        for b in da_peca:
            if _titulo(b["texto"]):
                secao = b["texto"]
            for parte in _dividir(b["texto"]):
                blocos.append({
                    "id": f"B{len(blocos) + 1:05d}", "peca": peca["ordem"], "arquivo": b["arquivo"],
                    "pagina": b["pagina"], "secao": "" if _titulo(parte) else secao, "titulo": _titulo(parte),
                    "texto": parte,
                })
    base = {
        "execucao": {"arquivos": [{"arquivo": p["arquivo"], "sha256": p["paginas"][0].get("arquivo_sha256", "")}
                                  for p in pecas]},
        "pecas": [p | {"pagina_inicial": p["paginas"][0]["pagina"]} for p in pecas],
        "blocos": blocos,
    }
    if any(not p.get("id_pje") and not p["paginas"][0].get("arquivo_sha256") for p in pecas):
        raise ValueError("Peça sem ID PJe exige SHA-256 do arquivo de origem")
    ids_estaveis.estabilizar_blocos(base)
    return base["blocos"]


def conferir_literal(blocos: list[dict], pecas: list[dict]) -> list[str]:
    def compacto(texto):
        return re.sub(r"\s+", "", normalizar(texto))

    paginas = {}
    for peca in pecas:
        repetidas = _repetidas(peca)
        textos = [compacto("\n".join(_linhas_uteis(p["texto"], repetidas))) for p in peca["paginas"]]
        for i, p in enumerate(peca["paginas"]):
            paginas[(p["arquivo"], p["pagina"])] = (textos[i], textos[i + 1] if i + 1 < len(textos) else "")
    falhas = []
    for b in blocos:
        atual, seguinte = paginas.get((b["arquivo"], b["pagina"]), ("", ""))
        trecho = compacto(b["texto"])
        # A transcrição deve ser contínua e começar na página atribuída.
        inicio = (atual + seguinte).find(trecho)
        if not trecho or not 0 <= inicio < len(atual):
            falhas.append(b["id"])
    return falhas


# ---------------------------------------------------------------- datas

MESES = {m: i for i, m in enumerate(
    "janeiro fevereiro março abril maio junho julho agosto setembro outubro novembro dezembro".split(), 1)}
MESES["marco"] = 3
_MES = "|".join(MESES)
DATA_NUM = re.compile(r"(?<![\d/.\-])(\d{1,2})(?:[/.]|\s?-\s?)(\d{1,2})(?:[/.]|\s?-\s?)(\d{4}|\d{2})(?![\d/])")
DATA_EXT = re.compile(rf"(?:(\d{{1,2}})º?\s+de\s+)?({_MES})\s+de\s+(\d{{4}})", re.I)


def data_iso(data: str) -> str:
    """Data da peça em AAAA-MM-DD, preservando datas parciais."""
    m = re.match(r"(\d{2})/(\d{2})/(\d{4})", data or "")
    return f"{m[3]}-{m[2]}-{m[1]}" if m else (data or "")


def posterior(peca: dict, referencia: dict) -> bool:
    a, b = data_iso(peca.get("data")), data_iso(referencia.get("data"))
    if a and b and a != b:
        return a > b
    return peca["ordem"] > referencia["ordem"]


def datas(texto: str) -> list[str]:
    achadas = []
    for m in DATA_NUM.finditer(texto):
        d, mes, a = int(m.group(1)), int(m.group(2)), int(m.group(3))
        a += 2000 if a < 50 else 1900 if a < 100 else 0
        if 1 <= d <= 31 and 1 <= mes <= 12 and 1900 <= a <= 2100:
            achadas.append((m.start(), f"{a:04d}-{mes:02d}-{d:02d}"))
    for m in DATA_EXT.finditer(texto):
        mes, a = MESES[m.group(2).lower()], int(m.group(3))
        if 1900 <= a <= 2100:
            achadas.append((m.start(), f"{a:04d}-{mes:02d}" + (f"-{int(m.group(1)):02d}" if m.group(1) else "")))
    vistas, saida = set(), []
    for _, d in sorted(achadas):
        if d not in vistas:
            vistas.add(d)
            saida.append(d)
    return saida


# ---------------------------------------------------------------- autoridades

_NUM = (r"n?\.?[ºo°]?\.?\s*(\d[\d.]*\d|\d)"
        r"(?:\s*/\s*(\d{4}|\d{2})\b|,?\s+de\s+\d{1,2}º?\s+de\s+\w+\s+de\s+(\d{4})"
        r"|(?:,\s*(?:de\s+)?|\s+de\s+)\d{1,2}[./]\d{1,2}[./](\d{4})\b|,\s*de\s+(\d{4})(?![\d/.]))?")
PROJETO = re.compile(r"(?:Projeto\s+de|\bPL)\s*$", re.I)
ESTRANGEIRA = re.compile(
    r"\b(?:Uruguai|uruguai[ao]|Argentin\w*|Paraguai|Chile|Col[ôo]mbia|Canad[áa]|Estados\s+Unidos|EUA|"
    r"norte-american\w*|Dakota|Calif[óo]rnia|Colorado|Portugal|Espanha|It[áa]lia|Fran[çc]a|Alemanha|"
    r"M[ée]xico|Holanda|Su[íi][çc]a|Uni[ãa]o\s+Europeia)\b"
)
NORMAS = [
    ("Lei Complementar", r"Lei\s+Complementar"), ("Decreto-Lei", r"Decreto-?\s?Lei"), ("Lei", r"(?<!-)(?<!- )Lei(?:\s+Federal)?"),
    ("Decreto Legislativo", r"Decreto\s+Legislativo"), ("Decreto", r"Decreto"), ("Medida Provisória", r"Medida\s+Provis[óo]ria|MP"),
    ("Portaria", r"Portaria(?:\s+[A-Z][\w/]*){0,3}"), ("RDC", r"RDC|Resolu[çc][ãa]o\s+(?:da\s+)?(?:de\s+)?Diretoria\s+Colegiada(?:\s*[-–]\s*RDC)?"),
    ("Resolução", r"Resolu[çc][ãa]o(?:\s+[A-Z][\w/]*){0,2}"), ("Instrução Normativa", r"Instru[çc][ãa]o\s+Normativa|IN"),
    ("Súmula", r"S[úu]mula(?:\s+Vinculante)?(?:\s+(?:do\s+)?(?:STJ|STF))?"),
]
JULGADOS = re.compile(
    r"(?<![/\w])(?:(REsp|AREsp|ARE|ADI|ADPF|ADC|AgInt|AgRg|RHC|RMS|IAC|Tema|EREsp)\b\.?\s*(?:n\.?[ºo°]?\.?)?\s*(\d{1,3}(?:\.\d{3})+|\d{1,7})"
    r"|(RE|HC|MS|RO|AC|AI)\b\.?\s*(?:n\.?[ºo°]?\.?)?\s*(\d{1,3}(?:\.\d{3})+|\d{4,7}))"
)
CODIGOS = {
    "Constituição Federal": r"Constitui[çc][ãa]o(?:\s+da\s+Rep[úu]blica|\s+Federal)?(?:\s+de\s+1988)?|\bCF/?(?:88)?\b|\bCRFB\b",
    "Código de Processo Civil": r"C[óo]digo\s+de\s+Processo\s+Civil|\bN?CPC\b",
    "Código Civil": r"C[óo]digo\s+Civil\b",
    "Código de Defesa do Consumidor": r"C[óo]digo\s+de\s+Defesa\s+do\s+Consumidor|\bCDC\b",
    "Código Penal": r"C[óo]digo\s+Penal\b",
    "Código Tributário Nacional": r"C[óo]digo\s+Tribut[áa]rio\s+Nacional|\bCTN\b",
}
POR_EXTENSO = [
    (re.compile(r"Recurso\s+Especial", re.I), "REsp"),
    (re.compile(r"Recurso\s+Extraordin[áa]rio", re.I), "RE"),
    (re.compile(r"Habeas\s+Corpus", re.I), "HC"),
    (re.compile(r"Incidente\s+de\s+Assun[çc][ãa]o\s+de\s+Compet[êe]ncia(?:\s*\(IAC\))?", re.I), "IAC"),
]
_NORMAS = [(nome, re.compile(rf"\b(?:{padrao})\s+{_NUM}")) for nome, padrao in NORMAS]
_CODIGOS = [(nome, re.compile(padrao)) for nome, padrao in CODIGOS.items()]


def _ano(a: str | None) -> str:
    if not a:
        return ""
    return a if len(a) == 4 else ("20" + a if int(a) < 50 else "19" + a)


def _numero(n: str) -> str:
    digitos = n.replace(".", "")
    return f"{int(digitos):,}".replace(",", ".") if digitos.isdigit() and len(digitos) <= 9 else n


ASSINATURA_SEI = re.compile(r"assinado eletronicamente por|hor[áa]rio oficial de Bras[íi]lia", re.I)


def autoridades(texto: str) -> list[tuple[str, str]]:
    achadas, ocupado = [], []
    if ASSINATURA_SEI.search(texto):
        return []
    for nome, padrao in _NORMAS:
        for m in padrao.finditer(texto):
            if any(m.start() < b and a < m.end() for a, b in ocupado):
                continue
            ocupado.append((m.start(), m.end()))
            antes = re.split(r"[.;:!?]\s", texto[max(0, m.start() - 50):m.start()])[-1]
            depois = texto[m.end():m.end() + 40]
            if PROJETO.search(antes) or ESTRANGEIRA.search(antes) or ESTRANGEIRA.match(re.sub(r"^\W*(?:da|do|de)\s+", "", depois)):
                continue
            ano = _ano(m.group(2) or m.group(3) or m.group(4) or m.group(5))
            achadas.append((f"{nome} {_numero(m.group(1))}" + (f"/{ano}" if ano else ""), "norma" if nome != "Súmula" else "súmula"))
    for longo, sigla in POR_EXTENSO:
        texto = longo.sub(sigla, texto)
    for m in JULGADOS.finditer(texto):
        if not any(m.start() < b and a < m.end() for a, b in ocupado):
            achadas.append((f"{m.group(1) or m.group(3)} {_numero(m.group(2) or m.group(4))}", "julgado"))
    for nome, padrao in _CODIGOS:
        if padrao.search(texto):
            achadas.append((nome, "norma"))
    return list(dict.fromkeys(achadas))
