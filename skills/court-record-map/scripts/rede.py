"""Página 2 do caso, "A rede do caso": um recorte do grafo em que cada seta é uma frase (sujeito, verbo, objeto).

Uma linha por questão. Questão decidida: a tese de cada lado, um fato que a fundamenta com o documento que o comprova,
as normas que a questão discute ou que uma tese cita e o juízo, que acolhe uma tese e aplica ou afasta normas. Questão
não decidida: linha compacta (tese, questão, tese), com borda tracejada e a situação escrita na questão. As partes
descem por troncos nas margens e entram nas teses que sustentam. O código posiciona tudo; a página sai igual na tela
e no papel.
"""
from __future__ import annotations

import math
import re
from collections import Counter

import autoria
import leitura

LARGURA = 714
X_TA, W_T = 30, 176                 # tese da autora
X_Q, W_Q = 270, 174                 # questão
X_TR = LARGURA - 30 - W_T           # tese das rés
MAX_QUESTOES, MAX_DECIDIDAS, MAX_NORMAS = 6, 3, 2
REACAO = {"admitido pela outra parte": "a outra parte admitiu", "afirmado pelos dois polos": "as duas partes afirmam",
          "sem resposta da outra parte": "a outra parte não respondeu"}
NOTA = {"Pendente": "ainda sem decisão", "Não decidiu": "o juízo não decidiu", "Não tratou": "o juízo não tratou"}
DOC = re.compile(r"Doc\.?\s*(\d+)", re.I)


def altura(texto: str, largura: float, extra: int = 0, px: float = 12.5) -> int:
    """Altura estimada da caixa: o texto quebra pela largura, sem cortes."""
    n = max(1, math.ceil(len(texto) * px * 0.53 / max(40, largura - 20)))
    return n * round(px * 1.3) + 14 + extra


