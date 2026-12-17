"""Página 3 do caso, "Quem é quem": um cartão por parte e um pelo juízo.

Cada cartão liga a parte, por verbos, a quem a representa (advogados da capa e do elenco, procuradores achados na
assinatura das peças da parte, atribuídos pela regra de `autoria.py`), às suas áreas, a quem assinou documentos
técnicos por ela e ao que ela pediu, com o resultado. Onde cada pessoa aparece vem de uma busca do nome no texto das peças. Tudo por código.
"""
from __future__ import annotations

import re

import autoria
from autoria import CARGO, parte_do_cargo

MAX = 3
RESULTADO = {"deferido": "o juízo deferiu", "deferido em parte": "o juízo deferiu em parte", "indeferido": "o juízo indeferiu",
             "prejudicado": "o juízo julgou prejudicado", "não apreciado": "ainda sem decisão"}
PARTICULAS = re.compile(r"\b(De|Da|Do|Dos|Das|E)\b")
ORGAO_JUDICIAL = re.compile(r"\b(?:stj|stf|trf\d*|tj(?:[a-z]{2}|dft)?|tribunal|vara|juizo|juizado|justica federal)\b")
VINCULO = re.compile(r"^(?:advogad[oa]s?|procurador(?:as?|es)?)\s+(?:de|d[ao]s?)\s+")
PAPEL_DA_PARTE = re.compile(r"^(?:autor[ae]?s?|reus?|res?|impetrantes?|impetrad[oa]s?|requerentes?|requerid[oa]s?|"
                            r"apelantes?|apelad[oa]s?|recorrentes?|recorrid[oa]s?|agravantes?|agravad[oa]s?)\b[\s,:()-]*")


def sem_cargo(nome: str) -> str:
    return re.split(r"\s*(?:[,–-]|\()\s*(?:advogad[oa]|procuradora?|defensora?)\b", nome, 1, flags=re.I)[0].strip()


def nome_bonito(n: str) -> str:
    n = n.strip().title() if n.isupper() else n.strip()
    return PARTICULAS.sub(lambda x: x.group(1).lower(), n)


QUALIFICA = re.compile(r"pessoa jur[ií]dica|autarquia|CNPJ|CPF|inscrit[ao] n|com sede|direito p[úu]blico|ente federativo", re.I)
TIMBRE = re.compile(r"\W*(advocacia|procuradoria|ministerio|poder judiciario|excelentissim|exmo|justica federal|tribunal)")
FIM_QUALIFICACAO = re.compile(r",?\s+(?:vem|vêm|v[eê]m,|por (?:seu|sua|seus|suas|interm[ée]dio|meio)\b)", re.I)


def qualificacao(e: dict, exibido: str, base: dict, autores: dict[int, str], plano, rotulo_tipo) -> dict | None:
    """O parágrafo em que a parte se qualifica na primeira peça que apresentou (nome, natureza, CNPJ, sede,
    representação), até o verbo que abre o pedido. Parágrafo cortado pela virada de página é unido ao seguinte."""
    peca = {p["ordem"]: p for p in base["pecas"]}
    chaves = [w for w in re.findall(r"\w+", plano(e["nome"])) if len(w) > 3][:2]
    curto = plano(exibido)
    for ordem in sorted(o for o, quem in autores.items() if quem == e.get("nome_curto")):
        blocos = [b for b in base["blocos"] if b["peca"] == ordem][:10]
        for k, b in enumerate(blocos):
            inicio = plano(b["texto"][:120])
            if TIMBRE.match(inicio):   # cabeçalho da peça (AGU, procuradoria, endereçamento ao juízo)
                continue
            if not ((chaves and all(c in inicio[:60] for c in chaves)) or (curto and re.search(rf"\b{re.escape(curto)}\b", inicio[:40]))):
                continue
            texto = b["texto"].strip()
            for seguinte in blocos[k + 1:k + 3]:   # continuação na página seguinte começa em minúscula
                if FIM_QUALIFICACAO.search(texto) or not seguinte["texto"][:1].islower():
                    break
                texto = f"{texto} {seguinte['texto'].strip()}"
            if not QUALIFICA.search(texto):
                continue
            texto = FIM_QUALIFICACAO.split(texto, 1)[0].strip().rstrip(",")
            if len(texto) > 320:
                texto = texto[:320].rsplit(" ", 1)[0] + " …"
            return {"texto": texto, "onde": f"{rotulo_tipo[peca[ordem]['tipo']].lower()}, p. {b['pagina']}", "fonte": [b["id"]]}
    # A capa também documenta a razão social quando a peça de qualificação não está legível.
    normal = lambda s: re.sub(r"\W", "", plano(s))
    if normal(e["nome"]) and normal(e["nome"]) in normal(base.get("capa", "")):
        return {"texto": nome_bonito(e["nome"]), "onde": "capa do processo", "fonte": []}
    return None


