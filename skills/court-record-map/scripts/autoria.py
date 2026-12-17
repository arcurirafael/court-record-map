"""Autoria das peças e das teses, por código: cargo de quem assina, cabeçalho e parte citada no começo da peça.

Usado pela página 3 (procuradores de cada parte) e pelo RDF (`prov:wasAttributedTo` da peça e `mad:sustenta` da tese).
"""
from __future__ import annotations

import re
import unicodedata

# Assinatura de procurador público: nome em maiúsculas seguido do cargo.
CARGO = re.compile(r"^([A-ZÀ-Ý][A-ZÀ-Ý' .]{6,}?)\s*[,–-]?\s*(PROCURADORA? FEDERAL|Procuradora? Federal|ADVOGAD[OA] DA UNIÃO|"
                   r"Advogad[oa] da União|PROCURADORA? DA FAZENDA NACIONAL|Procuradora? da Fazenda Nacional|"
                   r"PROCURADORA? D[OA] (?:ESTADO|MUNICÍPIO)|Procuradora? d[oa] (?:Estado|Município))\b")
# Órgão de quem assina ou de quem encabeça a peça, no texto sem acento e em minúsculas.
DA_UNIAO = re.compile(r"advogad[oa] da uniao|procuradori[a]?[- ](?:geral|regional) da uniao|procurador[a]? da fazenda nacional")
FEDERAL = re.compile(r"procurador[a]? federal|procuradoria[- ](?:geral|regional) federal|procuradoria federal")
CABECALHO, FECHO = 3, 6    # blocos do começo e do fim da peça em que se procuram órgão e cargo
PAPEL_DE_PARTE = re.compile(r"^(?!area|atendimento|gerenc|gerent|signat|advogad|procurador|juizo|orgao julgador)")


def plano(s: str) -> str:
    return unicodedata.normalize("NFD", s or "").encode("ascii", "ignore").decode().lower()


NAO_PARTE = re.compile(r"fiscal da lei|custos|representante|representacao judicial|advogad|procurador|signat|juizo|orgao julgador")
ORGAO_REPRESENTANTE = re.compile(r"ministerio publico|\bmpf\b|\bmpe\b|procuradoria|advocacia.geral|defensoria")


def eh_parte(e: dict) -> bool:
    return not (NAO_PARTE.search(plano(e.get("papel", "")))
                or ORGAO_REPRESENTANTE.search(plano(e.get("nome", "")))
                or not PAPEL_DE_PARTE.match(plano(e.get("papel", "")))
                or re.match(r"autor[ao]? de (?:declaracao|laudo|parecer|resposta a consulta)", plano(e.get("papel", ""))))


def normalizar_elenco(elenco: list[dict]) -> None:
    for e in elenco:
        if not eh_parte(e) and e.get("polo") in ("ativo", "passivo"):
            # O representante não é parte, mas seu vínculo limita a quem pode representar.
            e["polo_vinculo"] = e["polo"]
            e["polo"] = "outro"
            e["chave"] = False


def prenomes_unicos(elenco: list[dict]) -> dict[int, str]:
    """Primeiro nome de cada pessoa do elenco, quando nenhuma outra pessoa do elenco tem o mesmo primeiro nome."""
    pessoas = [(id(e), plano(e["nome"]).split()[0]) for e in elenco if e.get("tipo") == "pessoa" and plano(e["nome"]).split()]
    contagem: dict[str, int] = {}
    for _, p in pessoas:
        contagem[p] = contagem.get(p, 0) + 1
    return {i: p for i, p in pessoas if contagem[p] == 1}


TOPONIMO = re.compile(r"(?<!\w)(?:S[ãa]o|Sant[oa]|S[ÃA]O|SANT[OA])\s+$")   # "São Paulo", "Santa Clara": não é a pessoa