def montar(base: dict, ctx: dict) -> dict:
    m = base["mapa"]
    nomes, info, lado_bloco = ctx["nomes"], ctx["questoes"], ctx["lado_bloco"]
    limpar, verbo_de_ato, data_curta = ctx["limpar"], ctx["verbo_de_ato"], ctx["data_curta"]
    bloco = {b["id"]: b for b in base["blocos"]}
    questao = {q["id"]: q for q in m["questoes"]}
    ordem = list(info)
    decidida = lambda q: info[q]["marca"] in ("autor", "reu")  # noqa: E731

    # ------------------------------------------------ o que entra: decididas, uma pendente, depois as questões-chave
    validas = [q for q in ordem if info[q]["juizo"] != "Prejudicado" and (info[q]["autor"] or info[q]["reu"])]
    escolhidas = [q for q in validas if decidida(q)][:MAX_DECIDIDAS]
    escolhidas += [q for q in validas if info[q]["juizo"] == "Pendente"][:1]
    escolhidas += [q for q in validas if q not in escolhidas and questao[q].get("chave")][:MAX_QUESTOES - len(escolhidas)]
    escolhidas.sort(key=ordem.index)
    partes = dict(ctx["partes"])
    if not partes["autor"] or not escolhidas:
        return {}
    # Quem sustenta cada tese das rés: os autores das peças de onde vêm os trechos dela (regra de autoria.py).
    autores = ctx["autores"] if "autores" in ctx else autoria.autores_das_pecas(base, partes)
    quem_reu: dict[str, list[str]] = {}
    for qid in escolhidas:
        q = questao[qid]
        if q.get("reu"):
            reserva = [i for d in q.get("discutida_em", []) if d["lado"] == "reu" for i in d["blocos"]]
            quem_reu[qid] = autoria.autores_da_tese(q["reu"].get("blocos", []), reserva, "passivo", base, autores)
    contagem = Counter(c for lista in quem_reu.values() for c in lista)
    do_elenco = {e.get("nome_curto"): e for e in m["elenco"]}
    reus = [do_elenco[c] for c, _ in contagem.most_common(2) if c in do_elenco]
    if reus:
        partes["reu"] = reus
    docs = {}
    for d in m.get("documentos", []):
        achado = DOC.search(d["nome"])
        docs[d["ordem"]] = f"Doc. {int(achado.group(1)):02d}" if achado else f"peça {d['ordem']}"
    # Norma na questão só quando um trecho da própria questão a cita; o lado é o da peça desse trecho.
    normas_linha: dict[str, list[tuple]] = {}
    for qid in escolhidas:
        q = questao[qid]
        diretos = set(q.get("blocos") or [])
        diretos |= {i for l in ("autor", "reu") for i in (q.get(l) or {}).get("blocos", [])}
        trechos = diretos | set(q.get("blocos_decisao") or []) | {i for i, x in m["bloco_questao"].items() if x == qid}
        enunciado = " ".join([q.get("rotulo") or "", q["texto"]] +
                              [(q.get(l) or {}).get("texto", "") for l in ("autor", "reu")])
        citadas = {nome for nome, _ in leitura.autoridades(enunciado)}
        achadas = []
        for a in m["autoridades"]:
            locais = [i for i in a["blocos"] if i in trechos]
            lados = {lado_bloco.get(i) for i in locais} & {"autor", "reu"}
            if not lados:
                continue
            nome = a["nome"]
            mencionada = bool({n for n, _ in leitura.autoridades(nome)} & citadas)
            processual = bool(re.search(r"\bCPC\b|Código de Processo Civil|Lei 13\.?105\b", nome, re.I))
            locais.sort(key=lambda i: i not in diretos)
            prioridade = (not bool(diretos.intersection(locais)), not mencionada, processual,
                          -len(diretos.intersection(locais)), a.get("na_decisao") not in ("aplicada", "afastada"),
                          not a.get("chave"), -len(locais))
            achadas.append((prioridade, a | {"blocos": locais}, lados))
        achadas.sort(key=lambda t: t[0])
        normas_linha[qid] = sorted([(a, lados) for _, a, lados in achadas[:MAX_NORMAS]],
                                   key=lambda t: ("autor" not in t[1], "reu" in t[1]))
    # Fato que fundamenta a tese: fato-chave do lado, ligado à questão, que não seja ato do processo.
    fatos_tese: dict[tuple, dict] = {}
    usados = set()
    for qid in escolhidas:
        if not decidida(qid):
            continue
        for lado, polo in (("autor", "Polo ativo"), ("reu", "Polo passivo")):
            cands = sorted(((l["prob"], f) for f in m["fatos"] for l in f.get("questoes", [])
                            if l["id"] == qid and f.get("chave") and polo in f.get("polos", []) and f["id"] not in usados
                            and not verbo_de_ato.search(limpar(f["texto"]))), key=lambda t: -t[0])
            if cands:
                usados.add(cands[0][1]["id"])
                fatos_tese[(qid, lado)] = cands[0][1]

    # ------------------------------------------------ nós e ligações
    nos: dict[str, dict] = {}
    arestas: list[dict] = []

    def no(id_, **kw):
        nos[id_] = {"id": id_} | kw

    def liga(a, b, verbo, classe, **kw):
        arestas.append({"de": a, "para": b, "verbo": verbo, "classe": classe} | kw)

    autora = partes["autor"][0]
    no("P:" + autora["nome_curto"], tipo="parte", lado="autor", texto=nomes.exibir.get(autora["nome_curto"], autora["nome"]),
       sub=autora.get("papel", "").split(";")[0], x=0, y=0, w=120, h=40)
    tronco = {"P:" + autora["nome_curto"]: 12}
    for k, e in enumerate(partes["reu"]):
        no("P:" + e["nome_curto"], tipo="parte", lado="reu", texto=nomes.exibir.get(e["nome_curto"], e["nome"]),
           sub=e.get("papel", "").split(";")[0], x=LARGURA - 120, y=k * 50, w=120, h=40)
        tronco["P:" + e["nome_curto"]] = LARGURA - 10 - k * 18
    y = 50 * max(1, len(partes["reu"])) + 30
    for qid in escolhidas:
        q, i_ = questao[qid], info[qid]
        texto_q = re.sub(r"\s+", " ", nomes.texto(q["texto"])).strip()
        cheia = decidida(qid)
        nota = "" if cheia else NOTA.get(i_["juizo"], i_["juizo"].lower())
        hq = altura(texto_q, W_Q, extra=16 if nota else 0, px=14)
        no("Q:" + qid, tipo="questao" + ("" if cheia else " aberta"), lado="", texto=texto_q, sub=nota, x=X_Q, y=y, w=W_Q, h=hq,
           fonte=(q.get("blocos") or [])[:3])
        fundo = y + hq
        for lado, x in (("autor", X_TA), ("reu", X_TR)):
            if not i_[lado]:
                continue
            tid = f"T:{qid}:{lado}"
            ht = altura(i_[lado], W_T)
            no(tid, tipo="tese", lado=lado, texto=i_[lado], x=x, y=y, w=W_T, h=ht, fonte=(q.get(lado) or {}).get("blocos", [])[:3])
            fundo = max(fundo, y + ht)
            liga(tid, "Q:" + qid, "responde a", "neutro")
            if lado == "autor":
                liga("P:" + autora["nome_curto"], tid, "sustenta", "autor", tronco=True)
            elif partes["reu"]:
                conhecidos = quem_reu.get(qid, [])
                quem = [c for c in conhecidos if "P:" + c in nos] if conhecidos else [partes["reu"][0]["nome_curto"]]
                for c in quem:
                    liga("P:" + c, tid, "sustenta", "reu", tronco=True)
            f = fatos_tese.get((qid, lado))
            if f:
                texto = nomes.texto(limpar(f["texto"]))
                sub = " · ".join(s for s in (data_curta(f.get("data", "")) if f.get("data") else "", REACAO.get(f.get("detalhe", ""), "")) if s)
                hf = altura(texto, W_T - 16, extra=16, px=12)
                fid = f"F:{qid}:{f['id']}"
                yf = y + ht + 26
                no(fid, tipo="fato", lado=lado, texto=texto, sub=sub, x=x + (16 if lado == "autor" else 0), y=yf, w=W_T - 16, h=hf,
                   fonte=f["blocos"][:3])
                liga(fid, tid, "fundamenta", lado)
                pares_prova = sorted(
                    ((docs.get(bloco[i]["peca"], f"peça {bloco[i]['peca']}"), i) for i in f.get("provas", []) if i in bloco),
                    key=lambda item: item[0],
                )
                if pares_prova:
                    rotulo_doc, bloco_doc = pares_prova[0]
                    did = f"D:{qid}:{f['id']}"
                    xd = x + W_T + 6 if lado == "autor" else x - 64
                    no(did, tipo="doc", lado="", texto=rotulo_doc, x=xd, y=yf + 8, w=58, h=24, fonte=[bloco_doc])
                    liga(did, fid, "comprova", "neutro")
                fundo = max(fundo, yf + hf)
        if cheia:
            jid = f"J:{qid}"
            yj = y + hq + 26
            no(jid, tipo="juizo", lado="juizo", texto="Juízo", x=X_Q + W_Q / 2 - 30, y=yj, w=60, h=26)
            if f"T:{qid}:{i_['marca']}" in nos:
                liga(jid, f"T:{qid}:{i_['marca']}", "acolheu", "juizo")
            else:
                liga(jid, "Q:" + qid, "decidiu", "juizo")
            fundo = max(fundo, yj + 26)
            normas = normas_linha.get(qid, [])
            yn = max(yj + 56, fundo + 8)
            alturas = [altura(a["nome"], 88, px=12) for a, _ in normas]
            for k, (a, lados) in enumerate(normas):
                nid = f"N:{qid}:{a['id']}"
                xn = X_Q + (W_Q / 2 - 92 if len(normas) == 2 and k == 0 else W_Q / 2 + 4 if len(normas) == 2 else W_Q / 2 - 44)
                hn = alturas[k]
                no(nid, tipo="norma", lado="", texto=a["nome"], x=xn, y=yn, w=88, h=hn, fonte=a["blocos"][:3])
                fundo = max(fundo, yn + hn)
                julgada = a.get("na_decisao") in ("aplicada", "afastada")
                lado = next(iter(lados)) if len(lados) == 1 else None
                if lado and f"T:{qid}:{lado}" in nos:
                    # Para a norma do lado oposto, contorne a outra caixa por baixo.
                    longe = len(normas) == 2 and (k == 1) == (lado == "autor")
                    desvio = yn + max(alturas) + 16 if longe else None
                    liga(f"T:{qid}:{lado}", nid, "cita", lado, desvio=desvio)
                    if desvio:
                        fundo = max(fundo, desvio)
                elif len(lados) == 2 or not julgada:
                    liga("Q:" + qid, nid, "discute", "neutro")
                if julgada:
                    liga(jid, nid, "aplicou" if a["na_decisao"] == "aplicada" else "afastou", "juizo")
        y = fundo + (26 if cheia else 18)

    # ------------------------------------------------ traçado
    caminhos, rotulos = [], []
    for a in arestas:
        d, pos = _traco(a, nos, tronco)
        caminhos.append({"d": d, "classe": a["classe"]})
        if pos:
            rotulos.append({"x": round(pos[0]), "y": round(pos[1]), "texto": a["verbo"], "classe": a["classe"],
                            "inicio": a["verbo"] == "fundamenta"})
    ligados = {a[k] for a in arestas for k in ("de", "para")}
    nos = {k: n for k, n in nos.items() if k in ligados}
    topo = max((n["y"] + n["h"] for n in nos.values() if n["tipo"] == "parte"), default=0)
    topo_rotulo = {pid: 40 + k * 70 for k, pid in enumerate(p for p in tronco if p in nos and nos[p]["lado"] == "reu")}
    for pid, sx in tronco.items():
        if pid in nos:
            n = nos[pid]
            y_rot = n["y"] + n["h"] + topo_rotulo.get(pid, 40)
            rotulos.append({"x": sx + (4 if n["lado"] == "autor" else 1), "y": max(y_rot, topo + 32) if n["lado"] == "reu" else y_rot,
                            "texto": "sustenta", "classe": n["lado"], "girar": True})
    for n in nos.values():
        if n["tipo"] == "doc":
            rotulos.append({"x": round(n["x"] + n["w"] / 2), "y": round(n["y"] + n["h"] + 13), "texto": "comprova", "classe": "neutro"})
    for k, r in enumerate(rotulos):
        while any(abs(r["x"] - outro["x"]) < 42 and abs(r["y"] - outro["y"]) < 15 for outro in rotulos[:k]):
            r["y"] += 16
    return {"largura": LARGURA, "altura": round(y), "nos": list(nos.values()), "caminhos": caminhos, "rotulos": rotulos}