def _limpar_cartao(cartao, rep, sig, procuradores, plano, limitar):
    """Remova duplicatas locais sem refazer vínculos nem a busca de fontes."""
    def palavras(nome):
        return tuple(re.findall(r"\w+", plano(nome)))

    pessoas = cartao["representantes"]
    nomes = [palavras(p["nome"]) for p in pessoas]
    assinaturas = {plano(n): bid for n, _, bid in procuradores.get(cartao["participante"], [])}
    retirar = set()
    for i, curto in enumerate(nomes):
        if sum(t not in ("de", "da", "do", "dos", "das", "e") for t in curto) < 3:
            continue
        candidatos = [j for j, longo in enumerate(nomes)
                      if len(longo) > len(curto) and longo[:len(curto)] == curto]
        if len(candidatos) != 1:
            continue
        j = candidatos[0]
        if {"filho", "junior", "neto", "sobrinho"}.intersection(nomes[j][len(curto):]):
            continue
        retirar.add(i)
        bid = assinaturas.get(plano(pessoas[i]["nome"]))
        fontes = rep[j]["fonte"]
        if bid and bid not in fontes and len(fontes) < 2:
            fontes.append(bid)

    # Preserve a ordem original e aplique o mesmo limite às listas após as exclusões.
    if retirar:
        pessoas[:] = [p for i, p in enumerate(pessoas) if i not in retirar]
    # Signatário com o nome de um representante do cartão, mantido ou retirado pelo prefixo, já está no cartão.
    restantes = set(nomes)
    for ramo in cartao["ramos"][:]:
        if ramo["verbo"] == "é representada por" and retirar:
            itens = [r for i, r in enumerate(rep) if i not in retirar]
        elif ramo["verbo"] == "teve documentos assinados por":
            itens = [r for r in sig if palavras(r["texto"].partition(" · aparece em: ")[0]) not in restantes]
        else:
            continue
        if itens:
            ramo["itens"], ramo["mais"] = limitar(itens)
        else:
            cartao["ramos"].remove(ramo)


