"""Geração do PDF do Court Record Map com Apêndice 'Fontes' e links internos bidirecionais.

Estrutura do PDF do Court Record Map:
- Página 1: Cronologia e questões (folha 210 mm de largura × altura exata do conteúdo)
- Página 2: A rede do caso (folha 210 mm de largura × altura exata do conteúdo)
- Página 3: Quem é quem (folha 210 mm de largura × altura exata do conteúdo)
- Apêndice: Fontes (páginas A4 com cada trecho literal do processo e link "Voltar ao mapa")

Auto-detecta Google Chrome, Chromium, Microsoft Edge ou Brave em Linux, macOS e Windows.
"""
from __future__ import annotations

import json
import os
import platform
import re
import shutil
import subprocess
import tempfile
from html import escape, unescape
from pathlib import Path

ITEM = re.compile(r'<(div|span|b|li|p)([^>]*?) data-f="([^"]*)" data-t="([^"]*)"([^>]*)>(.*?)</\1>', re.S)
LARGURA_UTIL = 714  # 794 px de folha menos 40 px internos de cada lado

CSS_PDF = """
@page ap{size:A4;margin:12mm 13mm;background:#FBF9F4}
__PAGINAS__
.folha{width:794px;max-width:none;margin:0}
.rolar{overflow:visible}
.ir{min-width:0;max-width:100%;overflow-wrap:anywhere}
.ex,.src{overflow-wrap:anywhere}
.folha.ap{page:ap;width:auto;padding:0}
a.ir{color:inherit;text-decoration:none}
.cel>a.ir,.texto>a.ir{display:flex;align-items:center}
.n2>a.ir{display:flex;flex-direction:column;justify-content:center;min-height:100%}
.r.fase{break-after:avoid}
.rede2{zoom:__ZOOM__;margin-left:auto;margin-right:auto}
.ap h2{margin-bottom:4px}
.src{border-top:1px solid var(--fio);padding-top:12px;margin-top:14px}
.src .lead{break-inside:avoid}
.src h3{font-size:13px;font-weight:700;line-height:1.3;margin:0 0 6px;break-after:avoid}
.src h3 small{font-weight:400;color:var(--suave)}
.ex{break-inside:avoid;border-left:3px solid var(--fio);padding:2px 0 4px 10px;margin:0 0 6px}
.ex .ref{font-size:11px;color:var(--suave);font-weight:700}
.ex .trecho{font-family:"EB Garamond",Georgia,serif;font-size:14px;line-height:1.38;margin-top:2px;text-align:justify;hyphens:auto}
.ex .volta{display:inline-block;margin-top:6px;font-size:11px;color:var(--juizo);font-weight:700;text-decoration:none}
dialog,#script-interativo{display:none}
"""

MAPA_SECOES = {
    "m1": ".folha:not(.p2):not(.p3):not(.ap)",
    "m2": ".folha.p2:not(.ap)",
    "m3": ".folha.p3",
}

MEDIR = (
    "<script>addEventListener('load',()=>setTimeout(()=>{"
    "if(typeof desenharBeck==='function')desenharBeck();"
    "const o={};for(const[k,s] of Object.entries(%s)){const e=document.querySelector(s);"
    "if(e)o[k]=Math.ceil(e.getBoundingClientRect().height)}"
    "document.body.insertAdjacentHTML('beforeend','<pre id=MEDIDAS>'+JSON.stringify(o)+'</pre>')},600))</script>"
)


def encontrar_navegador() -> str | None:
    """Encontra um navegador Chromium instalado para imprimir HTML em PDF."""
    custom = os.environ.get("MAPA_CHROME", "").strip()
    if custom and Path(custom).is_file():
        return str(Path(custom).resolve())
    for nome in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "microsoft-edge", "brave-browser"):
        achado = shutil.which(nome)
        if achado:
            return achado
    sistema = platform.system()
    candidatos: list[str] = []
    if sistema == "Darwin":
        candidatos = [
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
            "/Applications/Chromium.app/Contents/MacOS/Chromium",
            "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
            "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
        ]
    elif sistema == "Windows":
        for base in (os.environ.get("PROGRAMFILES", ""), os.environ.get("PROGRAMFILES(X86)", ""), os.environ.get("LOCALAPPDATA", "")):
            if not base:
                continue
            candidatos += [
                str(Path(base) / "Google/Chrome/Application/chrome.exe"),
                str(Path(base) / "Microsoft/Edge/Application/msedge.exe"),
                str(Path(base) / "BraveSoftware/Brave-Browser/Application/brave.exe"),
            ]
    for c in candidatos:
        if Path(c).exists():
            return c
    return None