def _traco(a: dict, nos: dict, tronco: dict) -> tuple[str, tuple | None]:
    """O caminho SVG de cada ligação e onde vai o verbo."""
    o, d = nos[a["de"]], nos[a["para"]]
    ox, oy = o["x"] + o["w"] / 2, o["y"] + o["h"] / 2
    dx = d["x"] + d["w"] / 2
    if a.get("tronco"):
        sx, ty = tronco[o["id"]], d["y"] + 16
        tx = d["x"] if sx < d["x"] else d["x"] + d["w"]
        return f"M{sx},{o['y'] + o['h']} L{sx},{ty - 6} Q{sx},{ty} {sx + (6 if sx < tx else -6)},{ty} L{tx},{ty}", None
    v = a["verbo"]
    if v == "responde a":
        sx = o["x"] + o["w"] if ox < dx else o["x"]
        tx = d["x"] if ox < dx else d["x"] + d["w"]
        sy, ty = o["y"] + 16, d["y"] + 18
        return f"M{sx},{sy} C{(sx + tx) / 2},{sy} {(sx + tx) / 2},{ty} {tx},{ty}", ((sx + tx) / 2, min(sy, ty) - 5)
    if v == "comprova":
        sx = o["x"] if ox > dx else o["x"] + o["w"]
        tx = d["x"] + d["w"] if ox > dx else d["x"]
        return f"M{sx},{oy} L{tx},{oy}", None
    if v == "decidiu":
        sy, ty = o["y"], d["y"] + d["h"]
        return f"M{ox},{sy} V{ty}", (ox + 24, (sy + ty) / 2 + 4)
    if v in ("aplicou", "afastou"):
        sy, ty = o["y"] + o["h"], d["y"]
        return (f"M{ox},{sy} C{ox},{(sy + ty) / 2} {dx},{(sy + ty) / 2} {dx},{ty}",
                ((ox + dx) / 2 + (14 if dx > ox else -14), (sy + ty) / 2 + 2))
    if v == "discute":
        sy, ty = o["y"] + o["h"], d["y"]
        sx = o["x"] + (14 if dx < ox else o["w"] - 14)
        tx = dx + (-18 if dx < ox else 18)
        return f"M{sx},{sy} C{sx},{ty - 10} {tx},{sy + 10} {tx},{ty}", (sx, sy + 18)
    if v == "cita":
        sx = o["x"] + o["w"] if ox < dx else o["x"]
        sy = o["y"] + o["h"] - 8
        tx, ty = (d["x"], d["y"] + d["h"] / 2) if ox < dx else (d["x"] + d["w"], d["y"] + d["h"] / 2)
        sentido = 1 if ox < dx else -1
        canal = sx + sentido * 30
        if a.get("desvio"):
            baixo = a["desvio"]
            canal -= sentido * 14
            return (f"M{sx},{sy} Q{canal},{sy} {canal},{sy + 20} V{baixo - 10} "
                    f"Q{canal},{baixo} {canal + sentido * 10},{baixo} H{dx} V{d['y'] + d['h']}",
                    (dx - sentido * 40, baixo - 4))
        return (f"M{sx},{sy} C{canal},{sy} {canal},{sy} {canal},{sy + 24} V{ty - 18} Q{canal},{ty} {tx},{ty}",
                (tx - sentido * 20, ty - 6))
    if v == "acolheu":
        sx = o["x"] + o["w"] if dx > ox else o["x"]
        tx, ty = (d["x"] + 30, d["y"] + d["h"]) if dx > ox else (d["x"] + d["w"] - 30, d["y"] + d["h"])
        return f"M{sx},{oy} C{tx},{oy} {tx},{oy} {tx},{ty}", (ox + (59 if dx > ox else -59), oy - 6)
    if v == "fundamenta":
        return f"M{ox},{o['y']} L{ox},{d['y'] + d['h']}", (ox + 6, (o["y"] + d["y"] + d["h"]) / 2 + 4)
    return f"M{ox},{oy} L{dx},{d['y'] + d['h'] / 2}", None


def fontes_usadas(rede: dict) -> set[str]:
    return {i for n in rede.get("nos", []) for i in n.get("fonte", [])}