def montar(base: dict, ctx: dict) -> list[dict]:
    m = base["mapa"]
    plano, nomes, lado_de, partes = ctx["plano"], ctx["nomes"], ctx["lado_de"], ctx["partes"]
    peca = {p["ordem"]: p for p in base["pecas"]}
    rotulo_tipo = ctx["rotulo_tipo"]
    textos_planos = [(b["peca"], b["id"], plano(b["texto"])) for b in base["blocos"] if peca[b["peca"]]["tratamento"] != "fora"]

    def onde(nome: str) -> tuple[str, list[str]]:
        """As duas primeiras peças em que o nome aparece (pares de palavras do nome, com até três entre elas)."""
        toks = [t for t in re.findall(r"\w+", plano(nome)) if len(t) > 2 and t not in ("dos", "das")]
        if len(toks) < 2:
            return "", []
        pares = {(toks[i], toks[i + 1]) for i in range(len(toks) - 1)} | {(toks[0], toks[-1])}
        padroes = [re.compile(rf"\b{re.escape(a)}\b(?:\s+\w+){{0,3}}?\s+\b{re.escape(b)}\b") for a, b in pares]
        achadas: dict[int, str] = {}
        for o, i, t in textos_planos:
            if o not in achadas and any(p.search(t) for p in padroes):
                achadas[o] = i
            if len(achadas) == 2:
                break
        tipos = list(dict.fromkeys(rotulo_tipo[peca[o]["tipo"]].lower() for o in achadas))
        return (f" · aparece em: {', '.join(tipos)}" if tipos else ""), list(achadas.values())

    def item(texto: str, ids=()) -> dict:
        return {"texto": texto, "fonte": list(ids)}

    def com_onde(nome: str, extra: str = "") -> dict:
        txt, ids = onde(nome)
        return item(nome_bonito(nome) + extra + txt, ids)

    def limitar(itens: list[dict]) -> tuple[list[dict], int]:
        return itens[:MAX], max(0, len(itens) - MAX)

    # Procuradores públicos: assinatura nas peças de argumento de cada polo; a parte é a citada no começo da peça.
    procuradores: dict[str, list[tuple[str, str, str]]] = {}
    blocos = base["blocos"]
    for k, b in enumerate(blocos):
        p = peca[b["peca"]]
        if p["tratamento"] != "argumento":
            continue
        achado = CARGO.match(b["texto"].strip())
        # assinatura em dois blocos: o nome num, o cargo no seguinte
        if not achado and k + 1 < len(blocos) and blocos[k + 1]["peca"] == b["peca"] and len(b["texto"]) < 80:
            achado = CARGO.match(f'{b["texto"].strip()} {blocos[k + 1]["texto"].strip()}')
        if not achado:
            continue
        lado = {"Polo ativo": "autor", "Polo passivo": "reu"}.get(p["polo"])
        if lado not in partes or not partes[lado]:
            continue
        nome, cargo = achado.group(1), achado.group(2)
        dono = parte_do_cargo(cargo, partes[lado])
        if dono is None:
            dono = ctx["parte_da_peca"](b["peca"], partes[lado])
        if dono and not any(plano(nome) == plano(n) for n, _, _ in procuradores.get(dono, [])):
            procuradores.setdefault(dono, []).append((nome, cargo, b["id"]))

    autores = ctx["autores"] if "autores" in ctx else autoria.autores_das_pecas(base, partes)
    def lados_assinatura(nome):
        tokens = re.findall(r'\w+', plano(nome))
        if len(tokens) < 2:
            return set()
        lados = set()
        for o, p in peca.items():
            if p['tratamento'] != 'argumento':
                continue
            cauda = ' '.join(plano(b['texto']) for b in base['blocos'] if b['peca'] == o)[-2500:]
            if 'oab' in cauda and all(t in cauda for t in tokens):
                lado = {'Polo ativo':'autor','Polo passivo':'reu'}.get(p['polo'])
                if lado:
                    lados.add(lado)
        return lados
    def lados_cadastro(nome):
        # PJe explicita o vínculo mesmo sem assinatura em peça de argumento.
        nome = plano(nome)
        lados = set()
        textos = [base.get('capa_origem') or base.get('capa', '')]
        textos += [b['texto'] for b in base['blocos'] if 'representantes polo' in plano(b['texto'])]
        for texto in textos:
            t = plano(texto)
            for m in re.finditer(r'representantes polo (ativo|passivo)\s*:', t):
                fim = re.search(r'(?:representantes polo|polo (?:ativo|passivo))', t[m.end():])
                trecho = t[m.end():m.end()+fim.start()] if fim else t[m.end():]
                if nome in trecho:
                    cab = list(re.finditer(r'(?<!\w)polo (ativo|passivo)\s*:', t[:m.start()]))
                    nome_parte = t[cab[-1].end():m.start()] if cab else ''
                    donos = {l for l, grupo in partes.items() for e in grupo
                             if plano(e['nome_curto']) in nome_parte or plano(e['nome']) in nome_parte}
                    lados.update(donos or {'autor' if m.group(1)=='ativo' else 'reu'})
            # Linhas da capa: nome (ADVOGADO), seguindo a parte representada.
            atual = None
            for linha in texto.splitlines():
                l = plano(linha)
                for lado, grupo in partes.items():
                    if any(plano(e['nome']) in l for e in grupo):
                        atual = lado
                if nome in l and 'advogad' in l and atual:
                    lados.add(atual)
        return lados
    cartoes = []
    # Quem representa o polo contrário não representa esta parte ("advogado das impetrantes").
    DO_OUTRO_LADO = {"autor": r"\b(?:impetrad|re\b|reu|apelad|agravad|recorrid|requerid)",
                     "reu": r"\b(?:impetrante|autor|autora|apelante|agravante|recorrente|requerente)"}
    partes_nomeadas = [(parte, re.compile(rf"(?<!\w){re.escape(plano(nome))}(?!\w)"))
                       for grupo in partes.values() for parte in grupo
                       for nome in {parte["nome_curto"], parte["nome"]} if nome]

    def judicial(x):
        return (x.get("polo") == "juízo" or ORGAO_JUDICIAL.search(plano(x["nome"] + " " + x["nome_curto"]))
                or ORGAO_JUDICIAL.match(plano(x.get("papel", ""))))

    for lado, e in [("autor", x) for x in partes["autor"]] + [("reu", x) for x in partes["reu"]]:
        principal = e is partes[lado][0]
        polo = "ativo" if lado == "autor" else "passivo"

        def mesmo_polo(x):
            declarado = x.get("polo")
            if declarado == "outro":
                declarado = x.get("polo_vinculo")
            return declarado not in ("ativo", "passivo") or declarado == polo

        def dela(x: dict, assinatura=False) -> bool:
            if not mesmo_polo(x):
                return False
            papel = plano(x.get("papel", ""))
            vinculo = VINCULO.match(papel)
            if vinculo:
                # Em "advogada da ré, Beta", o nome qualifica a ré. Citações posteriores não criam vínculo.
                complemento = papel[vinculo.end():]
                nomeado = PAPEL_DA_PARTE.sub("", complemento)
                citadas = [(m.end(), parte) for parte, nome in partes_nomeadas if (m := nome.match(nomeado))]
                maior = max((fim for fim, _ in citadas), default=0)
                vinculadas = [parte for fim, parte in citadas if fim == maior]
                papel = re.split(r"[,;.]", complemento, 1)[0]
            else:
                vinculadas = [parte for parte, nome in partes_nomeadas if nome.search(papel)]
            if vinculadas:
                return e in vinculadas
            if re.search(DO_OUTRO_LADO[lado], papel):
                return False
            # Sem parte nomeada, exigir polo ou função processual explícitos.
            if re.search(DO_OUTRO_LADO['reu' if lado == 'autor' else 'autor'], papel):
                return principal
            if assinatura:
                return True
            assinaturas = lados_assinatura(x['nome'])
            if len(assinaturas) == 1:
                return principal and assinaturas == {lado}
            cadastro = lados_cadastro(x['nome'])
            if cadastro:
                return principal and cadastro == {lado}
            return principal and (assinaturas == {lado} or (not assinaturas and (
                lado_de.get(x['nome_curto']) == lado or x.get("polo_vinculo") == polo)))

        membros = [x for x in m["elenco"] if mesmo_polo(x) and lado_de.get(x["nome_curto"], "outro") in (lado, "outro")
                   and x not in partes[lado]]
        ramos = []
        representantes, rep, vistos = [], [], set()
        for x in membros:
            if not plano(x.get("papel", "")).startswith(("advogad", "procurador")):
                continue
            pessoa = dict(x, nome=sem_cargo(x["nome"]))
            chave = plano(pessoa["nome"])
            if chave not in vistos and dela(pessoa):
                vistos.add(chave)
                representantes.append(pessoa)
                rep.append(com_onde(pessoa["nome"]))
        for nome, cargo, bid in procuradores.get(e["nome_curto"], []):
            cadastro = [x for x in m["elenco"] if plano(sem_cargo(x["nome"])) == plano(nome)]
            if cadastro and not any(dela(x, assinatura=True) for x in cadastro):
                continue
            if plano(nome_bonito(nome)) not in vistos:
                vistos.add(plano(nome_bonito(nome)))
                r = com_onde(nome)
                r["fonte"] = [bid] + [i for i in r["fonte"] if i != bid][:1]
                rep.append(r)
                representantes.append({'nome': nome_bonito(nome), 'nome_curto': nome_bonito(nome), 'tipo': 'pessoa', 'papel': cargo, 'polo': 'outro'})
        if rep:
            itens, mais = limitar(rep)
            ramos.append({"verbo": "é representada por", "itens": itens, "mais": mais})
        areas = [item(re.sub(r"-\s+", "", x["nome"])) for x in membros
                 if x["tipo"] != "pessoa" and not judicial(x)
                 and any(parte is e and nome.search(plano(x.get("papel", "")))
                         for parte, nome in partes_nomeadas)]
        if areas:
            itens, mais = limitar(areas)
            ramos.append({"verbo": "tem como áreas", "itens": itens, "mais": mais})
        sig = [com_onde(x["nome"]) for x in membros if plano(x.get("papel", "")).startswith("signat") and dela(x)]
        if sig:
            itens, mais = limitar(sig)
            ramos.append({"verbo": "teve documentos assinados por", "itens": itens, "mais": mais})
        ped = [item(f"{nomes.texto(x['texto']).rstrip('.')}: {RESULTADO.get(x['resultado'], x['resultado'])}", x["blocos"][:2])
               for x in m["pedidos"] if x.get("quem_pede") == e["nome_curto"] and x.get("pretensao") != ctx["andamento"]]
        ped = list({(x['texto']): x for x in ped}.values())
        if ped:
            itens, mais = limitar(ped)
            ramos.append({"verbo": "pediu", "itens": itens, "mais": mais})
        cartoes.append({"lado": lado, "nome": nomes.exibir.get(e["nome_curto"], e["nome"]),
                        "participante": e["nome_curto"], "representantes": representantes, "papel": ctx.get("papel_de", {}).get(e["nome_curto"], e.get("papel", "").split(";")[0]), "ramos": ramos,
                        "qualificacao": qualificacao(e, nomes.exibir.get(e["nome_curto"], ""), base, autores, plano, rotulo_tipo)})
        _limpar_cartao(cartoes[-1], rep, sig, procuradores, plano, limitar)
    from revisao_documental import orgao_decisao
    grupos = {}
    blocos_por_id = {b['id']: b for b in base['blocos']}
    for x in ctx['marcos']:
        ordens = [blocos_por_id[i]['peca'] for i in x.get('fonte', []) if i in blocos_por_id]
        p = peca.get(x.get('ordem') or next(iter(ordens), None), {})
        candidatas = [v for v in peca.values() if v.get('tratamento')=='decisão' and ctx['data_curta'](v.get('data','')) == ctx['data_curta'](x.get('data',''))]
        if candidatas and p.get('tratamento') != 'decisão':
            p = candidatas[0]
        orgao = orgao_decisao(base, p) if p else None
        orgao = orgao or ctx.get('orgao', '')
        grupos.setdefault(orgao, []).append(item((f"{ctx['data_curta'](x['data'])}: " if x.get('data') else '') + x['titulo'], x.get('fonte', [])))
    for orgao, decisoes in grupos.items():
        cartoes.append({'lado':'juizo', 'nome':'Juízo', 'papel':orgao,
                        'ramos':[{'verbo':'decidiu','itens':decisoes,'mais':0}]})
    return cartoes


def fontes_usadas(cartoes: list[dict]) -> set[str]:
    return ({i for c in cartoes for r in c["ramos"] for x in r["itens"] for i in x["fonte"]}
            | {i for c in cartoes for i in (c.get("qualificacao") or {}).get("fonte", [])})
