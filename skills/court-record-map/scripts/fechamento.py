"""Fechamento: confere o que o agente redigiu, pede ao Jev os juízos e as ligações e decide por código.

Entrada: base.json (da leitura) e itens.json (do agente). Saída: o mapa do processo, gravado na base.
As questões formam um esboço de dois níveis (pretensão e ponto a decidir), e todo o resto se liga a elas.
"""
from __future__ import annotations

import re

import autoria
import jevx
import buscar
import leitura
import perguntas as P

NA_DECISAO = set(P.ROTULO_NA_DECISAO.values())
RESULTADOS = {"deferido", "deferido em parte", "indeferido", "prejudicado", "não apreciado"}
TIPOS_DECISAO = {"liminar", "sentença", "acórdão", "terminativa", "outra"}
MAX_DECISAO = 60_000   # caracteres da decisão lidos pelo Jev; acima disso, só comandos, fundamentos e controvérsia
LISTAS = ("elenco", "questoes", "pedidos", "fatos", "elementos")
DO_MAPA = LISTAS + ("autoridades", "documentos", "pecas", "valores")   # listas que aceitam correção do jurista
LADOS = {"Polo ativo": "autor", "Polo passivo": "reu", "Interno": "juizo"}
ROTULO_LADO = {"autor": "parte autora", "reu": "parte ré", "juizo": "juízo"}
CHAVE_POR_QUESTAO = 3     # fatos-chave: os mais ligados a cada ponto
PECAS_CHAVE = {"peticao_inicial", "contestacao", "sentenca", "acordao_deste_processo"}
MAX_TRECHOS = 6           # trechos enviados ao Jev por participante ou autoridade
PROCESSUAL = re.compile(r"Código de Processo Civil|Lei 9\.289|Lei 13\.105|Lei 12\.016|Regimento", re.I)


def validar(base: dict, itens: dict) -> list[str]:
    """Erros que impedem o fechamento. O agente corrige o itens.json e roda de novo."""
    ids = {b["id"] for b in base["blocos"]}
    imagens = {i.get("id") or f"IMG:{i['peca']}:{i['pagina']}" for i in base["imagens"]}
    erros = []

    def fontes(item: dict, campo: str, onde: str, obrigatorio: bool = True) -> None:
        lista = item.get(campo) or []
        if obrigatorio and not lista:
            erros.append(f"{onde}: falta `{campo}`")
        for x in lista:
            if x not in ids and x not in imagens:
                erros.append(f"{onde}: bloco inexistente {x}")

    if not isinstance(itens.get("resumo"), dict) or not itens["resumo"].get("texto"):
        erros.append("resumo: falta `texto`")
    else:
        fontes(itens["resumo"], "blocos", "resumo")
    caso = itens.get("caso")
    if not isinstance(caso, dict) or not caso.get("pergunta") or not caso.get("resposta"):
        erros.append("caso: falta `pergunta` ou `resposta`")
    else:
        fontes(caso, "blocos", "caso")
    for lista in LISTAS + ("autoridades",):
        if not isinstance(itens.get(lista, []), list):
            erros.append(f"{lista}: precisa ser lista")
            itens[lista] = []
        itens.setdefault(lista, [])
    if not isinstance(itens.get("pedidos_descartados", {}), dict):
        erros.append("pedidos_descartados: precisa ser objeto {\"B00000\": \"motivo\"}")
        itens["pedidos_descartados"] = {}
    itens.setdefault("pedidos_descartados", {})
    for prefixo, lista in (("questoes", "Q"), ("pedidos", "PED"), ("fatos", "F"), ("elementos", "E")):
        for n, item in enumerate(itens[prefixo], 1):
            item.setdefault("id", f"{lista}{n}")
            onde = f"{prefixo} {item['id']}"
            if not item.get("texto") and not item.get("nome"):
                erros.append(f"{onde}: falta o texto")
            fontes(item, "blocos", onde)

    # Esboço de questões: pretensões no primeiro nível, pontos a decidir no segundo.
    pretensoes = {q["id"] for q in itens["questoes"] if not q.get("pai")}
    if itens["questoes"] and not pretensoes:
        erros.append("questoes: falta ao menos uma pretensão (questão sem `pai`)")
    curtos: set[str] = set()
    ha_decisao = any(p["tratamento"] == "decisão" for p in base["pecas"])
    for x in itens["questoes"]:
        onde = f"questoes {x['id']}"
        if len((x.get("rotulo") or "").split()) > 5:
            erros.append(f"{onde}: rótulo acima de 5 palavras ({x['rotulo']})")
        curto = x.get("nome_curto") or ""
        if not curto or " " in curto or curto in curtos:
            erros.append(f"{onde}: `nome_curto` ausente, com espaço ou repetido ({curto})")
        curtos.add(curto)
        if x.get("pai") and x["pai"] not in pretensoes:
            erros.append(f"{onde}: `pai` precisa ser o id de uma pretensão ({x['pai']})")
        for lado in ("autor", "reu"):
            if x.get(lado):
                if not isinstance(x[lado], dict) or not x[lado].get("texto"):
                    erros.append(f"{onde}: `{lado}` precisa de `texto` e `blocos`")
                else:
                    fontes(x[lado], "blocos", f"{onde} ({lado})")
        folha = bool(x.get("pai")) or not any(y.get("pai") == x["id"] for y in itens["questoes"])
        if folha and ha_decisao and x.get("na_decisao") is None:
            erros.append(f"{onde}: falta `na_decisao`")
        elif x.get("na_decisao") is not None and x["na_decisao"] not in NA_DECISAO:
            erros.append(f"{onde}: na_decisao fora da lista ({x['na_decisao']})")
        fontes(x, "blocos_decisao", onde, obrigatorio=False)

    # Pedidos: resultado da lista e destino para todo parágrafo de pedido mostrado no dossiê.
    for p in itens["pedidos"]:
        if p.get("resultado") not in RESULTADOS:
            erros.append(f"pedidos {p['id']}: resultado fora da lista ({p.get('resultado')})")
        fontes(p, "blocos_decisao", f"pedidos {p['id']}", obrigatorio=False)
    for i in itens["pedidos_descartados"]:
        if i not in ids:
            erros.append(f"pedidos_descartados: bloco inexistente {i}")
    com_destino = {i for p in itens["pedidos"] for i in p.get("blocos") or []} | set(itens["pedidos_descartados"])
    sem_destino = [i for i in base.get("dossie", {}).get("pedidos", []) if i not in com_destino]
    if sem_destino:
        erros.append("pedidos: trechos da seção \"Pedidos\" sem destino: " + ", ".join(sem_destino)
                     + ". Inclua cada um em `blocos` de um pedido ou em `pedidos_descartados`, com o motivo")

    curtos = set()
    for x in itens["elenco"]:
        curto = x.get("nome_curto") or ""
        if not x.get("nome") or not curto or " " in curto or curto in curtos:
            erros.append(f"elenco {x.get('nome')}: `nome` e `nome_curto` obrigatórios; `nome_curto` único e sem espaço ({curto})")
        curtos.add(curto)
        if x.get("tipo") not in ("pessoa", "organização"):
            erros.append(f"elenco {x.get('nome')}: tipo precisa ser \"pessoa\" ou \"organização\"")
    # Decisões: um registro por Id; a redação antiga juntava vários Ids no mesmo registro ("B1,B2").
    decisoes = itens.get("decisoes") or []
    if not isinstance(decisoes, list) or not all(isinstance(d, dict) for d in decisoes):
        erros.append("decisoes: precisa ser lista de objetos com `bloco`, `tipo` e `texto`")
        decisoes = []
    itens["decisoes"] = [d | {"bloco": i.strip()} for d in decisoes for i in str(d.get("bloco") or "").split(",")]
    peca_do_bloco = {b["id"]: b["peca"] for b in base["blocos"]}
    de_decisao = {p["ordem"] for p in base["pecas"] if p["tratamento"] == "decisão"}
    for d in itens["decisoes"]:
        onde = f"decisoes {d['bloco']}"
        if d["bloco"] not in ids:
            erros.append(f"{onde}: bloco inexistente")
        elif peca_do_bloco[d["bloco"]] not in de_decisao:
            erros.append(f"{onde}: o bloco não é de uma peça de decisão")
        if d.get("tipo") not in TIPOS_DECISAO:
            erros.append(f"{onde}: tipo fora da lista ({d.get('tipo')})")
        if not d.get("texto"):
            erros.append(f"{onde}: falta o texto")
    conhecidas = {a["nome"] for a in base["autoridades"]}
    for x in itens["autoridades"]:
        outros = x.get("mesmo_que") or []
        if x.get("nome") not in conhecidas or not set(outros) <= conhecidas or not (x.get("explicacao") or outros):
            erros.append(f"autoridades {x.get('nome')}: use em `nome` e em `mesmo_que` os nomes da seção \"Autoridades citadas\" "
                         "e preencha `explicacao` ou `mesmo_que`")
    return erros


