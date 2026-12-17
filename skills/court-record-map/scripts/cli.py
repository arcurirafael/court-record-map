#!/usr/bin/env python3
"""CLI autônoma do Court Record Map — da leitura de autos judiciais ao PDF verificável.

Comandos:
  cli.py diagnosticar                       Verifica Python, extrator de PDF, navegador e chave TypeSafe
  cli.py configurar-chave [--sem-abrir]     Cria e abre o arquivo seguro para a chave da TypeSafe
  cli.py ler ENTRADA --saida PASTA          Lê o processo com código + Jev, grava base.json e dossie.md
  cli.py dossie PASTA                       Regera dossie.md a partir de base.json
  cli.py fechar PASTA                       Valida itens.json e confere tudo contra os autos com o Jev
  cli.py gerar PASTA [--sem-pdf]            Gera pagina.json, HTML interativo e PDF com Apêndice Fontes
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import re
import sys
import tempfile
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

sys.path.insert(0, str(Path(__file__).resolve().parent))

import chave as chave_mod
import ids_estaveis
import jevx
import leitura
import perguntas as P

try:
    FUSO = ZoneInfo("America/Sao_Paulo")
except ZoneInfoNotFoundError:  # Windows sem a base IANA
    FUSO = timezone(timedelta(hours=-3))
CNJ = re.compile(r"\d{7}-\d{2}\.\d{4}\.\d\.\d{2}\.\d{4}")
CABECALHO = 1500
RECURSO_NA_CAPA = {
    "apelação": "recurso", "contrarrazões": "recurso", "agravo de instrumento": "recurso",
    "agravo interno": "recurso", "recurso especial": "recurso", "recurso extraordinário": "recurso",
    "embargos de declaração": "embargos_de_declaracao",
}


def agora() -> str:
    return datetime.now(FUSO).isoformat(timespec="seconds")


def ler_json(caminho: Path):
    return json.loads(caminho.read_text(encoding="utf-8"))


def gravar_json(caminho: Path, dados) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    temporario = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=caminho.parent,
            prefix="." + caminho.name, suffix=".tmp", delete=False,
        ) as f:
            temporario = f.name
            json.dump(dados, f, ensure_ascii=False, indent=1)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temporario, caminho)
    finally:
        if temporario and os.path.exists(temporario):
            os.unlink(temporario)


def numero_do_caso(capa: str, nome_arquivo: str) -> str:
    m = CNJ.search(capa or "") or CNJ.search(nome_arquivo or "")
    if m:
        return m.group(0)
    limpo = unicodedata.normalize("NFKD", Path(nome_arquivo).stem).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^\w.-]+", "_", limpo).strip("_") or "processo"


# ---------------------------------------------------------------- diagnosticar / chave

def cmd_diagnosticar(args) -> int:
    import pdf as pdf_mod

    valor_chave, origem_chave = chave_mod.obter_chave()
    extrator = leitura.extrator_pdf_disponivel()
    navegador = pdf_mod.encontrar_navegador()
    estado = {
        "python": sys.version.split()[0],
        "extrator_pdf": extrator or "ausente (instale poppler ou `pip install pymupdf`)",
        "navegador_pdf": navegador or "ausente (instale Google Chrome, Chromium ou Edge)",
        "chave_typesafe": {
            "configurada": bool(valor_chave),
            "mascara": chave_mod.mascarar(valor_chave),
            "arquivo": str(chave_mod.caminho_chave()),
            "origem": origem_chave if valor_chave else "não configurada",
        },
        "pronto": bool(extrator and navegador and valor_chave),
    }
    print(json.dumps(estado, ensure_ascii=False, indent=2))
    return 0 if estado["pronto"] else 1


def cmd_configurar_chave(args) -> int:
    info = chave_mod.configurar(abrir=not args.sem_abrir)
    if not info["configurada"]:
        info["orientacao"] = (
            f"No arquivo {info['arquivo']}, cole sua chave depois de TYPESAFE_API_KEY= e salve. "
            "Avise o assistente quando terminar. Nunca cole a chave no chat."
        )
    print(json.dumps(info, ensure_ascii=False, indent=2))
    return 0


# ---------------------------------------------------------------- ler

def _recurso_na_capa(peca: dict) -> str | None:
    return RECURSO_NA_CAPA.get((peca.get("tipo_na_capa") or "").strip().lower())


def _de_outro_processo(peca: dict, inicio: str, deste: set[str], data_inicial: str) -> bool:
    if peca["tipo"] not in P.ARGUMENTO | P.DECISAO:
        return False
    citados = {n[:10] for n in CNJ.findall(peca.get("nome", "") + " " + inicio[:CABECALHO])}
    return bool(
        (deste and citados and not citados & deste and not _recurso_na_capa(peca))
        or (peca["tipo"] in P.DECISAO and re.match(r"documento comprobat", peca.get("nome", ""), re.I))
        or (peca["tipo"] in P.DECISAO and peca["polo"] in ("Polo ativo", "Polo passivo"))
        or (peca["tipo"] == "peticao_inicial" and data_inicial and peca["data"] != data_inicial)
    )


def corrigir_classificacao(base: dict) -> None:
    import autoria

    pecas, blocos = base["pecas"], base["blocos"]
    deste = {n[:10] for n in CNJ.findall(base.get("capa", ""))}
    inicial = ""
    for p in pecas:
        texto = " ".join(b["texto"] for b in blocos if b["peca"] == p["ordem"])
        cabeca = texto[:CABECALHO]
        inicial_da_distribuicao = (
            bool(re.match(r"inicial\b", p.get("nome", ""), re.I) or re.search(r"\bpeti[cç][aã]o inicial\b", p.get("nome", ""), re.I))
            and p.get("data") == pecas[0].get("data")
            and not re.search(r"apela|recurs|agravo|embarg", p.get("nome", ""), re.I)
        )
        if inicial_da_distribuicao:
            p["tipo"], p["tratamento"], p["polo"] = "peticao_inicial", "argumento", "Polo ativo"
        if re.match(r"impugna[cç][aã]o\b", p.get("nome", ""), re.I) and re.search(r"contesta[cç][aã]o", p.get("nome", ""), re.I):
            p["tipo"], p["tratamento"], p["polo"] = "replica", "argumento", "Polo ativo"
            p["polo_fonte"] = "impugnação à contestação"
        if (p["tipo"] == "certidao_ou_ato_de_secretaria" and "informação" in p.get("nome", "").lower()
                and re.search(r"Ante o exposto[\s\S]{0,300}NÃO CONHEÇO", texto, re.I)
                and re.search(r"STJ|Superior Tribunal de Justiça", texto, re.I)):
            p["tipo"], p["tratamento"], p["polo"] = "decisao_ou_despacho", "decisão", "Interno"
        if (p["tratamento"] == "fora" and re.match(r"(?:Juízo de Admissibilidade|Decisão)", p.get("tipo_na_capa", p.get("nome", "")), re.I)
                and deste & {n[:10] for n in CNJ.findall(cabeca)}
                and re.search(r"PODER JUDICI|TRIBUNAL|VICE.PRESID", cabeca, re.I)):
            p["tipo"], p["tratamento"], p["polo"] = "decisao_ou_despacho", "decisão", "Interno"
        if (p["tipo"] == "julgado_ou_norma_anexado" and p.get("tipo_prob") is None and _recurso_na_capa(p)
                and deste & {n[:10] for n in CNJ.findall(texto)}):
            p["tipo"] = _recurso_na_capa(p)
            p["tratamento"] = P.tratamento(p["tipo"])
        if not inicial_da_distribuicao and _de_outro_processo(p, texto, deste, pecas[0].get("data", "") if pecas else ""):
            p["tipo"], p["tipo_prob"] = "julgado_ou_norma_anexado", None
            p["tratamento"] = P.tratamento(p["tipo"])
        if p["tipo"] == "peticao_inicial" and len(texto) > len(inicial):
            inicial = texto
    autoria.recuperar_polos(pecas, blocos, base.get("capa_origem") or base.get("capa", ""), inicial)
    if base.get("mapa"):
        from nomes_partes import aliases
        elenco = base["mapa"]["elenco"]
        chaves = {e.get("nome_curto") for e in elenco}
        variantes = aliases(elenco)
        por_bloco = {b["id"]: b for b in blocos}
        por_peca = {p["ordem"]: p for p in pecas}
        for pedido in base["mapa"].get("pedidos", []):
            nome = pedido.get("quem_pede")
            if nome in chaves:
                continue
            if nome in variantes:
                pedido["quem_pede"] = variantes[nome]
                continue
            polos = {por_peca[por_bloco[i]["peca"]]["polo"] for i in pedido.get("blocos", []) if i in por_bloco}
            candidatos = [e for e in elenco if autoria.eh_parte(e) and
                          {"ativo": "Polo ativo", "passivo": "Polo passivo"}.get(e.get("polo")) in polos]
            if len(candidatos) == 1:
                pedido["quem_pede"] = candidatos[0]["nome_curto"]
    for p in pecas:
        if re.match(r"documento comprobat", p.get("nome", ""), re.I) and p["tipo"] == "parecer_ou_nota_tecnica":
            p["tipo"], p["tratamento"] = "documento_de_prova", "prova"


def _classificar_pecas(pecas: list[dict], blocos: list[dict], capa: str) -> None:
    deste = {n[:10] for n in CNJ.findall(capa)}
    if not any(p["polo"] in ("Polo ativo", "Polo passivo") for p in pecas):
        for p in pecas:
            p["polo"] = ""
    for p in pecas:
        p["polo_da_capa"] = bool(p["polo"])
    inicios = {p["ordem"]: " ".join(b["texto"] for b in blocos if b["peca"] == p["ordem"])[:1500] for p in pecas}
    questoes = {f"tipo_{o}": P.tipo_da_peca(p, inicios[o]) for p in pecas if inicios[(o := p["ordem"])].strip()}
    respostas = jevx.lote(questoes, state="Documentos de um processo judicial brasileiro.", etapa="classificar_pecas")
    data_inicial = pecas[0]["data"] if pecas else ""
    for peca in pecas:
        r = respostas.get(f"tipo_{peca['ordem']}")
        peca["sem_texto"] = not inicios[peca["ordem"]].strip()
        peca["tipo"] = r["choice"] if r else "documento_de_prova"
        peca["tipo_prob"] = round(r["probabilities"][r["choice"]], 3) if r else None
        if _de_outro_processo(peca, inicios[peca["ordem"]], deste, data_inicial):
            peca["tipo"], peca["tipo_prob"] = "julgado_ou_norma_anexado", None
        peca["tratamento"] = P.tratamento(peca["tipo"])

    inicial = next((inicios[p["ordem"]] for p in pecas if p["tipo"] == "peticao_inicial" and len(inicios[p["ordem"]]) >= 300), "")
    questoes = {
        f"polo_{p['ordem']}": P.polo(inicial[:800], inicios[p["ordem"]])
        for p in pecas
        if not p["polo"] and p["tratamento"] != "fora" and not p["sem_texto"] and p["tipo"] not in P.POLO_DO_TIPO
    }
    respostas = jevx.lote(questoes, state="Documentos de um processo judicial brasileiro.", etapa="classificar_polos")
    for peca in pecas:
        rp = respostas.get(f"polo_{peca['ordem']}")
        peca["polo_jev"] = rp["choice"] if rp else ""
        peca["polo_prob"] = round(rp["probabilities"][rp["choice"]], 3) if rp else None
        polo_jev = rp["choice"] if rp and rp["probabilities"][rp["choice"]] > 0.5 else ""
        peca["polo"] = (peca["polo"] or P.POLO_DO_TIPO.get(peca["tipo"], "")
                        or {"Outro": "Outros participantes"}.get(polo_jev, polo_jev))
    import autoria
    autoria.recuperar_polos(pecas, blocos, capa, inicial)
    for i, peca in enumerate(pecas):
        if not peca["polo"] and not peca.get("polo_conflito") and peca["tratamento"] != "argumento":
            principal = next((p for p in reversed(pecas[:i]) if peca["data"] and p["data"] == peca["data"]
                              and p["polo"] in ("Polo ativo", "Polo passivo")), None)
            peca["polo"] = principal["polo"] if principal else ""
    corrigir_classificacao({"pecas": pecas, "blocos": blocos, "capa": capa})


def _classificar_blocos(pecas: list[dict], blocos: list[dict]) -> None:
    tipo_de = {p["ordem"]: p["tipo"] for p in pecas}
    trat_de = {p["ordem"]: p["tratamento"] for p in pecas}
    questoes: dict = {}
    por_peca: dict[int, list[dict]] = {}
    for b in blocos:
        por_peca.setdefault(b["peca"], []).append(b)
    for b in blocos:
        b["jev"] = {}
        trat, tipo = trat_de[b["peca"]], tipo_de[b["peca"]]
        if trat == "fora" or b["titulo"] or not b["literal"] or len(b["texto"]) < 25:
            continue
        questoes[f"{b['id']}|fato"] = P.fato(b, tipo)
        if trat == "argumento":
            questoes[f"{b['id']}|pedido"] = P.pedido(b, tipo)
            questoes[f"{b['id']}|pedido_proprio"] = P.pedido_proprio(b, tipo)
            questoes[f"{b['id']}|controversia"] = P.controversia(b, tipo)
            questoes[f"{b['id']}|tese"] = P.tese(b, tipo)
        if trat == "decisão":
            questoes[f"{b['id']}|decisao"] = P.decisao(b, tipo)
            questoes[f"{b['id']}|controversia"] = P.controversia(b, tipo)
            questoes[f"{b['id']}|fundamento"] = P.fundamento(b, tipo)
            questoes[f"{b['id']}|modo"] = P.modo(b, tipo)
            achadas = list(dict.fromkeys(m.group(1).lower() for m in P.PALAVRA_DE_VALOR.finditer(b["texto"])))
            if achadas:
                irmaos = por_peca[b["peca"]]
                i = irmaos.index(b)
                for palavra in achadas:
                    questoes[f"{b['id']}|valor|{palavra}"] = P.valor(b, tipo, palavra)
                    for v in irmaos[max(0, i - 2):i + 3]:
                        if not v["titulo"]:
                            questoes[f"{b['id']}|apoio|{palavra}|{v['id']}"] = P.apoio(v, tipo, palavra, b["texto"])
    respostas = jevx.lote(questoes, etapa="classificar_blocos")
    por_id = {b["id"]: b for b in blocos}
    for chave_q, r in respostas.items():
        partes = chave_q.split("|")
        b = por_id[partes[0]]
        if partes[1] == "modo":
            b["jev"]["modo"] = {k: round(v, 3) for k, v in r["probabilities"].items()}
        elif partes[1] == "valor":
            b["jev"].setdefault("valor", {})[partes[2]] = {"usa": round(r["noul"], 3), "apoio": {}}
        elif partes[1] != "apoio":
            b["jev"][partes[1]] = round(r["noul"], 3)
    for chave_q, r in respostas.items():
        partes = chave_q.split("|")
        if partes[1] == "apoio":
            por_id[partes[0]]["jev"]["valor"][partes[2]]["apoio"][partes[3]] = round(r["noul"], 3)


RODADAS_DE_IMAGEM = 2


def _tipo_pelas_imagens(pecas: list[dict], imagens: list[dict]) -> None:
    tipos: dict[int, list[str]] = {}
    for i in imagens:
        if i.get("ilegivel"):
            continue
        tipos.setdefault(i["peca"], []).append(i["tipo"])
    for i, peca in enumerate(pecas):
        da_imagem = tipos.get(peca["ordem"])
        if not (peca.get("sem_texto") and da_imagem):
            continue
        peca["tipo"], peca["tipo_prob"] = max(set(da_imagem), key=da_imagem.count), None
        peca["tratamento"] = P.tratamento(peca["tipo"])
        if not peca.get("polo_da_capa"):
            principal = next((p for p in reversed(pecas[:i]) if p["data"] == peca["data"]
                              and p["polo"] in ("Polo ativo", "Polo passivo")), None)
            peca["polo"] = P.POLO_DO_TIPO.get(peca["tipo"], "") or (principal["polo"] if principal else "")


def _ler_imagens(pecas: list[dict], pasta: Path) -> list[dict]:
    import dossie

    imagens: list[dict] = []
    for _ in range(RODADAS_DE_IMAGEM):
        escolhidas = []
        for peca in pecas:
            restantes = [pag for pag in peca["paginas"] if pag.get("em_imagem") and not pag.get("lida")]
            escolhidas += [(peca, pag) for pag in ({id(x): x for x in (restantes[:1] + restantes[-1:])}).values()]
        if not escolhidas:
            break
        leitura.converter([pag for _, pag in escolhidas], pasta)

        def uma(pp):
            peca, pag = pp
            comum = {"peca": peca["ordem"], "arquivo": pag["arquivo"], "pagina": pag["pagina"], "imagem": pag["imagem"]}
            try:
                r = jevx.sobre_imagem(pag["imagem"], {"tipo": P.imagem_tipo(), "util": P.imagem_util()})
                return comum | {
                    "tipo": r["tipo"]["choice"],
                    "tipo_prob": round(r["tipo"]["probabilities"][r["tipo"]["choice"]], 3),
                    "util": round(r["util"]["noul"], 3),
                }
            except jevx.ErroImagemInvalida as erro:
                return comum | {"tipo": peca.get("tipo") or "documento_de_prova", "tipo_prob": None,
                                "util": 0.0, "ilegivel": True, "motivo": str(erro)[:160]}

        with ThreadPoolExecutor(max_workers=min(jevx.TRABALHADORES, len(escolhidas))) as pool:
            imagens += list(pool.map(uma, escolhidas))
        for _, pag in escolhidas:
            pag["lida"] = True
        if sum(i["util"] >= dossie.MOSTRAR for i in imagens) >= dossie.MAX_IMAGENS:
            break
    return sorted(imagens, key=lambda i: (i["peca"], i["pagina"]))


def _autoridades(pecas: list[dict], blocos: list[dict]) -> list[dict]:
    import normas

    trat_de = {p["ordem"]: p["tratamento"] for p in pecas}
    tipo_de = {p["ordem"]: p["tipo"] for p in pecas}
    data_de = {p["ordem"]: (leitura.datas(p["data"]) or [""])[0] for p in pecas}
    por_id = {b["id"]: b for b in blocos}
    achadas: dict[str, dict] = {}
    for b in blocos:
        if trat_de[b["peca"]] == "fora":
            continue
        for chave_a, tipo in leitura.autoridades(b["texto"]):
            a = achadas.setdefault(chave_a, {"nome": chave_a, "tipo": tipo, "blocos": []})
            a["blocos"].append(b["id"])
    for chave_a in [c for c in achadas if "/" not in c]:
        com_ano = [c for c in achadas if c.startswith(chave_a + "/")]
        if len(com_ano) == 1:
            achadas[com_ano[0]]["blocos"] += achadas.pop(chave_a)["blocos"]
    questoes = {}
    for n, a in enumerate(achadas.values()):
        for i in a["blocos"]:
            b = por_id[i]
            questoes[f"{n}|{i}|cita"] = P.cita(b, tipo_de[b["peca"]], a["nome"])
            questoes[f"{n}|{i}|transcreve"] = P.transcreve(b, tipo_de[b["peca"]], a["nome"])
    r = jevx.lote(questoes, etapa="autoridades")
    for n, a in enumerate(achadas.values()):
        citacoes = [
            {"bloco": i, "cita": round(r[f"{n}|{i}|cita"]["noul"], 3), "transcreve": round(r[f"{n}|{i}|transcreve"]["noul"], 3)}
            for i in a["blocos"] if all(f"{n}|{i}|{q}" in r for q in ("cita", "transcreve"))
        ]
        a["citacoes"] = [c for c in citacoes if c["cita"] >= P.NAO]
        a["blocos"] = [c["bloco"] for c in a["citacoes"]]
    lista = sorted((a for a in achadas.values() if a["blocos"]), key=lambda a: -len(a["blocos"]))
    for i, a in enumerate(lista, 1):
        a["id"] = f"AUT{i}"
        a["pecas"] = sorted({por_id[x]["peca"] for x in a["blocos"]})
        transcritos = sorted((c for c in a["citacoes"] if c["transcreve"] >= P.SIM), key=lambda c: -c["transcreve"])[:2]
        a["trechos"] = [{"origem": "peça", "bloco": c["bloco"], "prob": c["transcreve"]} for c in transcritos]
        primeira = min((data_de[n] for n in a["pecas"] if data_de[n]), default="")
        a["trechos"] += normas.trechos(a["nome"], [por_id[x]["texto"] for x in a["blocos"]], primeira)
    return lista


def _gravar_dossie(pasta: Path, base: dict) -> tuple[Path, list[str]]:
    import dossie

    texto, exigidos = dossie.montar(base)
    imagens_uteis = dossie.imagens_para_ler(base)
    if imagens_uteis:
        linhas_img = ["\n## Páginas em imagem selecionadas para leitura visual\n"]
        for im in imagens_uteis:
            identificador = im.get("id") or f"IMG:{im['peca']}:{im['pagina']}"
            linhas_img.append(f"- `{identificador}` · peça {im['peca']} · p. {im['pagina']} · arquivo: `{im['imagem']}`")
        texto += "\n".join(linhas_img) + "\n"
    caminho = pasta / "dossie.md"
    caminho.write_text(texto, encoding="utf-8")
    return caminho, exigidos


def cmd_ler(args) -> int:
    t0 = time.time()
    inicio = agora()
    entrada = Path(args.entrada).expanduser().resolve()
    if not entrada.exists():
        print(f"Arquivo ou pasta não encontrado: {entrada}", file=sys.stderr)
        return 2
    try:
        jevx.conferir_chave()
        avisos_entrada = leitura.validar_entrada(entrada)
    except Exception as exc:
        print(f"Erro antes da leitura: {exc}", file=sys.stderr)
        return 2
    for av in avisos_entrada:
        print(av)

    # Pasta de saída determinística e isolada
    saida_base = Path(args.saida).expanduser().resolve() if args.saida else (entrada.parent / "court-record-map-saida").resolve()
    saida_base.mkdir(parents=True, exist_ok=True)

    paginas, arquivos = leitura.paginas_de(entrada, saida_base, converter_tudo=False)
    if not paginas:
        print("Nenhum arquivo legível na entrada (PDF, Markdown, texto ou imagem).", file=sys.stderr)
        return 2
    capa, pecas = leitura.separar_pecas(paginas)
    num_caso = numero_do_caso(capa, arquivos[0]["arquivo"])
    pasta_caso = saida_base if args.direto else (saida_base / num_caso)
    pasta_caso.mkdir(parents=True, exist_ok=True)
    proc_dir = pasta_caso / "processamento-decisao"
    proc_dir.mkdir(parents=True, exist_ok=True)
    jevx.configurar(proc_dir, num_caso)

    blocos = leitura.blocos_das_pecas(pecas)
    falhas = set(leitura.conferir_literal(blocos, pecas))
    for b in blocos:
        b["literal"] = b["id"] not in falhas
        b["datas"] = leitura.datas(b["texto"])
    t1 = time.time()

    with ThreadPoolExecutor(max_workers=2) as pool:
        fut_img = pool.submit(lambda: (_ler_imagens(pecas, proc_dir / "imagens"), time.time() - t1))
        _classificar_pecas(pecas, blocos, capa)
        fut_aut = pool.submit(_autoridades, pecas, blocos)
        _classificar_blocos(pecas, blocos)
        autoridades = fut_aut.result()
        t_texto = time.time() - t1
        imagens, t_imagens = fut_img.result()

    _tipo_pelas_imagens(pecas, imagens)
    em_imagem = sum(1 for pag in paginas if pag.get("em_imagem"))
    t2 = time.time()
    uso = jevx.resumo("lido")
    base = {
        "execucao": {
            "inicio": inicio,
            "caso_id": num_caso,
            "processamento_decisao": str(proc_dir),
            "entrada": str(entrada),
            "arquivos": arquivos,
            "modelo_jev": jevx.modelo_usado or jevx.MODELO_PADRAO,
            "segundos": {
                "codigo": round(t1 - t0, 1),
                "jev": round(t2 - t1, 1),
                "texto_no_jev": round(t_texto, 1),
                "imagens": round(t_imagens, 1),
            },
            "paginas_em_imagem": em_imagem,
            "imagens_ilegiveis": sum(bool(i.get("ilegivel")) for i in imagens),
            "caracteres_enviados_ao_jev": jevx.caracteres_enviados,
            "uso_decisao": uso,
        },
        "capa": capa.strip(),
        "pecas": [
            {k: v for k, v in p.items() if k not in ("paginas", "chave", "polo_da_capa")}
            | {"pagina_inicial": p["paginas"][0]["pagina"], "pagina_final": p["paginas"][-1]["pagina"]}
            for p in pecas
        ],
        "blocos": blocos,
        "imagens": imagens,
        "autoridades": autoridades,
    }
    anterior = ler_json(pasta_caso / "base.json") if (pasta_caso / "base.json").exists() else None
    ids_estaveis.estabilizar_base(base, anterior)
    dossie_path, exigidos = _gravar_dossie(pasta_caso, base)
    base["dossie"] = {"pedidos": exigidos, "arquivo": str(dossie_path)}
    gravar_json(pasta_caso / "base.json", base)
    print(f"Leitura concluída em {time.time() - t0:.1f} s (código {t1 - t0:.1f} s, Jev {t2 - t1:.1f} s).")
    print(f"Autos: {len(paginas)} páginas, {len(pecas)} peças, {len(blocos)} blocos ({len(falhas)} fora da conferência literal), {em_imagem} em imagem.")
    print(f"Jev ({uso.get('modelo')}): {uso.get('input_tokens', 0):,} tokens de entrada · custo estimado de US$ {uso.get('custo_usd', 0.0):.4f} · {uso.get('chamadas_api', 0)} chamadas ({uso.get('chamadas_cache', 0)} em cache).")
    print(f"Pasta do caso: {pasta_caso}")
    print(f"Dossiê para redação: {dossie_path}")
    print(f"Pedidos que exigem destino em itens.json: {len(exigidos)}")
    return 0


def cmd_dossie(args) -> int:
    pasta = Path(args.pasta).expanduser().resolve()
    base = ler_json(pasta / "base.json")
    caminho, exigidos = _gravar_dossie(pasta, base)
    base["dossie"] = {"pedidos": exigidos, "arquivo": str(caminho)}
    gravar_json(pasta / "base.json", base)
    print(f"Dossiê atualizado: {caminho} ({len(exigidos)} pedidos exigidos)")
    return 0


# ---------------------------------------------------------------- fechar

def _com_correcoes(pasta: Path, base: dict, correcoes=None, aplicadas=None) -> dict:
    import autoria
    import fechamento
    from revisao_documental import normalizar_posicoes

    mapa = normalizar_posicoes(base, copy.deepcopy(base["mapa"]))
    arquivo = pasta / "correcoes.json"
    if correcoes is None:
        correcoes = ler_json(arquivo) if arquivo.exists() else []
    if correcoes:
        fechamento.aplicar_correcoes(mapa, ids_estaveis.converter_correcoes(correcoes, base), aplicadas)
    autoria.normalizar_elenco(mapa["elenco"])
    return base | {"mapa": mapa}


def _ids_existentes(base) -> set:
    """IDs a que uma correção pode levar nesta base; atos e marcos só existem nos apelidos."""
    ids = set()
    for tipo in (*ids_estaveis.LISTAS, "blocos", "imagens", "atos", "marcos"):
        origem = base if tipo in ("blocos", "imagens") else base.get("mapa") or {}
        atuais = {x["id"] for x in origem.get(tipo) or [] if isinstance(x, dict) and isinstance(x.get("id"), str)}
        ids |= atuais or set(ids_estaveis.aliases(base, tipo).values())
    return ids


def _pares(original, convertido):
    """Pares (referência escrita, destino) de um valor convertido por ids_estaveis.referencias."""
    if isinstance(original, str):
        yield original, convertido
    elif isinstance(original, list) and isinstance(convertido, list):
        for o, c in zip(original, convertido):
            yield from _pares(o, c)
    elif isinstance(original, dict) and isinstance(convertido, dict):
        for (ko, vo), (kc, vc) in zip(original.items(), convertido.items()):
            yield from _pares(ko, kc)
            yield from _pares(vo, vc)


def _destinos_correcoes(correcoes, base) -> list[dict]:
    """Destino de cada referência de correcoes.json nesta base, campo a campo.

    Cada campo vira [(referência, destino, existe)] ou {"ambigua": referência}; uma correção
    que não se resolve não impede a leitura das outras.
    """
    if not isinstance(correcoes, list):
        return []
    existentes = _ids_existentes(base)
    saida = []
    for c in correcoes:
        destinos = {}
        for campo in ("id", "questao", "ato", "marco", "valor", "pedidos") if isinstance(c, dict) else ():
            if campo not in c:
                continue
            parcial = {"campo": c.get("campo"), campo: c[campo]}
            try:
                convertido = ids_estaveis.converter_correcoes([parcial], base)[0][campo]
            except ValueError as erro:
                achado = re.search(r"Prefixo ambíguo: (\S+?)\.(?: |$)", str(erro))
                destinos[campo] = {"ambigua": achado.group(1) if achado else c[campo]}
                continue
            except (TypeError, AttributeError):
                continue
            destinos[campo] = [(ref, alvo, alvo in existentes) for ref, alvo in _pares(c[campo], convertido)]
        saida.append(destinos)
    return saida


def _avisos_correcoes(antes: list[dict], depois: list[dict], anteriores: set) -> list[str]:
    """Compara os destinos das correções entre o fechamento anterior e o novo."""
    avisos = []
    for n, (velho, novo) in enumerate(zip(antes, depois), 1):
        for campo, atual in novo.items():
            if isinstance(atual, dict):
                avisos.append(f"correção {n}: {atual['ambigua']} ficou ambígua; use mais caracteres do identificador")
                continue
            previo = velho.get(campo)
            if not isinstance(previo, list) or len(previo) != len(atual):
                continue
            for (ref, alvo_antes, existia), (_, alvo, existe) in zip(previo, atual):
                if existia and not existe:   # o ID completo não muda ao deixar de existir
                    texto = f"correção {n}: {ref} não corresponde mais a nenhum item; confira"
                elif alvo == alvo_antes:
                    continue
                elif alvo in anteriores:   # apelido reaproveitado por um item que já existia
                    texto = f"correção {n}: {ref} agora aponta para outro item; confira"
                else:
                    texto = f"correção {n}: {ref} mudou de item ou de texto desde o fechamento anterior; confira"
                if texto not in avisos:
                    avisos.append(texto)
    return avisos


def cmd_fechar(args) -> int:
    import fechamento

    t0 = time.time()
    pasta = Path(args.pasta).expanduser().resolve()
    if not (pasta / "base.json").exists():
        print(f"Não há base.json em {pasta}. Rode antes: cli.py ler <PDF> --saida <pasta>", file=sys.stderr)
        return 2
    if not (pasta / "itens.json").exists():
        print(f"Falta {pasta / 'itens.json'}. Leia {pasta / 'dossie.md'} e escreva itens.json antes de fechar.", file=sys.stderr)
        return 2

    base = ler_json(pasta / "base.json")
    corrigir_classificacao(base)
    try:
        correcoes = ler_json(pasta / "correcoes.json") if (pasta / "correcoes.json").exists() else []
    except ValueError:
        correcoes = []
    destinos = _destinos_correcoes(correcoes, base) if base.get("mapa") else []
    anteriores = _ids_existentes(base) if destinos else set()
    proc_dir = pasta / "processamento-decisao"
    caso_id = base["execucao"].get("caso_id") or pasta.name
    jevx.configurar(proc_dir, caso_id)

    itens = ler_json(pasta / "itens.json")
    itens["decisoes"] = [
        d | {"bloco": i.strip()} for d in itens.get("decisoes", [])
        for i in str(d.get("bloco") or "").split(",")
    ]
    itens = ids_estaveis.converter_itens(itens, base)
    anexos = {p["ordem"] for p in base["pecas"] if p["tipo"] == "julgado_ou_norma_anexado"}
    blocos_anexados = {b["id"] for b in base["blocos"] if b["peca"] in anexos}
    itens["decisoes"] = [d for d in itens["decisoes"] if d["bloco"] not in blocos_anexados]
    erros = fechamento.validar(base, itens)
    if erros:
        print("itens.json precisa de correção:\n- " + "\n- ".join(erros), file=sys.stderr)
        return 2

    avisos: list[str] = []
    base["mapa"] = fechamento.fechar(base, itens, avisos)
    for aviso in avisos:
        print(f"Aviso: {aviso}")
    uso = jevx.resumo("fechado")
    base["execucao"]["uso_decisao"] = uso
    ids_estaveis.estabilizar_base(base)
    fechamento.identificar_avisos(base["mapa"], base["pecas"])
    fim = datetime.now(FUSO)
    total = (fim - datetime.fromisoformat(base["execucao"]["inicio"])).total_seconds()
    base["execucao"] |= {"fim": fim.isoformat(timespec="seconds"), "segundos_do_inicio_ao_texto": round(total)}
    base["execucao"]["segundos"]["fechamento"] = round(time.time() - t0, 1)
    gravar_json(pasta / "base.json", base)
    # A nova redação pode mudar, apagar ou tornar ambíguo o alvo de correções antigas.
    if destinos:
        for aviso in _avisos_correcoes(destinos, _destinos_correcoes(correcoes, base), anteriores):
            print(f"Aviso: {aviso}")

    m = base["mapa"]
    print(f"Fechamento concluído em {time.time() - t0:.1f} s.")
    print(
        f"Resultado: {len(m['pedidos'])} pedidos, {len(m['questoes'])} questões, {len(m['fatos'])} fatos, "
        f"{len(m['autoridades'])} autoridades, {len(m['conferir'])} itens para conferir, {len(m['lacunas'])} lacunas."
    )
    print(f"Jev acumulado: {uso.get('input_tokens', 0):,} tokens · custo estimado de US$ {uso.get('custo_usd', 0.0):.4f}.")
    return 0


# ---------------------------------------------------------------- gerar (HTML + PDF)

def nome_arquivo_base(numero: str, descricao: dict) -> str:
    lado = lambda l: [c["nome"] for c in descricao["quem"] if c["lado"] == l]  # noqa: E731
    partes = lado("autor")[:1] + ["x"] + lado("reu")[:2] if lado("autor") and lado("reu") else []
    texto = "_".join([re.sub(r"(\.\d\.\d{2}\.\d{4})$", "", numero)] + partes)
    texto = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^\w.-]+", "_", texto).strip("_") or "court_record_map"


def cmd_gerar(args) -> int:
    import cronologia
    import nomes_partes
    import pagina
    import pdf as pdf_mod

    pasta = Path(args.pasta).expanduser().resolve()
    if not (pasta / "base.json").exists():
        print(f"Não há base.json em {pasta}.", file=sys.stderr)
        return 2
    base_original = ler_json(pasta / "base.json")
    if not base_original.get("mapa"):
        print(f"O caso em {pasta} ainda não foi fechado. Rode: cli.py fechar {pasta}", file=sys.stderr)
        return 2

    corrigir_classificacao(base_original)
    import fechamento
    fechamento.identificar_avisos(base_original["mapa"], base_original["pecas"])
    arquivo = pasta / "correcoes.json"
    correcoes = ler_json(arquivo) if arquivo.exists() else []
    aplicadas = set()
    base = _com_correcoes(pasta, base_original, correcoes, aplicadas)
    ajustes = nomes_partes.ajustes(base["mapa"]["elenco"])
    ajustes += [dict(c, _entrada=n) for n, c in enumerate(correcoes, 1) if "id" not in c]
    descricao = cronologia.montar(base, ajustes, aplicadas)
    if arquivo.exists():
        print(f"correcoes.json: {len(aplicadas)} de {len(correcoes)} correções aplicadas.")
        for n, c in enumerate(correcoes, 1):
            if n not in aplicadas:
                alvo = next((c[k] for k in ("id", "questao", "ato", "parte", "marco", "campo") if k in c), "")
                descricao["avisos"].append(f"correcoes.json: entrada {n} sem correspondência ({alvo})")

    if "identidades" in base:
        base_original["identidades"] = base["identidades"]
    gravar_json(pasta / "base.json", base_original)
    gravar_json(pasta / "pagina.json", descricao)

    nome = nome_arquivo_base(pasta.name, descricao)
    html_str = pagina.html(descricao)
    caminho_html = pasta / f"{nome}.html"
    caminho_html.write_text(html_str, encoding="utf-8")

    info_pdf = None
    if not args.sem_pdf:
        caminho_pdf = pasta / f"{nome}.pdf"
        info_pdf = pdf_mod.gerar_pdf(html_str, descricao, caminho_pdf)

    uso = base_original.get("execucao", {}).get("uso_decisao") or {}
    relatorio = {
        "caso": base_original["execucao"].get("caso_id") or pasta.name,
        "titulo": descricao["titulo"],
        "pergunta": descricao["pergunta"],
        "resposta": descricao["resposta"],
        "html": str(caminho_html),
        "pdf": info_pdf,
        "totais": {
            "fases": len(descricao.get("fases", [])),
            "atos": len(descricao.get("atos", [])),
            "marcos": len(descricao.get("marcos", [])),
            "questoes_na_cronologia": sum(len(a.get("questoes", [])) for a in descricao.get("atos", [])),
            "nos_rede": len((descricao.get("rede") or {}).get("nos", [])),
            "cartoes_quem": len(descricao.get("quem", [])),
            "fontes_disponiveis": len(descricao.get("fontes", {})),
            "conferir": len(base["mapa"].get("conferir", [])),
            "lacunas": len(base["mapa"].get("lacunas", [])),
        },
        "avisos_pagina": descricao.get("avisos", []),
        "uso_jev": uso,
    }
    gravar_json(pasta / "relatorio.json", relatorio)

    print(f"HTML: {caminho_html}")
    if info_pdf:
        print(f"PDF:  {info_pdf['pdf']} ({info_pdf['bytes']:,} bytes · {info_pdf['links_fontes']} links para Fontes)")
    print(f"Pergunta: {descricao['pergunta']}")
    print(f"Resposta: {descricao['resposta']}")
    if descricao["avisos"]:
        print("Avisos da página (confira contra os trechos; corrija em correcoes.json se preciso):\n- " + "\n- ".join(descricao["avisos"]))
    else:
        print("Avisos da página: nenhum.")
    return 0


# ---------------------------------------------------------------- main

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Court Record Map — análise verificável de processos judiciais em PDF.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("diagnosticar", help="Verifica ambiente e chave TypeSafe (sem exibir a chave)")

    s_ch = sub.add_parser("configurar-chave", help="Cria e abre o arquivo local seguro da chave TypeSafe")
    s_ch.add_argument("--sem-abrir", action="store_true", help="Apenas cria o arquivo sem tentar abrir editor")

    s_ler = sub.add_parser("ler", help="Extrai os autos, classifica com Jev e gera base.json + dossie.md")
    s_ler.add_argument("entrada", help="PDF do processo ou pasta com peças")
    s_ler.add_argument("--saida", "-o", help="Pasta de saída (padrão: court-record-map-saida ao lado da entrada)")
    s_ler.add_argument("--direto", action="store_true", help="Grava diretamente na pasta --saida sem criar subpasta do CNJ")

    s_dos = sub.add_parser("dossie", help="Regera dossie.md a partir de base.json")
    s_dos.add_argument("pasta", help="Pasta do caso contendo base.json")

    s_fec = sub.add_parser("fechar", help="Valida itens.json e executa a conferência verificável com o Jev")
    s_fec.add_argument("pasta", help="Pasta do caso contendo base.json e itens.json")

    s_ger = sub.add_parser("gerar", help="Gera pagina.json, HTML interativo e PDF com Apêndice Fontes")
    s_ger.add_argument("pasta", help="Pasta do caso já fechado")
    s_ger.add_argument("--sem-pdf", action="store_true", help="Gera apenas HTML e pagina.json")

    args = ap.parse_args(argv)
    return {
        "diagnosticar": cmd_diagnosticar,
        "configurar-chave": cmd_configurar_chave,
        "ler": cmd_ler,
        "dossie": cmd_dossie,
        "fechar": cmd_fechar,
        "gerar": cmd_gerar,
    }[args.cmd](args)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (jevx.ErroJev, OSError, ValueError, RuntimeError) as exc:
        print(f"Erro: {exc}", file=sys.stderr)
        sys.exit(2)