def primeiro_citado(texto: str, elenco: list[dict], inicio: int | None = None, prenome: bool = False) -> dict | None:
    """O participante citado primeiro no texto, preferindo organizações; com `inicio`, só se aparece até essa posição.
    Com `prenome`, o primeiro nome de uma pessoa do elenco, se único entre as pessoas, também vale como citação dela,
    quando no texto começa por maiúscula e não segue "São", "Santo" ou "Santa"."""
    t = plano(texto)
    achados = []
    prenomes = prenomes_unicos(elenco) if prenome else {}
    origem: list[int] = []   # posição, no texto original, de cada caractere de `t`
    if prenomes:
        for i, c in enumerate(texto):
            origem += [i] * len(plano(c))
        if len(origem) != len(t):
            prenomes = {}
    for e in elenco:
        for nome in {e.get("nome_curto") or "", e["nome"], re.sub(r"\s*-?\s*(?:EPP|ME)\s*$", "", e["nome"], flags=re.I)}:
            m = re.search(rf"(?<!\w){re.escape(plano(nome))}(?!\w)", t) if len(nome) >= 3 else None
            if m:
                achados.append((m.start(), e.get("tipo") == "pessoa", e))
        nome = prenomes.get(id(e), "")
        if len(nome) >= 3:
            m = next((m for m in re.finditer(rf"(?<!\w){re.escape(nome)}(?!\w)", t)
                      if texto[origem[m.start()]].isupper() and not TOPONIMO.search(texto[:origem[m.start()]])), None)
            if m:
                achados.append((m.start(), e.get("tipo") == "pessoa", e))
    achados = [a for a in achados if inicio is None or a[0] <= inicio]
    return min(achados, key=lambda a: a[:2])[2] if achados else None


def parte_do_cargo(cargo: str, candidatos: list[dict]) -> str | None:
    """O cargo diz a quem o procurador serve: advogado da União e procurador da Fazenda Nacional, à União;
    procurador federal, à autarquia ou fundação (a parte que não é a União). None quando o cargo não diz."""
    uniao = [c for c in candidatos if "uniao" in plano(c.get("nome_curto", "") + " " + c.get("nome", ""))]
    outras = [c for c in candidatos if c not in uniao]
    autarquias = [c for c in outras if re.search(r"\b(agencia|instituto|autarquia|fundacao)\b", plano(c.get("nome", "")))]
    if autarquias:
        outras = autarquias
    cargo = plano(cargo)
    if DA_UNIAO.search(cargo):
        return uniao[0].get("nome_curto") if uniao else ""
    if FEDERAL.search(cargo):
        return outras[0].get("nome_curto") if len(outras) == 1 else ""   # sem a autarquia entre as partes, não atribui
    return None


def partes_do_polo(elenco: list[dict], polo: str) -> list[dict]:
    """Partes que podem apresentar peça pelo polo ("ativo" ou "passivo"): organizações e pessoas do polo, ou sem polo
    de parte, como a autarquia terceira interessada que se manifesta ao lado da ré. Áreas, signatários, advogados e
    juízo ficam de fora."""
    outros = {"ativo", "passivo", "juízo"} - {polo}
    return [e for e in elenco if e.get("polo") not in outros and eh_parte(e) and PAPEL_DE_PARTE.match(plano(e.get("papel", "")))
            and (e.get("polo") == polo or e.get("tipo") != "pessoa")]