QUEM_APRESENTA = {"Polo ativo": "apresentada pela parte autora", "Polo passivo": "apresentada pela parte ré",
                  "Interno": "proferida ou expedida pelo juízo"}


def _trecho(b: dict, peca: dict) -> dict:
    """O trecho como uma pessoa precisaria vê-lo: com o tipo da peça, quem a apresenta e a data."""
    p = peca[b["peca"]]
    rotulo = ", ".join(x for x in (P.ROTULO_TIPO[p["tipo"]], QUEM_APRESENTA.get(p["polo"], ""), p["data"] and f"de {p['data']}") if x)
    return {"peca": rotulo, "texto": b["texto"]}


def _polos(item: dict, bloco: dict, polo_da_peca: dict) -> set[str]:
    return {polo_da_peca.get(bloco[i]["peca"], "") for i in item["blocos"] if i in bloco} & {"Polo ativo", "Polo passivo"}


def _sem_parenteses(nome: str) -> str:
    return leitura.normalizar(re.sub(r"\s*\(.*?\)", "", nome))


def _nome_curto_da_peca(p: dict) -> str:
    return p.get("id_pje") or f"P{p['ordem']}"


def divergencia_decisao(q: dict, blocos: dict, pecas: dict) -> bool:
    """Conserve o voto do Jev, mas confira a recusa expressa no trecho indicado."""
    nd, jev = q.get("na_decisao"), q.get("na_decisao_jev")
    if not nd or not jev or nd == jev or q.get("na_decisao_corrigida"):
        return False
    if nd == "não decidida" and jev == "não tratada":
        assunto = " ".join(q.get(k) or "" for k in ("tipo", "rotulo", "texto"))
        if re.search(r"\bpreliminar(?:es)?\b", assunto, re.I):
            for i in q.get("blocos_decisao") or []:
                b = blocos.get(i)
                if b and pecas[b["peca"]]["tratamento"] == "decisão" and re.search(
                        r"\b(?:deix[oa] de |n[aã]o vou )(?:apreciar|examinar|analisar|decidir) (?:a|as) preliminar(?:es)?\b",
                        leitura.normalizar(b["texto"])):
                    return False
    return True


def marcar_pendencias(base: dict, itens: dict) -> None:
    """Só há pendência automática se todas as fontes forem posteriores a todas as decisões."""
    pecas = {p["ordem"]: p for p in base["pecas"]}
    decisoes = [p for p in pecas.values() if p["tratamento"] == "decisão"]
    if not decisoes:
        return
    origens = {b["id"]: b["peca"] for b in base["blocos"]}
    origens.update({i.get("id") or f"IMG:{i['peca']}:{i['pagina']}": i["peca"] for i in base.get("imagens", [])})
    posteriores = {o for o, p in pecas.items() if all(leitura.posterior(p, d) for d in decisoes)}
    for lista, campo, valor in (("questoes", "na_decisao", "não decidida"), ("pedidos", "resultado", "não apreciado")):
        for x in itens.get(lista, []):
            ids = list(x.get("blocos") or [])
            for lado in ("autor", "reu"):
                ids.extend((x.get(lado) or {}).get("blocos") or [])
            if not ids or not all(origens.get(i) in posteriores for i in ids):
                continue
            if campo in x.get("corrigido", []) or x.get("na_decisao_corrigida"):
                continue
            x.update({campo: valor, "blocos_decisao": [], "posterior_a_decisao": True, campo + "_jev": None})
            if lista == "questoes":
                x["decisao_peca"] = None