def montar_html_pdf(html_interativo: str, p: dict) -> tuple[str, int]:
    """Converte cada item clicável em link interno para o Apêndice Fontes e devolve (html, total_links)."""
    itens: list[tuple[int, str, list[str]]] = []

    def troca(m: re.Match) -> str:
        tag, antes, ids, titulo, depois, dentro = m.groups()
        fontes = [i for i in ids.split() if p["fontes"].get(i)]
        if not fontes:
            return f'<{tag}{antes}{depois}>{dentro}</{tag}>'
        n = len(itens) + 1
        texto = re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", dentro))).strip()
        titulo_limpo = unescape(titulo)
        rotulo = texto if texto.startswith(titulo_limpo) or titulo_limpo.startswith(texto) else f"{titulo_limpo}: {texto}"
        itens.append((n, rotulo, fontes))
        return f'<{tag}{antes} id="i-{n}" data-f="{ids}"{depois}><a class="ir" href="#s-{n}">{dentro}</a></{tag}>'

    h = ITEM.sub(troca, html_interativo)
    secoes: list[str] = []
    for n, rotulo, ids in itens:
        trechos: list[str] = []
        for i in ids:
            f = p["fontes"].get(i)
            if not f:
                continue
            ancora = f' id="s-{n}"' if not trechos else ""
            trechos.append(
                f'<div class="ex"{ancora}>'
                f'<p class="ref">Peça {escape(str(f["peca"]))} · {escape(str(f["tipo"]))} · p. {escape(str(f["pagina"]))}</p>'
                f'<p class="trecho">{escape(str(f["texto"]))}</p>'
                f'<a class="volta" href="#i-{n}">↩ Voltar ao mapa</a></div>'
            )
        if trechos:
            secoes.append(
                f'<div class="src"><div class="lead"><h3>{escape(rotulo)}</h3>{"".join(trechos[:1])}</div>'
                f'{"".join(trechos[1:])}</div>'
            )
    apendice = (
        f'<div class="folha p2 ap"><h2>Fontes</h2>'
        f'<p class="sub2">Trechos literais do processo que sustentam cada item do mapa. '
        f'Clique em "Voltar ao mapa" para retornar ao item correspondente.</p>{"".join(secoes)}</div>'
    )
    largura = (p.get("rede") or {}).get("largura") or 0
    zoom = min(1.0, LARGURA_UTIL / largura) if largura else 1.0
    h = h.replace("Clique num texto para ver o trecho do processo.", "Clique num texto para ir ao trecho correspondente em Fontes.")
    h = h.replace("Clique num item para ver o trecho.", "Clique num item para ir ao trecho correspondente em Fontes.")
    h = h.replace("</style>", CSS_PDF.replace("__ZOOM__", f"{zoom:.3f}") + "</style>", 1)
    # Remove script interativo para não interferir no PDF, preservando script-beck (SVG 45°)!
    h = re.sub(r'<script id="script-interativo">.*?</script>', "", h, flags=re.S)
    h = h.replace('\n<dialog id="fonte">', apendice + '\n<dialog id="fonte">', 1)
    return h, len(itens)


def _comando_chrome(chrome: str) -> list[str]:
    cmd = [chrome, "--headless=new", "--disable-gpu", "--disable-background-networking",
           "--host-resolver-rules=MAP * ~NOTFOUND", "--no-first-run", "--no-default-browser-check"]
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        cmd.append("--no-sandbox")
    return cmd


def _paginas_sob_medida(h: str, chrome: str, tmp: str) -> str:
    med = Path(tmp) / "medir.html"
    med.write_text(
        h.replace("__PAGINAS__", "").replace("</head>", MEDIR % json.dumps(MAPA_SECOES) + "</head>", 1),
        encoding="utf-8",
    )
    cmd = [
        *_comando_chrome(chrome),
        f"--user-data-dir={tmp}/perfil_m", "--window-size=860,1200",
        "--virtual-time-budget=5000", "--dump-dom", med.as_uri(),
    ]
    res = subprocess.run(cmd, check=True, capture_output=True, encoding="utf-8", timeout=120)
    m = re.search(r'<pre id="MEDIDAS">(.*?)</pre>', res.stdout, re.S)
    if not m:
        raise RuntimeError("O navegador não mediu as seções do mapa.")
    alturas = json.loads(unescape(m.group(1)))
    if not alturas.get("m1"):
        raise RuntimeError("O navegador não mediu a cronologia.")
    regras = [
        f"@page {k}{{size:210mm {(alturas[k] + 2) / 96 * 25.4:.1f}mm;margin:0}}\n{s}{{page:{k}}}"
        for k, s in MAPA_SECOES.items()
        if k in alturas and alturas[k] > 0
    ]
    return h.replace("__PAGINAS__", "\n".join(regras))


def gerar_pdf(html_interativo: str, pagina_json: dict, destino_pdf: Path) -> dict:
    """Gera o PDF final no destino indicado e devolve metadados (caminho, tamanho, links)."""
    chrome = encontrar_navegador()
    if not chrome:
        raise RuntimeError(
            "Nenhum navegador Chromium encontrado (Chrome, Chromium, Edge ou Brave). "
            "Instale o Google Chrome ou informe o caminho na variável MAPA_CHROME."
        )
    destino_pdf = Path(destino_pdf).resolve()
    destino_pdf.parent.mkdir(parents=True, exist_ok=True)
    html_pdf, total_links = montar_html_pdf(html_interativo, pagina_json)
    with tempfile.TemporaryDirectory(prefix="mapa-pdf-", dir=destino_pdf.parent) as tmp:
        saida = Path(tmp) / "mapa.pdf"
        imp = Path(tmp) / "imprimir.html"
        imp.write_text(_paginas_sob_medida(html_pdf, chrome, tmp), encoding="utf-8")
        cmd = [
            *_comando_chrome(chrome),
            "--no-pdf-header-footer", "--virtual-time-budget=5000",
            f"--user-data-dir={tmp}/perfil_p",
            f"--print-to-pdf={saida}",
            imp.as_uri(),
        ]
        subprocess.run(cmd, check=True, capture_output=True, timeout=180)
        with saida.open("rb") as arquivo:
            if arquivo.read(5) != b"%PDF-":
                raise RuntimeError("O navegador não gerou um PDF válido.")
        saida.replace(destino_pdf)
    return {
        "pdf": str(destino_pdf),
        "bytes": destino_pdf.stat().st_size,
        "links_fontes": total_links,
        "navegador": chrome,
    }