def autor_da_peca(textos: list[str], candidatos: list[dict], polo: str | None = None) -> str | None:
    """Nome curto de quem apresentou a peça, entre os candidatos do polo: cargo na assinatura, órgão no cabeçalho
    ("Procuradoria-Geral Federal", "Nota Técnica …/ABC"), a parte citada primeiro no começo e, sem nenhum desses
    sinais, a única parte do próprio polo."""
    candidatos = [e for e in candidatos if eh_parte(e)]
    if len(candidatos) == 1 and polo:
        return candidatos[0].get("nome_curto")
    fecho = plano(" ".join(textos))[-1000:]
    cabeca = plano(" ".join(textos[:CABECALHO]))[:800]
    explicito = autoria_explicita(textos, candidatos)
    if explicito:
        return explicito
    for trecho in (fecho, cabeca):
        dono = parte_do_cargo(trecho, candidatos) if (DA_UNIAO.search(trecho) is None) != (FEDERAL.search(trecho) is None) else None
        if dono:
            return dono
    for c in candidatos:
        siglas = {plano(c.get("nome_curto", ""))} | {plano(s) for s in re.findall(r"\b[A-Z]{3,}\b", c["nome"])}
        if any(re.search(rf"/{re.escape(s)}\b", cabeca) for s in siglas if s):
            return c.get("nome_curto")
    inicio = re.sub(r"advocacia[- ]geral da uniao", " ", plano(" ".join(textos))[:2500])
    quem = primeiro_citado(inicio, candidatos)
    if quem:
        return quem.get("nome_curto")
    do_polo = [c for c in candidatos if c.get("polo") == polo]
    return do_polo[0].get("nome_curto") if polo and len(do_polo) == 1 else None


def orgao_da_peca(textos: list[str]) -> str | None:
    """Órgão identificado no cabeçalho ou cargo na assinatura, sem usar partes citadas."""
    cabeca = plano(" ".join(textos[:CABECALHO]))
    fecho = plano(" ".join(textos[-FECHO:]))
    # O cabeçalho pode trazer antes o número da manifestação ("PR-DF-MANIFESTAÇÃO-37965/2021").
    if (re.search(r"^(?:\S{1,40}\s+)?(?:ministerio publico federal|procuradoria (?:regional )?da republica)", cabeca.strip())
            or re.search(r"procurador(?:a)? (?:regional )?da republica", fecho)
            or re.search(r"parecer[^\n]{0,100}/mpf\b", cabeca)):
        return "MPF"
    return None


def autoria_explicita(textos: list[str], candidatos: list[dict]) -> str | None:
    """Parte que se apresenta, sem confundir a relação de partes com a voz da petição."""
    inicio = plano(" ".join(textos).replace("“", '"').replace("”", '"'))[:3500]
    for e in candidatos:
        nome = plano(re.sub(r"\s*-?\s*(?:EPP|ME)\s*$", "", e["nome"], flags=re.I))
        if len(nome) >= 3 and re.search(rf"(?<!\w){re.escape(nome)}\s*\(\"?(?:embargante|recorrente|agravante)\"?\)", inicio):
            return e.get("nome_curto")
    # Vale a primeira parte que se apresenta: a adversária vem depois, na qualificação ("em face de ... e da União, vem").
    achados = []
    for e in candidatos:
        variantes = {plano(e["nome"]), plano(e.get("nome_curto", "")),
                     plano(re.sub(r"\s*-?\s*(?:EPP|ME)\s*$", "", e["nome"], flags=re.I))}
        variantes.update(plano(n) for n in re.findall(r"-\s*([A-Z]{3,})\b", e["nome"]))
        for nome in variantes:
            padrao = rf"(?<!\w){re.escape(nome)}\.?(?:\s*\([^)]{{0,60}}\))?[, ]+(?:(?:pessoa juridica|(?:ja |devidamente )*qualificad|por (?:seu|sua|meio)|representad)[^.;]{{0,450}})?\s*(?:vem|interpoe|apresenta|requer)\b"
            for m in re.finditer(padrao, inicio) if len(nome) >= 3 else []:
                if re.search(r"(?:em face de|contra)\s*$", inicio[max(0, m.start()-40):m.start()]):
                    continue
                if re.search(r'\("?(?:embargada|recorrida|agravada|reu|re)"?\)', m.group()):
                    continue
                achados.append((m.start(), e.get("nome_curto")))
                break
    return min(achados)[1] if achados else None