def fechar(base: dict, itens: dict, avisos: list[str] | None = None) -> dict:
    """`avisos` recebe o que o fechamento ignorou da redação, para o agente corrigir o itens.json."""
    marcar_pendencias(base, itens)
    bloco = {b["id"]: b for b in base["blocos"]}
    peca = {p["ordem"]: p for p in base["pecas"]}
    polo_da_peca = {p["ordem"]: p["polo"] for p in base["pecas"]}
    lado_do_bloco = lambda i: LADOS.get(polo_da_peca.get(bloco[i]["peca"], ""), "")  # noqa: E731

    # ------------------------------------------------ esboço: o código numera pretensões e pontos
    pretensoes = [x for x in itens["questoes"] if not x.get("pai")]
    ordenadas = []
    for n, p in enumerate(pretensoes, 1):
        p.update(numero=str(n), nivel=1)
        ordenadas.append(p)
        for k, f in enumerate([x for x in itens["questoes"] if x.get("pai") == p["id"]], 1):
            f.update(numero=f"{n}.{k}", nivel=2)
            ordenadas.append(f)
    itens["questoes"] = ordenadas
    filhos = {p["id"]: [x for x in ordenadas if x.get("pai") == p["id"]] for p in pretensoes}
    folhas = [x for x in ordenadas if x.get("pai") or not filhos[x["id"]]]   # onde fatos e parágrafos se ligam
    questao = {x["id"]: x for x in ordenadas}
    questoes_txt = {x["id"]: x["texto"] for x in folhas}
    pretensoes_txt = {x["id"]: x["texto"] for x in pretensoes}

    def _trechos(ids: list[str]) -> list[dict]:
        return [_trecho(bloco[i], peca) for i in ids if i in bloco]

    capa = base["capa"]
    partes = re.search(r"Partes(.*?)(?:\n\s*Documentos\s*\n|$)", capa, re.S)
    partes_txt = re.sub(r"[ \t]{2,}", "  ", partes.group(1)).strip()[:1500] if partes else ""
    organizacoes = [e for e in itens["elenco"] if e.get("tipo") != "pessoa"]
    quem_e_quem = {"partes_do_processo": [{"nome": e["nome"], "papel": e.get("papel", "")} for e in organizacoes]}

    # ------------------------------------------------ elenco: o Jev dá o polo de cada participante
    q0: dict[str, dict] = {}
    normalizados = [(b, autoria.plano(leitura.normalizar(b["texto"]))) for b in base["blocos"] if not b["titulo"]]
    for n, x in enumerate(itens["elenco"]):
        nome = autoria.plano(_sem_parenteses(x["nome"]))
        x["_mencoes"] = [b["id"] for b, texto in normalizados if nome and nome in texto]
        q0[f"elenco{n}|polo"] = P.polo_do_participante(x["nome"], x.get("papel", ""), partes_txt, _trechos(x["_mencoes"][:MAX_TRECHOS]))
    for a in range(len(itens["elenco"])):
        for b_ in range(a + 1, len(itens["elenco"])):
            na, nb = _sem_parenteses(itens["elenco"][a]["nome"]), _sem_parenteses(itens["elenco"][b_]["nome"])
            if min(len(na), len(nb)) >= 4 and (na in nb or nb in na):
                q0[f"elenco{a}|mesmo|{b_}"] = P.mesmo_participante(
                    {k: itens["elenco"][a].get(k, "") for k in ("nome", "papel")}, {k: itens["elenco"][b_].get(k, "") for k in ("nome", "papel")})
    r0 = jevx.lote(q0, state="Participantes de um processo judicial brasileiro.")
    for n, x in enumerate(itens["elenco"]):
        c = r0[f"elenco{n}|polo"]
        x["polo_agente"] = x.get("polo")
        x["polo"], x["polo_prob"] = P.ROTULO_POLO[c["choice"]], round(c["probabilities"][c["choice"]], 3)
    autoria.normalizar_elenco(itens["elenco"])
    autores = [e["nome"] for e in organizacoes if e["polo"] == "ativo"]
    reus = [e["nome"] for e in organizacoes if e["polo"] == "passivo"]

    # ------------------------------------------------ rodada principal de perguntas ao Jev
    q: dict[str, dict] = {}
    q["resumo|sustenta"] = P.sustenta(itens["resumo"]["texto"], _trechos(itens["resumo"]["blocos"]))
    caso = itens["caso"]
    q["caso|sustenta"] = P.sustenta(caso["resposta"], _trechos(caso["blocos"]))
    for x in ordenadas:
        q[f"{x['id']}|trata"] = P.trata(x["texto"], _trechos(x["blocos"]))
        if x.get("pai"):
            q[f"{x['id']}|pertence"] = P.ponto_da_pretensao(questao[x["pai"]]["texto"], x["texto"])
        for lado in ("autor", "reu"):
            if x.get(lado):
                q[f"{x['id']}|{lado}"] = P.sustenta(f"Sobre \"{x['texto']}\", a {ROTULO_LADO[lado]} sustenta: {x[lado]['texto']}",
                                                    _trechos(x[lado]["blocos"]))
    # Como a decisão tratou cada ponto: o Jev lê a decisão inteira, sem ver o que o agente indicou.
    # Decisão final: a última sentença ou acórdão; sem eles, a decisão com mais parágrafos de fundamento.
    fundamentos = {p["ordem"]: sum(1 for b in base["blocos"] if b["peca"] == p["ordem"] and b["jev"].get("fundamento", 0) >= P.SIM)
                   for p in base["pecas"] if p["tratamento"] == "decisão"}
    finais = [p for p in base["pecas"] if p["ordem"] in fundamentos and p["tipo"] in ("sentenca", "acordao_deste_processo")] \
        or sorted((p for p in base["pecas"] if p["ordem"] in fundamentos), key=lambda p: (fundamentos[p["ordem"]], p["ordem"]))
    texto_da_decisao: dict[int, list[dict]] = {}
    for x in folhas:
        if x.get("posterior_a_decisao"):
            continue
        citados = [i for i in x.get("blocos_decisao") or [] if i in bloco]
        x["decisao_peca"] = bloco[citados[0]]["peca"] if citados else finais[-1]["ordem"] if finais else None
        if x["decisao_peca"] is None:
            continue
        if x["decisao_peca"] not in texto_da_decisao:
            da_peca = [b for b in base["blocos"] if b["peca"] == x["decisao_peca"] and not b["titulo"]]
            if sum(len(b["texto"]) for b in da_peca) > MAX_DECISAO:
                da_peca = [b for b in da_peca if max(b["jev"].get(c, 0) for c in ("decisao", "fundamento", "controversia")) >= P.NAO]
            texto_da_decisao[x["decisao_peca"]] = [_trecho(b, peca) for b in da_peca]
        q[f"{x['id']}|na_decisao"] = P.na_decisao(x["texto"], autores, reus, texto_da_decisao[x["decisao_peca"]])
    # Em que peça cada ponto é discutido: cada parágrafo de tese, fundamento ou controvérsia.
    examinados = [b for b in base["blocos"] if questoes_txt and not b["titulo"] and b["literal"]
                  and peca[b["peca"]]["tratamento"] in ("argumento", "decisão")
                  and any(b["jev"].get(c, 0) >= P.SIM for c in P.PARAGRAFO_DE_QUESTAO)]
    for b in examinados:
        tipo = peca[b["peca"]]["tipo"]
        q[f"{b['id']}|questao"] = P.questao_do_paragrafo(b, tipo, questoes_txt)
        q[f"{b['id']}|trata_questao"] = P.trata_alguma(b, tipo, questoes_txt)
    # A pretensão escrita pelo agente prevalece; sem ela, ou se inválida, o Jev escolhe.
    escritas = {}
    for x in itens["pedidos"]:
        valor = x.get("pretensao")
        if valor in (None, ""):
            continue
        if isinstance(valor, str) and (valor == P.ANDAMENTO or valor in pretensoes_txt):
            escritas[x["id"]] = valor
        elif avisos is not None:
            avisos.append(f"pedidos {x['id']}: `pretensao` {valor!r} não é o id de uma questão sem `pai` nem "
                          f"\"{P.ANDAMENTO}\"; o fechamento escolheu a pretensão")
    for x in itens["pedidos"]:
        quem = x.get("quem_pede") or "A parte"
        q[f"{x['id']}|sustenta"] = P.sustenta(f"{quem} pede: {x['texto']}", _trechos(x["blocos"]))
        if x.get("blocos_decisao"):
            q[f"{x['id']}|desfecho"] = P.desfecho(quem, x["texto"], _trechos(x["blocos_decisao"]))
        if pretensoes_txt and x["id"] not in escritas:
            q[f"{x['id']}|pretensao"] = P.pretensao_do_pedido(quem, x["texto"], pretensoes_txt)
    # Pedido posterior de outra parte: pode existir só para que um pedido anterior seja negado.
    posicao = {b["id"]: n for n, b in enumerate(base["blocos"])}
    inicio = {x["id"]: min((posicao[i] for i in x["blocos"] if i in posicao), default=len(posicao)) for x in itens["pedidos"]}
    for x in itens["pedidos"]:
        for y in itens["pedidos"]:
            if inicio[x["id"]] > inicio[y["id"]] and (x.get("quem_pede") or "").lower() != (y.get("quem_pede") or "").lower():
                q[f"{x['id']}|contra|{y['id']}"] = P.pedido_contrario(x, y)
    for x in itens["fatos"]:
        q[f"{x['id']}|sustenta"] = P.sustenta(x["texto"], _trechos(x["blocos"]))
        for f in folhas:
            q[f"{x['id']}|ponto|{f['id']}"] = P.fato_no_ponto(x["texto"], f["texto"])
    for x in itens["elementos"]:
        trechos = _trechos(x["blocos"])
        q[f"{x['id']}|sustenta"] = P.elemento(x["nome"], trechos)
        q[f"{x['id']}|categoria"] = P.categoria(x["nome"], trechos)
    # Autoridades: o que a decisão faz com cada uma e se a explicação do agente confere com o trecho.
    # Julgado ou norma com dois nomes: o agente indica, o código junta as citações e o Jev confere.
    citadas = {a["nome"]: a for a in base["autoridades"]}
    juntadas = []
    for x in itens["autoridades"]:
        for outro in x.get("mesmo_que") or []:
            if x["nome"] in citadas and outro in citadas and outro != x["nome"]:
                a, b_ = citadas[x["nome"]], citadas.pop(outro)
                nome = f"{a['nome']} ({b_['nome']})"
                juntos = list(dict.fromkeys(a["blocos"] + b_["blocos"]))
                q[f"{a['id']}|mesma|{b_['id']}"] = P.mesma_autoridade(a["nome"], b_["nome"], _trechos((a["blocos"][:3] + b_["blocos"][:3])))
                citadas[x["nome"]] = a | {"nome": nome, "blocos": juntos, "pecas": sorted(set(a["pecas"]) | set(b_["pecas"])),
                                          "trechos": a.get("trechos", []) + b_.get("trechos", [])}
                juntadas.append((a["id"], nome, b_["id"]))
                x["_nome"] = nome
    da_base = sorted(citadas.values(), key=lambda a: -len(a["blocos"]))
    explicacao = {x.pop("_nome", x["nome"]): x["explicacao"] for x in itens["autoridades"] if x.get("explicacao")}
    for a in da_base:
        na_decisao = [i for i in a["blocos"] if peca[bloco[i]["peca"]]["tratamento"] == "decisão"]
        if na_decisao:
            q[f"{a['id']}|tratamento"] = P.tratamento_da_autoridade(a["nome"], _trechos(na_decisao[:MAX_TRECHOS]))
        textos = [{"peca": "texto da norma ou do julgado", "texto": bloco[t["bloco"]]["texto"] if t["origem"] == "peça" else t["texto"]}
                  for t in a.get("trechos", [])]
        if a["nome"] in explicacao and textos:
            q[f"{a['id']}|explicacao"] = P.sustenta(f"{a['nome']} estabelece: {explicacao[a['nome']]}", textos)
    # Item que só cita página em imagem não tem trecho de texto para o Jev conferir.
    q = {k: v for k, v in q.items() if v["instructions"].get("trechos", v["instructions"].get("trechos_da_decisao", [1]))}
    r = jevx.lote(q, state=quem_e_quem)

    def noul(chave: str):
        return round(r[chave]["noul"], 3) if chave in r else None

    def escolha(chave: str, rotulos: dict | None = None):
        if chave not in r:
            return None, None
        c = r[chave]["choice"]
        return (rotulos[c] if rotulos else c), round(r[chave]["probabilities"][c], 3)

    itens["resumo"]["apoio"] = noul("resumo|sustenta")
    if caso:
        caso["apoio"] = noul("caso|sustenta")

    # ------------------------------------------------ questões: onde são discutidas e como foram decididas
    discutida: dict[str, dict[int, list[str]]] = {}
    bloco_questao: dict[str, str] = {}
    for b in examinados:
        if any(f"{b['id']}|{q}" not in r for q in ("questao", "trata_questao")):
            continue
        esc, trata = r[f"{b['id']}|questao"], r[f"{b['id']}|trata_questao"]
        if trata["noul"] > P.QUESTAO_TRATA and esc["probabilities"][esc["choice"]] > P.QUESTAO_ESCOLHA:
            discutida.setdefault(esc["choice"], {}).setdefault(b["peca"], []).append(b["id"])
            bloco_questao[b["id"]] = esc["choice"]
    for x in ordenadas:
        x["apoio"] = noul(f"{x['id']}|trata")
        x["pertence"] = noul(f"{x['id']}|pertence")
        x["discutida_em"] = [{"peca": n, "lado": LADOS.get(polo_da_peca[n], ""), "blocos": ids}
                             for n, ids in sorted(discutida.get(x["id"], {}).items())]
        for lado in ("autor", "reu"):
            if x.get(lado):
                x[lado]["apoio"] = noul(f"{x['id']}|{lado}")
                x[lado]["de_outro_polo"] = [i for i in x[lado]["blocos"] if i in bloco and lado_do_bloco(i) not in (lado, "")]
        d = r.get(f"{x['id']}|na_decisao")
        x["na_decisao_jev"] = P.ROTULO_NA_DECISAO[d["choice"]] if d else None
        x["na_decisao_jev_prob"] = d["probabilities"][d["choice"]] if d else None
        x["na_decisao_apoio"] = round(sum(v for k, v in d["probabilities"].items()
                                          if P.ROTULO_NA_DECISAO[k] == x.get("na_decisao")), 3) if d else None

    for x in itens["pedidos"]:
        x["apoio"] = noul(f"{x['id']}|sustenta")
        d = r.get(f"{x['id']}|desfecho")
        x["resultado_jev"] = P.RESULTADO_DO_DESFECHO[d["choice"]] if d else None
        x["resultado_apoio"] = round(sum(v for k, v in d["probabilities"].items()
                                         if P.RESULTADO_DO_DESFECHO[k] == x["resultado"]), 3) if d else None
        x["pretensao"], x["pretensao_prob"] = (escritas[x["id"]], None) if x["id"] in escritas else escolha(f"{x['id']}|pretensao")
        # Só conta o pedido combatido cuja decisão veio depois deste pedido: decisão anterior não o examinou.
        alvos = sorted(((r[f"{x['id']}|contra|{y['id']}"]["noul"], y) for y in itens["pedidos"]
                        if r.get(f"{x['id']}|contra|{y['id']}", {}).get("noul", 0) >= P.CONTRARIO
                        and max((posicao.get(i, -1) for i in y.get("blocos_decisao") or []), default=-1) > inicio[x["id"]]),
                       key=lambda par: -par[0])
        x["contrario_de"] = [{"pedido": y["id"], "prob": round(p, 3), "resultado_esperado": P.RESULTADO_CONTRARIO[y["resultado"]]}
                             for p, y in alvos]
    for x in itens["elementos"]:
        x["apoio"] = noul(f"{x['id']}|sustenta")
        x["categoria"], x["categoria_prob"] = escolha(f"{x['id']}|categoria", P.ROTULO_CATEGORIA)
        x["categoria"] = x["categoria"] or ""

    # ------------------------------------------------ fatos: data, pontos, prova e situação
    argumento = {"Polo ativo": [], "Polo passivo": []}
    provas = []
    for b in base["blocos"]:
        p = peca[b["peca"]]
        if p["tratamento"] == "argumento" and p["polo"] in argumento and not b["titulo"]:
            argumento[p["polo"]].append(b)
        if p["tratamento"] == "prova" and not b["titulo"] and b["literal"] and len(b["texto"]) >= 40:
            provas.append(b)
    a_buscar: dict[str, list[dict]] = {"Polo ativo": [], "Polo passivo": []}
    sem_prova = []
    for x in itens["fatos"]:
        x["apoio"] = noul(f"{x['id']}|sustenta")
        datas = {d for i in x["blocos"] if i in bloco for d in bloco[i]["datas"] + leitura.datas(peca[bloco[i]["peca"]]["data"])}
        x["data_confere"] = (not x.get("data")) or any(d.startswith(x["data"]) or x["data"].startswith(d) for d in datas) \
            or (len(x["data"]) == 4 and any(re.search(rf"\b{x['data']}\b", bloco[i]["texto"]) for i in x["blocos"] if i in bloco))
        ligacoes = sorted(((f["id"], noul(f"{x['id']}|ponto|{f['id']}")) for f in folhas), key=lambda kv: -kv[1])
        x["importa"] = ligacoes[0][1] if ligacoes else None
        x["questoes"] = [{"id": i, "prob": p} for i, p in ligacoes if p >= P.SIM]
        x["provas"] = [i for i in x["blocos"] if i in bloco and peca[bloco[i]["peca"]]["tratamento"] == "prova"]
        if not x["provas"] and provas:
            sem_prova.append(x)
        polos = _polos(x, bloco, polo_da_peca)
        x["polos"] = sorted(polos)
        x["contestado_por"] = ""
        if folhas and x["importa"] < P.NAO:
            x.update(situacao="", detalhe="fato de contexto ou de andamento", situacao_prob=None, trecho_resposta=None)
        elif len(polos) == 2:
            x.update(situacao="não contestado", detalhe="afirmado pelos dois polos", situacao_prob=None, trecho_resposta=None)
        elif len(polos) == 1:
            outro = "Polo passivo" if polos == {"Polo ativo"} else "Polo ativo"
            if argumento[outro]:
                x["_outro"] = outro
                a_buscar[outro].append(x)
            else:
                x.update(situacao="", detalhe="não há peça da outra parte", situacao_prob=None, trecho_resposta=None)
        else:
            x.update(situacao="", detalhe="registrado em decisão ou em documento sem polo", situacao_prob=None, trecho_resposta=None)

    q2: dict[str, dict] = {}
    for outro, fatos in a_buscar.items():
        if not fatos:
            continue
        linhas = [b["texto"] for b in argumento[outro]]
        achados = jevx.buscar(linhas, [x["texto"] for x in fatos], top=3, formato=buscar.AFIRMACAO)
        for x, achado in zip(fatos, achados):
            x["_existe"] = achado["existe"]
            # Os três trechos mais prováveis da outra parte: a negativa pode não estar no primeiro.
            x["_candidatos"] = [argumento[outro][l["n"] - 1] for l in achado["linhas"]] if achado["existe"] >= P.NAO else []
            for k, candidato in enumerate(x["_candidatos"]):
                q2[f"{x['id']}|{k}"] = P.posicao(x["texto"], _trecho(candidato, peca))
    # Prova juntada: o fato que só cita petição é procurado nos documentos de prova.
    if sem_prova:
        achados = jevx.buscar([b["texto"] for b in provas], [x["texto"] for x in sem_prova], top=1, formato=buscar.AFIRMACAO)
        for x, achado in zip(sem_prova, achados):
            if achado["existe"] >= P.SIM and achado["linhas"]:
                x["_prova"] = provas[achado["linhas"][0]["n"] - 1]
                q2[f"{x['id']}|prova"] = P.sustenta(x["texto"], [_trecho(x["_prova"], peca)])
    r2 = jevx.lote(q2, state=quem_e_quem)
    for x in sem_prova:
        candidato = x.pop("_prova", None)
        if candidato and r2[f"{x['id']}|prova"]["noul"] >= P.SIM:
            x["provas"] = [candidato["id"]]
            x["prova_prob"] = round(r2[f"{x['id']}|prova"]["noul"], 3)
    for fatos in a_buscar.values():
        for x in fatos:
            existe, candidatos, outro = x.pop("_existe"), x.pop("_candidatos"), LADOS[x.pop("_outro")]
            respostas = [(c["id"], r2[f"{x['id']}|{k}"]["probabilities"]) for k, c in enumerate(candidatos)]
            nega = max(respostas, key=lambda r: r[1]["nega"], default=None)
            admite = max(respostas, key=lambda r: r[1]["admite"], default=None)
            if nega and nega[1]["nega"] >= P.SIM:
                x.update(situacao="contestado", detalhe="negado pela outra parte", contestado_por=outro,
                         situacao_prob=round(nega[1]["nega"], 3), trecho_resposta=nega[0])
            elif admite and admite[1]["admite"] >= P.SIM:
                x.update(situacao="não contestado", detalhe="admitido pela outra parte",
                         situacao_prob=round(admite[1]["admite"], 3), trecho_resposta=admite[0])
            elif not respostas or (existe < P.SIM and all(p["nao_trata"] >= P.SIM for _, p in respostas)):
                prob = 1 - existe if not respostas else min(p["nao_trata"] for _, p in respostas)
                x.update(situacao="não contestado", detalhe="sem resposta da outra parte",
                         situacao_prob=round(prob, 3), trecho_resposta=None)
            else:
                duvida = max(respostas, key=lambda r: max(r[1]["nega"], r[1]["admite"]))
                x.update(situacao="incerto", detalhe="a resposta da outra parte não deixa clara a posição",
                         situacao_prob=round(max(duvida[1]["nega"], duvida[1]["admite"]), 3), trecho_resposta=duvida[0])
    # Fatos-chave: os mais ligados a cada ponto.
    for x in itens["fatos"]:
        x["chave"] = False
    for f in folhas:
        ligados = sorted(((l["prob"], x) for x in itens["fatos"] for l in x["questoes"] if l["id"] == f["id"]), key=lambda t: -t[0])
        for _, x in ligados[:CHAVE_POR_QUESTAO]:
            x["chave"] = True

    # ------------------------------------------------ elenco: polo, fatos e questões de cada participante
    assinantes = [nome for p in base["pecas"] for nome in leitura.signatarios(p)]
    tudo = autoria.plano(leitura.normalizar(" ".join([capa, *assinantes] + [b["texto"] for b in base["blocos"]])))
    for n, x in enumerate(itens["elenco"]):
        nome = autoria.plano(_sem_parenteses(x["nome"]))
        x["consta"] = bool(nome and nome in tudo)
        x["mencoes"] = len(x.pop("_mencoes"))
        nomes = [t for t in (leitura.normalizar(x["nome_curto"]), _sem_parenteses(x["nome"])) if len(t) >= 3]
        x["fatos"] = [f["id"] for f in itens["fatos"]
                      if any(re.search(rf"(?<!\w){re.escape(t)}(?!\w)", leitura.normalizar(f["texto"])) for t in nomes)]
        ligadas = {l["id"] for f in itens["fatos"] if f["id"] in x["fatos"] for l in f["questoes"]}
        x["questoes"] = [q_["id"] for q_ in folhas if q_["id"] in ligadas]
        parte = x.get("tipo") != "pessoa" and _sem_parenteses(x["nome"]) in leitura.normalizar(partes_txt)
        x["chave"] = bool(parte or len(x["fatos"]) >= 3)
    duplicados = []
    for chave, resposta in r0.items():
        partes_chave = chave.split("|")
        if len(partes_chave) == 3 and partes_chave[1] == "mesmo" and resposta["noul"] >= P.NAO:
            a, b_ = itens["elenco"][int(partes_chave[0][6:])], itens["elenco"][int(partes_chave[2])]
            duplicados.append((a["nome_curto"], b_["nome_curto"], round(resposta["noul"], 3)))

    # ------------------------------------------------ documentos de prova e peças do processo
    fatos_do_bloco: dict[int, set[str]] = {}
    for f in itens["fatos"]:
        for i in set(f["blocos"]) | set(f["provas"]):
            if i in bloco:
                fatos_do_bloco.setdefault(bloco[i]["peca"], set()).add(f["id"])
    fato = {f["id"]: f for f in itens["fatos"]}
    documentos, pecas = [], []
    for p in base["pecas"]:
        if p["tratamento"] == "fora":
            continue
        registro = {"id": _nome_curto_da_peca(p), "nome_curto": _nome_curto_da_peca(p), "ordem": p["ordem"],
                    "nome": p["nome"], "tipo": P.ROTULO_TIPO[p["tipo"]], "data": p["data"], "lado": LADOS.get(p["polo"], ""),
                    "paginas": f"{p['pagina_inicial']}–{p['pagina_final']}"}
        do_doc = sorted(fatos_do_bloco.get(p["ordem"], ()), key=lambda i: int(re.sub(r"\D", "", i) or 0))
        if p["tratamento"] == "prova":
            ligadas = {l["id"] for i in do_doc for l in fato[i]["questoes"]}
            documentos.append(registro | {"fatos": do_doc, "questoes": [f["id"] for f in folhas if f["id"] in ligadas],
                                          "chave": any(fato[i]["chave"] for i in do_doc)})
        else:
            discute = [f["id"] for f in folhas if p["ordem"] in discutida.get(f["id"], {})]
            pecas.append(registro | {"fatos": do_doc, "questoes": discute, "chave": p["tipo"] in PECAS_CHAVE})

    # ------------------------------------------------ autoridades: quem cita, questões, decisão e trechos
    ha_decisao = any(p["tratamento"] == "decisão" for p in base["pecas"])
    # Trechos que cada ponto cita (o ponto, as posições e a decisão): autoridade citada neles também trata do ponto.
    blocos_do_ponto = {f["id"]: set(f.get("blocos") or []) | set(f.get("blocos_decisao") or [])
                       | {i for lado in ("autor", "reu") for i in (f.get(lado) or {}).get("blocos", [])} for f in folhas}
    autoridades = []
    for a in da_base:
        lados = sorted({lado_do_bloco(i) for i in a["blocos"]} - {""})
        contagem: dict[str, int] = {}
        for i in a["blocos"]:
            ligados = {bloco_questao[i]} if i in bloco_questao else set()
            ligados |= {f for f, ids in blocos_do_ponto.items() if i in ids}
            for f in ligados:
                contagem[f] = contagem.get(f, 0) + 1
        tratamento, prob = escolha(f"{a['id']}|tratamento", P.ROTULO_TRATAMENTO)
        x = {"id": a["id"], "nome": a["nome"], "tipo": a["tipo"], "citacoes": len(a["blocos"]), "blocos": a["blocos"],
             "pecas": a["pecas"], "citada_por": lados,
             "questoes": [{"id": f["id"], "citacoes": contagem[f["id"]]} for f in folhas if f["id"] in contagem],
             "na_decisao": tratamento or ("não citada" if ha_decisao else None), "na_decisao_prob": prob,
             "trechos": a.get("trechos", []), "explicacao": explicacao.get(a["nome"], ""),
             "explicacao_apoio": noul(f"{a['id']}|explicacao")}
        x["chave"] = x["na_decisao"] in ("aplicada", "afastada") or ({"autor", "reu"} <= set(lados) and bool(x["questoes"]))
        if PROCESSUAL.search(a["nome"]) and not x["questoes"]:
            x["chave"] = False   # norma de processo ou de custas só é chave quando trata de um ponto
        autoridades.append(x)

    # ------------------------------------------------ contadores por questão, com a soma dos pontos na pretensão
    def contar(ids: set[str]) -> dict:
        fatos = [f for f in itens["fatos"] if any(l["id"] in ids for l in f["questoes"])]
        return {"fatos": len(fatos), "nao_contestados": sum(f.get("situacao") == "não contestado" for f in fatos),
                "contestados": sum(f.get("situacao") == "contestado" for f in fatos), "fatos_chave": sum(f["chave"] for f in fatos),
                "autoridades": sum(any(l["id"] in ids for l in a["questoes"]) for a in autoridades),
                "documentos": sum(bool(ids & set(d["questoes"])) for d in documentos),
                "pecas": sum(bool(ids & set(p["questoes"])) for p in pecas),
                "participantes": sum(bool(ids & set(e["questoes"])) for e in itens["elenco"])}

    for x in ordenadas:
        ids = {x["id"]} | {f["id"] for f in filhos.get(x["id"], [])}
        x["contadores"] = contar(ids) | {"pedidos": sum(p.get("pretensao") in ids for p in itens["pedidos"])}
        x["chave"] = (x.get("na_decisao_jev") or x.get("na_decisao")) in ("a favor de quem pede", "a favor de quem responde")

    # ------------------------------------------------ MAD: palavras de valor e modo de fundamentação
    valores = []
    for b in base["blocos"]:
        for palavra, v in b["jev"].get("valor", {}).items():
            if v["usa"] < P.NAO:
                continue
            onde, melhor = max(v["apoio"].items(), key=lambda kv: kv[1], default=(None, 0.0))
            situacao = "localizado" if melhor >= P.SIM else "não localizado" if melhor < P.NAO else "incerto"
            valores.append({"id": f"V{len(valores) + 1}", "palavra": palavra, "bloco": b["id"], "usa": v["usa"],
                            "apoio": situacao, "apoio_prob": round(melhor, 3), "questao": bloco_questao.get(b["id"]),
                            "bloco_apoio": onde if situacao != "não localizado" else None})
    modos = []
    for b in base["blocos"]:
        if b["jev"].get("fundamento", 0) >= P.SIM and "modo" in b["jev"]:
            nome, prob = max(b["jev"]["modo"].items(), key=lambda kv: kv[1])
            modos.append({"bloco": b["id"], "modo": P.ROTULO_MODO[nome], "prob": prob, "fundamento": b["jev"]["fundamento"],
                          "questao": bloco_questao.get(b["id"])})

    # ------------------------------------------------ o que ficou sem ligação (código)
    lacunas = []
    for x in itens["pedidos"]:
        if x["resultado"] == "não apreciado" or not x.get("blocos_decisao"):
            lacunas.append({"item": x["id"], "lacuna": "pedido sem decisão que o aprecie"})
    com_peca = {lado for lado in ("autor", "reu") if argumento["Polo ativo" if lado == "autor" else "Polo passivo"]}
    for x in ordenadas:
        if x["nivel"] == 1 and not filhos[x["id"]]:
            lacunas.append({"item": x["numero"], "lacuna": "pretensão sem ponto a decidir"})
        if x in folhas:
            for lado in sorted(com_peca):
                if not x.get(lado):
                    lacunas.append({"item": x["numero"], "lacuna": f"ponto sem posição da {ROTULO_LADO[lado]}"})
    ligados = {x["id"]: sum(len(d["blocos"]) for d in x["discutida_em"]) for x in folhas}
    for x in folhas:
        if sum(ligados.values()) >= 20 and ligados[x["id"]] > sum(ligados.values()) / 2:
            lacunas.append({"item": x["numero"], "lacuna": f"ponto concentra {ligados[x['id']]} dos {sum(ligados.values())} "
                            "parágrafos ligados a questões e pode ser dividido"})
    soltas = [b["id"] for b in examinados if b["jev"].get("tese", 0) >= P.SIM and b["id"] not in bloco_questao
              and r[f"{b['id']}|trata_questao"]["noul"] < P.NAO]
    if soltas:
        lacunas.append({"item": "teses", "lacuna": f"{len(soltas)} parágrafos de tese não cabem em nenhum ponto: "
                        + ", ".join(soltas[:12]) + ("…" if len(soltas) > 12 else "")})
    for x in itens["fatos"]:
        if folhas and x["importa"] >= P.NAO and not x["questoes"]:
            lacunas.append({"item": x["id"], "lacuna": "fato sem ponto a que se ligue"})
    for a in autoridades:
        if a["na_decisao"] == "não citada" and set(a["citada_por"]) & {"autor", "reu"} and a["questoes"]:
            lacunas.append({"item": a["id"], "lacuna": f"{a['nome']}: citada pelas partes e não citada pela decisão"})
        if (a["chave"] or a["explicacao"]) and any(t.get("posterior_a_peca") for t in a["trechos"]):
            lacunas.append({"item": a["id"], "lacuna": f"{a['nome']}: o trecho da base de normas é de versão posterior à peça"})
    for v in valores:
        if v["usa"] >= P.SIM and v["apoio"] == "não localizado":
            lacunas.append({"item": v["id"], "lacuna": f"palavra de valor \"{v['palavra']}\" sem circunstância do caso localizada"})

    conferir = []

    def faixa(item_id: str, o_que: str, prob) -> None:
        if prob is not None and prob < P.SIM:
            conferir.append({"item": item_id, "o_que": o_que, "prob": prob,
                             "motivo": "não sustentado pelo trecho" if prob < P.NAO else "dúvida do Jev"})

    faixa("caso", "resposta central sustentada pelos trechos", caso.get("apoio"))
    faixa("resumo", "resumo sustentado pelos trechos", itens["resumo"]["apoio"])
    for x in ordenadas:
        faixa(x["numero"], "trechos tratam da questão", x["apoio"])
        faixa(x["numero"], "o ponto pertence à pretensão", x["pertence"])
        for lado in ("autor", "reu"):
            if x.get(lado):
                faixa(x["numero"], f"posição da {ROTULO_LADO[lado]} sustentada pelos trechos", x[lado]["apoio"])
                if x[lado]["de_outro_polo"]:
                    conferir.append({"item": x["numero"], "o_que": f"posição da {ROTULO_LADO[lado]}", "prob": None,
                                     "motivo": "cita trecho de peça de outro polo: " + ", ".join(x[lado]["de_outro_polo"])})
        if divergencia_decisao(x, bloco, peca):
            conferir.append({"item": x["numero"], "o_que": f"na decisão: \"{x['na_decisao']}\"", "prob": x["na_decisao_apoio"],
                             "motivo": f"o Jev leu na decisão: \"{x['na_decisao_jev']}\""})
    for x in itens["pedidos"]:
        faixa(x["id"], "pedido sustentado pelo trecho", x["apoio"])
        faixa(x["id"], "pretensão a que o pedido pertence", x["pretensao_prob"])
        if x["resultado_jev"] and x["resultado_jev"] != x["resultado"]:
            conferir.append({"item": x["id"], "o_que": f"resultado \"{x['resultado']}\"", "prob": x["resultado_apoio"],
                             "motivo": f"o Jev leu na decisão o resultado \"{x['resultado_jev']}\""})
        else:
            faixa(x["id"], f"resultado \"{x['resultado']}\" lido na decisão", x["resultado_apoio"])
        if not x.get("posterior_a_decisao") and x["contrario_de"] and x["resultado"] not in {c["resultado_esperado"] for c in x["contrario_de"]}:
            c = x["contrario_de"][0]
            conferir.append({"item": x["id"], "o_que": f"resultado \"{x['resultado']}\"", "prob": c["prob"],
                             "motivo": f"pede a rejeição de {c['pedido']}, decidido depois; "
                                       f"o resultado esperado seria \"{c['resultado_esperado']}\""})
    for x in itens["fatos"]:
        faixa(x["id"], "fato sustentado pelo trecho", x["apoio"])
        if not x["data_confere"]:
            conferir.append({"item": x["id"], "o_que": f"data {x['data']}", "prob": None, "motivo": "a data não consta dos trechos citados"})
        if x.get("situacao") == "incerto":
            conferir.append({"item": x["id"], "o_que": "situação do fato", "prob": x["situacao_prob"], "motivo": x["detalhe"]})
    for x in itens["elementos"]:
        faixa(x["id"], "elemento invocado no trecho", x["apoio"])
        faixa(x["id"], f"categoria \"{x['categoria']}\"", x["categoria_prob"])
    for x in itens["elenco"]:
        if not x["consta"]:
            conferir.append({"item": x["nome_curto"], "o_que": "nome do elenco", "prob": None, "motivo": "o nome não consta das peças com essa grafia"})
        faixa(x["nome_curto"], f"polo \"{x['polo']}\"", x["polo_prob"])
    for a, b_, prob in duplicados:
        conferir.append({"item": a, "o_que": f"pode ser o mesmo participante que {b_}", "prob": prob,
                         "motivo": "nomes parecidos" if prob < P.SIM else "o Jev lê os dois como o mesmo participante"})
    for a_id, nome, b_id in juntadas:
        faixa(a_id, f"{nome}: dois nomes da mesma autoridade", noul(f"{a_id}|mesma|{b_id}"))
    for a in autoridades:
        faixa(a["id"], f"{a['nome']}: \"{a['na_decisao']}\" pela decisão", a["na_decisao_prob"])
        faixa(a["id"], f"{a['nome']}: explicação confere com o trecho", a["explicacao_apoio"])
    for v in valores:
        if v["usa"] < P.SIM:
            faixa(v["id"], f"\"{v['palavra']}\" qualifica algo do caso", v["usa"])
        elif v["apoio"] == "incerto":
            faixa(v["id"], f"circunstância que sustenta \"{v['palavra']}\"", v["apoio_prob"])
    for p in base["pecas"]:
        if p["tipo_prob"] is not None:
            faixa(f"peça {p['ordem']}", f"tipo \"{P.ROTULO_TIPO[p['tipo']]}\"", p["tipo_prob"])

    fora = [{"peca": p["ordem"], "nome": p["nome"], "tipo": P.ROTULO_TIPO[p["tipo"]],
             "motivo": "sem texto legível" if p.get("sem_texto") else "peça sem argumento, decisão ou prova do caso"}
            for p in base["pecas"] if p["tratamento"] == "fora"]
    nao_previstas = [{"bloco": b["id"], "situacao": "texto do bloco não localizado literalmente na página; ficou fora da análise"}
                     for b in base["blocos"] if not b["literal"] and peca[b["peca"]]["tratamento"] != "fora"]
    nao_previstas += [{"bloco": i.get("id") or f"IMG:{i['peca']}:{i['pagina']}", "situacao": "página em imagem sem conteúdo útil segundo o Jev"}
                      for i in base["imagens"] if i["util"] < P.NAO]
    mapa = {**{k: itens[k] for k in ("resumo",) + LISTAS}, "pedidos_descartados": itens["pedidos_descartados"],
            "caso": caso, "decisoes": itens.get("decisoes") or [],
            "autoridades": autoridades, "documentos": documentos, "pecas": pecas, "bloco_questao": bloco_questao,
            "valores": valores, "modos": modos, "lacunas": lacunas, "conferir": conferir, "fora": fora,
            "nao_previstas": nao_previstas}
    identificar_avisos(mapa, base["pecas"])
    return mapa


