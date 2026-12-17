"""Consulta opcional a uma pasta local de normas em Markdown (MAPA_NORMAS_DIR).

Quando nenhuma pasta local de normas está configurada, devolve lista vazia sem erro:
o Court Record Map continua usando normalmente as transcrições presentes nas próprias peças.
"""
from __future__ import annotations

import os
import re
from functools import lru_cache
from pathlib import Path

TIPOS = {
    "lei": "LEI", "decreto": "DECRETO", "portaria": "PORTARIA", "rdc": "RDC",
    "decreto-lei": "DECRETO_LEI", "lei complementar": "LEI_COMPLEMENTAR",
    "instrução normativa": "IN", "medida provisória": "MP",
}
MAX_TEXTO = 900
MAX_ARTIGOS = 2
_NOME = re.compile(r"^(.+?)\s+([\d.]+)(?:/(\d{4}))?$")
_ARTIGO = re.compile(r"\bart(?:igo|s)?\.?\s*(\d{1,4})\s*[ºo°]?(?:-([A-Z]))?", re.I)


def _base() -> Path | None:
    caminho = os.environ.get("MAPA_NORMAS_DIR", "").strip()
    if not caminho:
        return None
    p = Path(caminho).expanduser()
    return p if p.is_dir() else None


@lru_cache(maxsize=None)
def _pastas(base_str: str) -> list[Path]:
    base = Path(base_str)
    return [p for p in base.rglob("*") if p.is_dir()] if base.is_dir() else []


def arquivo(nome: str) -> Path | None:
    base = _base()
    if not base:
        return None
    m = _NOME.match(nome)
    if not m or m.group(1).lower() not in TIPOS or not m.group(3):
        return None
    prefixo = f"{TIPOS[m.group(1).lower()]}_{m.group(2).replace('.', '')}_{m.group(3)}"
    for pasta in _pastas(str(base)):
        if pasta.name == prefixo or pasta.name.startswith(prefixo + "_"):
            textos = sorted(pasta.glob("*.md"), key=lambda a: (not re.search(r"consolidad|compilad", a.name, re.I), a.name))
            if textos:
                return textos[0]
    return None


@lru_cache(maxsize=None)
def _texto(caminho: Path) -> str:
    bruto = caminho.read_text(encoding="utf-8", errors="replace")
    bruto = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", bruto)
    return re.sub(r"[ \t]+", " ", re.sub(r"<[^>]+>", " ", bruto))


def artigo(caminho: Path, numero: str) -> str:
    texto = _texto(caminho)
    m = re.match(r"(\d+)(?:-([A-Z]))?", numero)
    if not m:
        return ""
    n, letra = m.groups()
    inicio = re.search(rf"(?m)^[\s*#]*Art\.\s*{n}\s*[ºo°]?{'-' + letra if letra else '(?!-[A-Z])'}[\s.]", texto)
    if not inicio:
        return ""
    fim = re.search(r"(?m)^[\s*#]*Art\.\s*\d|^\s*#{2,}\s", texto[inicio.end():])
    corpo = texto[inicio.start(): inicio.end() + fim.start() if fim else len(texto)]
    corpo = re.sub(r"\s*\n\s*", " ", corpo).strip(" *#")
    return corpo if len(corpo) <= MAX_TEXTO else corpo[:MAX_TEXTO] + " […]"


def artigos_citados(nome: str, textos: list[str]) -> list[str]:
    m = _NOME.match(nome)
    if not m:
        return []
    numero = re.compile(rf"(?<![\d.]){re.escape(m.group(2))}(?!\d)|(?<![\d.]){m.group(2).replace('.', '')}(?!\d)")
    contagem: dict[str, int] = {}
    for texto in textos:
        for achado in numero.finditer(texto):
            antes = list(_ARTIGO.finditer(texto[max(0, achado.start() - 80):achado.start()]))[-1:]
            antes = [a for a in antes if re.fullmatch(r"[^.;:]*\bd[aoe]s?\b[^.;:]*", texto[max(0, achado.start() - 80):achado.start()][a.end():])]
            depois = [a for a in [_ARTIGO.search(texto[achado.end():achado.end() + 40])]
                      if a and re.fullmatch(r"(?:/\d{2,4})?\s*,?\s*(?:em seu |no |nos |em seus )?", texto[achado.end():achado.end() + a.start()])]
            for a in antes + depois:
                chave = a.group(1) + (f"-{a.group(2)}" if a.group(2) else "")
                contagem[chave] = contagem.get(chave, 0) + 1
    return sorted(contagem, key=lambda k: -contagem[k])


def trechos(nome: str, textos: list[str], data_da_peca: str = "") -> list[dict]:
    caminho = arquivo(nome)
    if not caminho:
        return []
    base = _base()
    versao = re.search(r"(20\d{2})(\d{2})(\d{2})", caminho.name)
    versao = "-".join(versao.groups()) if versao else ""
    saida = []
    for n in artigos_citados(nome, textos):
        corpo = artigo(caminho, n)
        if corpo:
            rel = str(caminho.relative_to(base)) if base else caminho.name
            saida.append({
                "origem": "base de normas", "artigo": n, "texto": corpo,
                "arquivo": rel, "versao": versao,
                "revogada": "_ARQUIVO_NORMAS_REVOGADAS" in caminho.parts,
                "posterior_a_peca": bool(versao and data_da_peca and versao > data_da_peca),
            })
        if len(saida) == MAX_ARTIGOS:
            break
    return saida