def autores_das_pecas(base: dict, partes: dict | None = None) -> dict[int, str]:
    """Autor de cada peça de argumento de parte, pela ordem da peça."""
    polo = {"Polo ativo": "ativo", "Polo passivo": "passivo"}
    textos: dict[int, list[str]] = {}
    for b in base["blocos"]:
        textos.setdefault(b["peca"], []).append(b["texto"])
    autores = {}
    for p in base["pecas"]:
        if p["tratamento"] == "argumento" and p["polo"] in polo:
            lado = "autor" if p["polo"] == "Polo ativo" else "reu"
            candidatos = partes[lado] if partes is not None else partes_do_polo(base["mapa"]["elenco"], polo[p["polo"]])
            autor = autor_da_peca(textos.get(p["ordem"], []), candidatos, polo[p["polo"]])
            if autor:
                autores[p["ordem"]] = autor
    return autores


def autores_da_tese(blocos: list[str], reserva: list[str], polo: str, base: dict, autores: dict[int, str]) -> list[str]:
    """Quem sustenta a tese de um polo: os autores das peças do polo de onde vêm os trechos da tese; sem eles, os das
    peças do polo em que a questão é discutida (`reserva`)."""
    peca_do_bloco = {b["id"]: b["peca"] for b in base["blocos"]}
    do_polo = {p["ordem"] for p in base["pecas"] if p["polo"] == {"ativo": "Polo ativo", "passivo": "Polo passivo"}[polo]}
    for ids in (blocos, reserva):
        achados = [autores[o] for i in ids if (o := peca_do_bloco.get(i)) in do_polo and o in autores]
        if achados:
            return sorted(set(achados))
    return []