def identificar_avisos(mapa: dict, pecas: list[dict]) -> dict:
    """Preserva a referência de máquina e apresenta o apelido da redação junto ao conteúdo."""
    indice = {}
    for lista in DO_MAPA:
        for x in mapa.get(lista, []):
            ident = x.get("id") or x.get("nome_curto")
            if not ident:
                continue
            apelido = next((a for a in x.get("aliases", []) if re.fullmatch(r"[A-Z]+\d+\w*", a)), None)
            if not apelido:
                apelido = x.get("nome_curto") if lista == "elenco" else ident[:10]
            resumo = x.get("rotulo") or x.get("texto") or x.get("nome") or x.get("palavra") or ""
            indice[ident] = {"apelido": apelido, "resumo": " ".join(resumo.split())[:90]}
            if lista == "questoes" and x.get("numero"):
                indice[x["numero"]] = indice[ident]
    for p in pecas:
        nome = f"peça {p['ordem']}"
        indice[p.get("id", nome)] = {"apelido": nome, "resumo": p.get("nome", "")[:90]}
    for aviso in mapa.get("conferir", []):
        ident = aviso["item"]
        aviso.update(indice.get(ident, {"apelido": ident[:10], "resumo": aviso.get("o_que", "")[:90]}))
    return indice


def aplicar_correcoes(mapa: dict, correcoes: list[dict], aplicadas_em: set | None = None) -> int:
    """Correções pedidas pelo jurista: {"id": "F3", "campo": "situacao", "valor": "contestado"} ou {"id": "F3", "excluir": true}."""
    aplicadas = 0
    corrigidos = set()
    for n, c in enumerate(correcoes, 1):
        if not c.get("id"):   # correção da página, aplicada por cronologia.py
            continue
        for lista in DO_MAPA:
            for item in list(mapa.get(lista, [])):
                if c["id"] in (item.get("id"), item.get("nome_curto"), item.get("numero")) or c["id"] in item.get("aliases", []) or (lista == "elenco" and item.get("nome") == c["id"]):
                    corrigidos.update(k for k in (item.get("id"), item.get("numero"), item.get("nome_curto")) if k)
                    if aplicadas_em is not None:
                        aplicadas_em.add(n)
                    if c.get("excluir"):
                        mapa[lista].remove(item)
                    else:
                        item[c["campo"]] = c["valor"]
                        if lista == "questoes" and c["campo"] == "na_decisao":
                            item["na_decisao_corrigida"] = True
                        item["corrigido"] = sorted(set(item.get("corrigido", [])) | {c["campo"]})
                    aplicadas += 1
    if aplicadas:
        ids = {x[k] for lista in DO_MAPA for x in mapa.get(lista, []) for k in ("id", "nome_curto", "numero") if k in x}
        mapa["conferir"] = [x for x in mapa.get("conferir", []) if x["item"] not in corrigidos]
        mapa["lacunas"] = [x for x in mapa.get("lacunas", []) if x["item"] in ids or x["item"].startswith("peça") or x["item"] == "teses"]
    return aplicadas