def recuperar_polos(pecas: list[dict], blocos: list[dict], capa: str, inicial: str) -> None:
    """Sem polo na capa, confronta a autoria com os polos originários identificáveis."""
    trecho = re.search(r"\bPartes\b.*?\n(.*?)(?:\n\s*Documentos\b|$)", capa, re.S)
    if not trecho:
        return
    candidatos = []
    for nome, papel in re.findall(r"([^()]+)\(([^()]+)\)", trecho[1]):
        nome = " ".join(nome.split())
        e = {"nome": nome, "nome_curto": nome, "papel": papel, "tipo": "organização", "polo": "outro"}
        if eh_parte(e):
            candidatos.append(e)
    # No PJe, a primeira peça pode ser apenas "Inicial em PDF"; a inicial está no anexo imediato.
    if len(inicial) < 200:
        principal = next((p for p in pecas if p.get("tipo") == "peticao_inicial"), None)
        anexo = next((p for p in pecas if principal and p["ordem"] == principal["ordem"] + 1
                      and re.match(r"inicial\b", plano(p.get("nome", "")))), None)
        if anexo:
            inicial = " ".join(b["texto"] for b in blocos if b["peca"] == anexo["ordem"])
    antes, separador, depois = inicial.partition("em face")
    if not separador:
        antes, separador, depois = inicial.partition("EM FACE")
    autor = primeiro_citado(antes[:3500], candidatos) if inicial else None
    reu = primeiro_citado(depois[:1200], candidatos) if separador else None
    if reu is autor:
        autor = None
    if reu and not autor and len(candidatos) == 2:
        autor = next(e for e in candidatos if e is not reu)
    for e in candidatos:
        papel = plano(e["papel"])
        if re.search(r"\b(autor|autora|impetrante|requerente)\b", papel) or e is autor:
            e["polo"] = "ativo"
        elif (re.search(r"\b(reu|re|impetrado|impetrada|requerid[oa]|autoridade coatora)\b", papel) or (autor and len(candidatos) == 2)
              or e is reu):
            e["polo"] = "passivo"
    textos = {}
    for b in blocos:
        textos.setdefault(b["peca"], []).append(b["texto"])
    for p in pecas:
        p.pop("polo_conflito", None)
        if p.get("tratamento") != "argumento":
            continue
        ts = textos.get(p["ordem"], [])
        if (re.match(r"informacoes prestadas\b", plano(p.get("nome", "")))
                and re.search(r"mandado de seguran|impetrante|impetrad|autoridade coatora", plano(capa + " " + inicial))):
            p["polo"] = "Polo passivo"
            p["polo_fonte"] = "informações da autoridade coatora"
            continue
        if p.get("polo_da_capa"):
            continue
        # Parecer do fiscal não pertence a qualquer das partes.
        if orgao_da_peca(ts):
            p["polo"] = "Outros participantes"
            continue
        nome = autor_da_peca(ts, candidatos)
        e = next((e for e in candidatos if e["nome_curto"] == nome), None)
        if not e or e["polo"] not in ("ativo", "passivo"):
            continue
        identificado = {"ativo": "Polo ativo", "passivo": "Polo passivo"}[e["polo"]]
        jev = p.get("polo_jev", "")
        # Autoria explícita prevalece; uma simples menção não derruba o Jev.
        if jev in ("Polo ativo", "Polo passivo") and jev != identificado and (p.get("polo_prob") or 0) >= .7:
            p["polo_conflito"] = {"texto": identificado, "jev": jev}
            forte = autoria_explicita(ts, candidatos) == nome or bool(parte_do_cargo(" ".join(ts)[-1000:], candidatos))
            p["polo"] = identificado if forte else jev
            p["polo_fonte"] = "autoria explícita" if forte else "Jev; menção textual insuficiente"
        else:
            if (p.get("polo") in ("Polo ativo", "Polo passivo") and p["polo"] != identificado
                    and not autoria_explicita(ts, candidatos)
                    and not parte_do_cargo(" ".join(ts)[-1000:], candidatos)):
                continue
            p["polo"] = identificado
            p["polo_fonte"] = "autoria no texto"

    for i, p in enumerate(pecas):
        if p.get("polo_da_capa") or p.get("tratamento") != "argumento" or p.get("polo") in ("Polo ativo", "Polo passivo"):
            continue
        texto = " ".join(textos.get(p["ordem"], []))
        texto = plano(re.split(r"Este documento foi gerado", texto, flags=re.I)[0]).strip()
        seguinte = pecas[i + 1] if i + 1 < len(pecas) else None
        if (seguinte and len(texto) < 100 and re.search(r"\b(?:segue|anexo|em pdf)\b", texto)
                and seguinte.get("tratamento") == "argumento" and seguinte.get("polo")
                and p.get("arquivo") == seguinte.get("arquivo")
                and p.get("pagina_final", -2) + 1 == seguinte.get("pagina_inicial", -1)):
            p["polo"] = seguinte["polo"]
            p["polo_fonte"] = f"encaminhamento da peça {seguinte['ordem']}"
        else:
            # Texto ilegível: o nome do documento na capa pode identificar o órgão.
            doc = str(p.get("id_pje") or "")
            # Restrinja a busca à linha do documento para não atribuir o item vizinho.
            linha = re.search(r"\b" + re.escape(doc) + r"\b[^\n]*", capa) if doc else None
            descricao = plano((p.get("nome") or "") + " " + (linha[0] if linha else ""))
            polos = set()
            for e in candidatos:
                if e["polo"] not in ("ativo", "passivo"):
                    continue
                nomes = {e["nome"]} | set(re.findall(r"[-–]\s*([A-Z]{3,})\s*$", e["nome"]))
                if any(re.search(rf"\b{re.escape(plano(n))}\b", descricao) for n in nomes if n):
                    polos.add(e["polo"])
            if len(polos) == 1:
                p["polo"] = {"ativo": "Polo ativo", "passivo": "Polo passivo"}[polos.pop()]
                p["polo_fonte"] = "parte no nome do documento da capa"
