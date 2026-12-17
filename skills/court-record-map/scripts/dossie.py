"""Dossiê para o agente: só os trechos que o Jev selecionou, com o formato da resposta."""
from __future__ import annotations

import re

import autoria
import leitura
import perguntas as P

MOSTRAR = 0.5        # o dossiê mostra o que passa de 0,5; o agente descarta o que não servir
MAX_TESES = 6        # teses mostradas por peça, as de maior probabilidade
MINIMO = 40          # trecho mais curto que isso é fecho ou chamada, como "pede deferimento"
CORTE = 380          # caracteres de cada trecho no dossiê; o texto inteiro fica na base
MAX_DOSSIE = 80_000  # caracteres; acima disso, cada seção mostra menos trechos, os de maior probabilidade
MAX_IMAGENS = 15     # páginas em imagem que o agente abre
# Trechos por seção na escala 1; a escala desce até o dossiê caber em MAX_DOSSIE.
LIMITES = {"pedido": 60, "decisao": 30, "controversia": 15, "fundamento": 15, "teses": 60, "fato": 150}
ESCALAS = (1, 0.8, 0.65, 0.5, 0.4, 0.3, 0.2, 0.1)
# Ordem curta de decisão, como "Cite-se." ou "Intimem-se.": responde a pedidos de andamento e não passa pelo corte de tamanho.
ORDEM = re.compile(r"\b(?:Cit(?:e|em)-se|Intim(?:e|em)-se|Retifique-se|Oficie-se|Remetam-se)\b")

FORMATO = """## Tarefa do agente

Escreva `itens.json` na mesma pasta, com base nos trechos acima, e rode `cli.py fechar <pasta>`.
Cada item cita em `blocos` os Ids dos trechos que o sustentam. Não copie texto das peças: cite o Id.
Se faltar aqui o trecho que sustenta uma afirmação, cite outro bloco da lista `blocos` de `base.json`, na mesma pasta,
cujo `texto` a confirme. Não invente fato, data, nome ou valor.
Frases curtas, uma informação por item. Junte num só item o que várias peças repetem e cite os blocos de cada uma.

```json
{
  "resumo": {"texto": "2 a 4 frases: quem pede o quê, contra quem, por quê e como terminou", "blocos": ["B00000"]},
  "caso": {"pergunta": "a questão central do caso, em uma pergunta", "resposta": "Até agora, sim. | Até agora, não. | Ainda sem resposta. e o que a última decisão fez", "blocos": ["B00000"]},
  "elenco": [{"nome": "como aparece nas peças", "nome_curto": "SobrenomeN ou sigla, sem espaço", "tipo": "pessoa | organização", "papel": "função e o que fez no caso"}],
  "questoes": [
    {"id": "Q1", "nome_curto": "ImportarProduto", "rotulo": "Importação do produto", "tipo": "pedido principal | tutela de urgência | defesa | preliminar | reconvenção | recurso", "texto": "pretensão: o que uma parte quer que o juiz reconheça ou rejeite", "blocos": ["B00000"]},
    {"id": "Q1a", "pai": "Q1", "nome_curto": "AlcanceDaNorma", "rotulo": "Alcance da norma", "texto": "ponto a decidir, em forma de pergunta", "termos": ["termos de que a resposta depende"], "blocos": ["B00000"],
     "autor": {"texto": "o que a parte autora sustenta sobre o ponto", "curto": "a mesma posição em até 8 palavras", "blocos": ["B00000"]},
     "reu": {"texto": "o que a parte ré sustenta sobre o ponto", "curto": "a mesma posição em até 8 palavras", "blocos": ["B00000"]},
     "na_decisao": "a favor de quem pede | a favor de quem responde | não tratada | não decidida", "blocos_decisao": ["B00000"]}
  ],
  "pedidos": [{"id": "PED1", "texto": "o que se pede", "quem_pede": "nome_curto do elenco", "pretensao": "Q1 | andamento", "blocos": ["B00000"], "resultado": "deferido | deferido em parte | indeferido | prejudicado | não apreciado", "blocos_decisao": ["B00000"]}],
  "pedidos_descartados": {"B00000": "fecho | repetição | transcrição | não é pedido"},
  "decisoes": [{"bloco": "B00000", "tipo": "liminar | sentença | acórdão | terminativa | outra", "texto": "o que foi decidido, em até 12 palavras"}],
  "fatos": [{"id": "F1", "data": "AAAA-MM-DD, AAAA-MM, AAAA ou vazio", "texto": "o que aconteceu, com nomes legíveis", "blocos": ["B00000"]}],
  "autoridades": [{"nome": "como está na seção Autoridades citadas", "mesmo_que": ["outro nome da seção para o mesmo julgado ou norma"], "explicacao": "o que o trecho da norma ou do julgado diz, em uma frase simples"}],
  "elementos": [{"nome": "princípio, valor, conceito jurídico ou instituto invocado", "participante": "nome_curto do elenco", "blocos": ["B00000"]}]
}
```

- `elenco`: pessoas e organizações que agem no caso: as partes e os advogados ou procuradores da capa, o juízo,
  áreas técnicas e quem assina nota técnica, parecer ou resposta citada nos fatos. Identifique em `papel` a função processual de cada parte.
  Nome que só aparece em página digitalizada não entra no elenco.
  O `nome_curto` do elenco é único, sem espaços. Use-o apenas nas referências estruturadas (`participante`, `quem_pede`, `de`).
  Em `texto`, `curto`, nas teses (`tese_autor` e `tese_reu`), em `pergunta` e `resposta`, use o nome natural da pessoa ou a sigla oficial do órgão.
- `questoes`: organize as pretensões no primeiro nível, sem `pai`. Vincule cada subquestão à sua pretensão pelo campo `pai`.
  Inclua o pedido principal, cada defesa autônoma, tutela, preliminares, recursos e embargos apresentados.
  Cubra cada fundamento normativo, tratado, precedente, requisito regulatório ou técnico e distinção de fato em disputa.
  Se as partes discutirem tratamento desigual, formule uma questão própria sobre a diferença de tratamento.
  Use `nome_curto` único e sem espaços. Toda questão, inclusive cada pretensão sem `pai`, precisa de `rotulo`
  de 2 a 5 palavras, contando números e siglas e toda palavra separada por espaço, inclusive "e", "de" e "da".
  Em `curto`, resuma a posição de cada polo em até 8 palavras.
  `autor` e `reu` dizem o que cada polo sustenta sobre o ponto e citam trechos de peças desse polo; omita o campo
  quando o polo não trata do ponto.
  `na_decisao` vale para os pontos e diz como a decisão final tratou cada um: a última sentença ou acórdão; sem eles,
  a decisão que examinou o mérito ou a tutela com mais fundamentos.
  Quem pede é a parte autora da ação, mesmo quando recorre ou é recorrida; quem responde é a parte ré.
  Só indique o polo favorecido quando a decisão analisa e resolve o ponto específico.
  Use "não tratada" se a decisão silencia sobre o ponto ou só o menciona no relatório, mesmo quando julga o pedido
  por outros fundamentos. Se houver silêncio, deixe `blocos_decisao` vazio.
  Use "não decidida" se o juízo expressamente adia ou recusa o exame (“deixo de apreciar a preliminar”) ou declara
  a tutela prejudicada sem examinar os requisitos. Cite o trecho em `blocos_decisao`.
  Ponto que só a liminar examinou, quando a sentença ou o acórdão final não o examina, fica "não tratada", com
  `blocos_decisao` vazio; o que a liminar decidiu aparece no pedido de tutela.
  Questões levantadas só depois da última decisão ficam pendentes. Use "não decidida" e `blocos_decisao` vazio.
- `caso`: `pergunta` é a questão central do caso numa pergunta de até 110 caracteres, em linguagem comum, que um
  leigo entenda. Preserve em `caso.pergunta` o objeto e o qualificador central do pedido, incluindo como ou para quê se pede a medida.
  `resposta`, até 160 caracteres, começa por "Até agora, sim.", "Até agora, não." ou "Ainda sem
  resposta." e diz o que a última decisão fez e o que ficou pendente; `blocos` cita o comando dessa decisão.
  Na procedência parcial, a `resposta` diz o que foi concedido e o que foi negado.
- `decisoes`: as decisões que mudam o rumo do processo, em ordem: tutela ou liminar, sentença, acórdão, decisão que
  encerra o processo ou o recurso. Despacho de andamento, como citação, intimação, vista, emenda ou declínio de competência, não entra. `bloco` é o
  comando da decisão na seção "Comandos de decisão"; `texto` diz o que ela decidiu, sem o nome do juízo.
- `pedidos`: todo trecho da seção "Pedidos" precisa de destino: entra em `blocos` de um pedido ou em
  `pedidos_descartados`, com o motivo. O fechamento recusa o arquivo enquanto houver trecho sem destino.
  Os blocos indicados em “repetido em” já estão cobertos pelo trecho principal e dispensam destino próprio.
  Registre os pedidos da petição inicial e os que qualquer parte formula depois, em resposta, réplica, petição ou
  recurso, inclusive custas, honorários e o pedido da parte contrária sobre a tutela de urgência.
  `pretensao` é o `id` da questão principal, sem `pai`, a que o pedido pertence, ou "andamento" para pedido de andamento
  ou acessório; sem esse campo, o fechamento escolhe a pretensão.
  `resultado` diz o que a decisão fez com o que aquela parte pediu: o réu que pede a improcedência e a obtém teve o pedido deferido.
  Tutela ou pedido concedido com prazo, valor ou multa diferente do pedido fica "deferido em parte".
  Se o pedido é posterior à última decisão ou houve silêncio, use "não apreciado" e `blocos_decisao` vazio.
  Na recusa expressa de exame, use "não apreciado" e cite o trecho da recusa em `blocos_decisao`.
  Pedido sobre o andamento, como citação, julgamento antecipado, produção de prova ou prosseguimento, entra em `pedidos`
  só se uma decisão ou despacho o apreciar expressamente, inclusive por ordem curta como "Cite-se."; cite-a em
  `blocos_decisao`. Sem apreciação expressa, vai para `pedidos_descartados` com o motivo "não é pedido". Ato
  ordinatório da secretaria não é apreciação.
  Pedido operacional, como juntada de documento, intimação exclusiva em nome do advogado, intimação para
  contrarrazões ou remessa ao tribunal, vai para `pedidos_descartados` com o motivo "não é pedido".
  Pedido subsidiário ou condicional cuja condição não ocorreu, como reduzir uma indenização que não foi concedida,
  fica "prejudicado".
  Se a decisão julga o mérito e afasta o fundamento do pedido, como "julgar aplicando o precedente X", o resultado
  segue o dispositivo: "indeferido" se foi contrário a quem pediu; "deferido em parte" se lhe foi favorável por
  outro fundamento. Quando a decisão declara prejudicado o pedido de uma parte, o pedido da outra para negá-lo
  também fica prejudicado.
- `fatos`: só acontecimentos do caso, uma frase cada, no presente ou no passado simples. Quando só um polo afirma o
  fato, escreva "segundo <nome legível>". Em "Antes da ação", inclua apenas antecedentes relevantes ligados a provas debatidas.
  A data precisa constar de um dos blocos citados ou ser a data da peça de um deles; ao trocar os blocos, confira
  se a data continua neles. Data que só aparece em página digitalizada exige citar também um bloco de texto com
  essa data. Sem data conhecida, deixe vazio; fato sem data não entra na cronologia.
  Intimação, prazo em curso ou andamento recente da seção de movimentações posteriores entra como fato, com a data
  do ato e os blocos que o mostram.
  Prefira citar o documento de prova; cite o bloco de outra parte só quando ela afirma o fato por conta própria.
- `autoridades`: até 8, as que têm trecho na seção "Autoridades citadas". Explique só o que o trecho diz.
  Quando a seção lista o mesmo julgado ou a mesma norma com dois nomes, como o número do recurso e o do tema ou
  incidente, registre um deles em `nome` e o outro em `mesmo_que`; nesse caso a `explicacao` é opcional.
- `elementos`: até 12, os que sustentam os argumentos principais de cada participante. O juízo também é participante.
"""


def _chave(texto: str) -> str:
    t = re.sub(r"^\W*(?:\d{1,3}|[ivxlc]{1,6}|[a-z])[.)]\s*", "", leitura.normalizar(texto))
    return re.sub(r"\W+", "", t)[:160]


def _linha(b: dict, nota: float | None, repetidos: list[str], inteiro: bool = False) -> str:
    corte = 2 * CORTE if inteiro else CORTE
    texto = b["texto"] if len(b["texto"]) <= corte else b["texto"][:corte] + " […]"
    cabeca = f"{b['id']} · peça {b['peca']} · p. {b['pagina']}"
    if nota is not None:
        cabeca += f" · {nota:.2f}".replace(".", ",")
    if b.get("datas"):
        cabeca += " · datas: " + ", ".join(b["datas"])
    if repetidos:
        cabeca += " · repetido em " + ", ".join(repetidos)
    return f"- [{cabeca}] {texto}"


def _secao(titulo: str, blocos: list[dict], campo: str, inteiro: bool = False, maximo: int = 0) -> list[str]:
    escolhidos = [b for b in blocos if b["jev"].get(campo, 0) >= MOSTRAR and len(b["texto"]) >= MINIMO]
    if maximo and len(escolhidos) > maximo:
        fortes = {b["id"] for b in sorted(escolhidos, key=lambda b: -b["jev"][campo])[:maximo]}
        escolhidos = [b for b in escolhidos if b["id"] in fortes]
    vistos: dict[str, dict] = {}
    repetidos: dict[str, list[str]] = {}
    for b in escolhidos:
        c = _chave(b["texto"])
        if c in vistos:
            repetidos.setdefault(vistos[c]["id"], []).append(f"{b['id']} (peça {b['peca']})")
        else:
            vistos[c] = b
    linhas = [f"## {titulo}", ""]
    linhas += [_linha(b, b["jev"][campo], repetidos.get(b["id"], []), inteiro) for b in vistos.values()]
    return linhas + [""] if vistos else []


def imagens_para_ler(base: dict) -> list[dict]:
    """As páginas em imagem de maior valor: decisões antes de argumentos e provas; em cada peça, a primeira e a
    última página antes das demais."""
    trat = {p["ordem"]: p["tratamento"] for p in base["pecas"]}
    ordem = {"decisão": 0, "argumento": 1, "prova": 2}
    uteis = [i for i in base["imagens"] if i["util"] >= MOSTRAR and trat[i["peca"]] in ordem
             and P.tratamento(i["tipo"]) != "fora"]
    por_peca: dict[int, list[dict]] = {}
    for i in uteis:
        por_peca.setdefault(i["peca"], []).append(i)

    def valor(i: dict) -> tuple:
        lista = por_peca[i["peca"]]
        k = lista.index(i)
        posicao = 0 if k == 0 else 1 if k == len(lista) - 1 else 1 + k
        return (posicao, ordem[trat[i["peca"]]], i["peca"])

    escolhidas = sorted(uteis, key=valor)[:MAX_IMAGENS]
    return sorted(escolhidas, key=lambda i: (i["peca"], i["pagina"]))


def montar(base: dict) -> tuple[str, list[str]]:
    """O dossiê e os Ids dos parágrafos de pedido a que o agente precisa dar destino."""
    for escala in ESCALAS:
        texto, exigidos = _montar(base, escala)
        if len(texto) <= MAX_DOSSIE:
            break
    return texto, exigidos


PEDIDOS_SEM_TETO = 150    # parágrafos de pedido na chamada que só redige pedidos
DECISOES_SEM_TETO = 80    # comandos de decisão nessa chamada


def pedidos_e_decisoes(base: dict, max_pedidos: int = PEDIDOS_SEM_TETO, max_decisoes: int = DECISOES_SEM_TETO) -> tuple[list[str], list[str], list[str]]:
    """As seções "Pedidos" e "Comandos de decisão" e os Ids dos parágrafos de pedido que precisam de destino.
    Com os limites padrão, servem à chamada que só redige pedidos, sem o teto que o dossiê inteiro divide entre as seções."""
    blocos, pecas = base["blocos"], base["pecas"]
    # Pedido transcrito ou relatado de outra peça fica fora da seção e não pede destino.
    proprios = [b for b in blocos if b["jev"].get("pedido_proprio", 1) >= P.NAO]
    pedidos = _secao("Pedidos", proprios, "pedido", inteiro=True, maximo=max_pedidos)
    exigidos = [m.group(1) for linha in pedidos[2:] if (m := re.match(r"- \[(B(?:\d+|_[0-9a-f]{64}))", linha))]
    comandos = _secao("Comandos de decisão", blocos, "decisao", inteiro=True, maximo=max_decisoes)
    mostrados = "\n".join(comandos)
    decisoes = {p["ordem"] for p in pecas if p["tratamento"] == "decisão"}
    ordens = [_linha(b, None, []) for b in blocos
              if b["peca"] in decisoes and len(b["texto"]) < 200 and ORDEM.search(b["texto"]) and b["id"] not in mostrados]
    if ordens:
        comandos = (comandos[:-1] if comandos else ["## Comandos de decisão", ""]) + ordens + [""]
    return pedidos, exigidos, comandos


PRAZO = re.compile(r"\bprazo\b|\b\d+\s*(?:\(\w+\)\s*)?dias?\b", re.I)


def movimentacoes(base: dict) -> list[str]:
    lidas = [p for p in base["pecas"] if p["tratamento"] != "fora"]
    if not lidas:
        return []
    recentes = [p for p in base["pecas"] if p["tratamento"] == "fora"
                and all(leitura.posterior(p, lida) for lida in lidas)]
    if not recentes:
        return []
    linhas = ["## Movimentações posteriores à última peça analisada", ""]
    for p in sorted(recentes, key=lambda p: (leitura.data_iso(p.get("data")), p["ordem"]))[-5:]:
        blocos = [b for b in base["blocos"] if b["peca"] == p["ordem"] and b.get("literal", True)]
        # Prefira a passagem que informa o prazo, mesmo após um cabeçalho extenso.
        b = next((b for b in blocos if PRAZO.search(b["texto"])), None)
        if not b:
            b = next((b for b in blocos if not b.get("titulo")), None) or next(iter(blocos), None)
        texto = b["texto"] if b else p["nome"]
        prazo = PRAZO.search(texto)
        inicio = max(0, prazo.start() - CORTE // 2) if prazo else 0
        trecho = ("[…] " if inicio else "") + texto[inicio:inicio + CORTE] + (" […]" if len(texto) > inicio + CORTE else "")
        pagina = b["pagina"] if b else p["pagina_inicial"]
        fonte = f"{b['id']} · " if b else ""
        linhas.append(f"- [{fonte}{p['data']} · peça {p['ordem']} · {P.ROTULO_TIPO[p['tipo']]} · p. {pagina}] {trecho}")
    return linhas + [""]


def _signatarios(peca: dict, textos: list[str]) -> str:
    nomes = leitura.signatarios(peca)
    # Bases anteriores guardam o fecho em blocos, às vezes com o cargo no bloco seguinte.
    for i, texto in enumerate(textos):
        nomes.extend(m.group(1) for m in leitura.ASSINATURA_ELETRONICA.finditer(texto))
        cargo = autoria.CARGO.match(texto)
        if not cargo and len(texto) < 80 and i + 1 < len(textos) and not autoria.CARGO.match(textos[i + 1]):
            cargo = autoria.CARGO.match(f"{texto} {textos[i + 1]}")
        if cargo:
            nomes.append(cargo.group(1))
    unicos = {}
    for nome in nomes:
        nome = " ".join(nome.split())
        unicos.setdefault(autoria.plano(nome), nome.replace("|", r"\|"))
    return ", ".join(unicos.values())


def _montar(base: dict, escala: float) -> tuple[str, list[str]]:
    blocos, pecas = base["blocos"], base["pecas"]
    bloco_por_id = {b["id"]: b for b in blocos}
    # Pedidos e comandos de decisão são a entrada do mapa: encolhem menos que as outras seções.
    limite = {k: max(1, round(v * (escala ** 0.5 if k in ("pedido", "decisao") else escala))) for k, v in LIMITES.items()}
    s = ["# Dossiê do caso", "",
         "Trechos selecionados pelo Jev. O número depois da página é a probabilidade que o Jev deu à classificação.", ""]
    if base["capa"]:
        capa = re.split(r"\n\s*Documentos\s*\n", base["capa"])[0]   # a lista de documentos já está na tabela de peças
        s += ["## Capa do processo", "", "```", re.sub(r"[ \t]{2,}", "  ", re.sub(r"\n\s*\n+", "\n", capa))[:2000], "```", ""]
    fechos = {}
    for b in blocos:
        fechos.setdefault(b["peca"], []).append(b["texto"].strip())
    s += ["## Peças", "", "| Nº | Peça | Tipo | Polo | Data | Páginas | Leitura | Signatários |", "|---|---|---|---|---|---|---|---|"]
    for p in pecas:
        if p["tratamento"] != "fora":
            assinantes = _signatarios(p, fechos.get(p["ordem"], [])[-autoria.FECHO:])
            s.append(f"| {p['ordem']} | {p['nome'][:60]} | {P.ROTULO_TIPO[p['tipo']]} | {p['polo']} | {p['data']} | "
                     f"{p['pagina_inicial']}–{p['pagina_final']} | {p['tratamento']} | {assinantes} |")
    fora = [f"{p['ordem']} ({P.ROTULO_TIPO[p['tipo']]}{', ' + p['data'] if p['data'] else ''})" for p in pecas if p["tratamento"] == "fora"]
    if fora:
        s += ["", "Fora da leitura: " + "; ".join(fora) + "."]
    s.append("")
    s += movimentacoes(base)
    pedidos, exigidos, comandos = pedidos_e_decisoes(base, limite["pedido"], limite["decisao"])
    s += pedidos + comandos
    s += _secao("Enunciados da controvérsia", blocos, "controversia", maximo=limite["controversia"])
    s += _secao("Fundamentos das decisões", blocos, "fundamento", maximo=limite["fundamento"])
    # Teses: as mais prováveis de cada peça de argumento, com os títulos das seções.
    por_peca = max(1, round(MAX_TESES * escala))
    candidatas = []
    for p in pecas:
        if p["tratamento"] == "argumento":
            da_peca = [b for b in blocos if b["peca"] == p["ordem"] and b["jev"].get("tese", 0) >= P.SIM]
            candidatas += sorted(da_peca, key=lambda b: -b["jev"]["tese"])[:por_peca]
    mostradas = {b["id"] for b in sorted(candidatas, key=lambda b: -b["jev"]["tese"])[:limite["teses"]]}
    teses = []
    for p in pecas:
        if p["tratamento"] != "argumento":
            continue
        da_peca = [b for b in blocos if b["peca"] == p["ordem"]]
        titulos = [b["texto"] for b in da_peca if b["titulo"] and len(b["texto"]) > 8][:25]
        fortes = [b for b in da_peca if b["id"] in mostradas]
        if not fortes:
            continue
        teses.append(f"### Peça {p['ordem']}: {P.ROTULO_TIPO[p['tipo']]} ({p['polo']})")
        if titulos:
            teses.append("Seções: " + " | ".join(dict.fromkeys(titulos)))
        teses += [_linha(b, b["jev"]["tese"], []) for b in sorted(fortes, key=lambda b: b["id"])]
        teses.append("")
    if teses:
        s += ["## Teses das partes", ""] + teses
    # Fatos: os de 0,7 para cima; nos documentos de prova, só os que trazem data.
    trat = {p["ordem"]: p["tratamento"] for p in pecas}
    fatos = [b for b in blocos if b["jev"].get("fato", 0) >= P.SIM and (trat[b["peca"]] != "prova" or b["datas"])]
    if len(fatos) > limite["fato"]:
        fortes = {b["id"] for b in sorted(fatos, key=lambda b: -b["jev"]["fato"])[:limite["fato"]]}
        fatos = [b for b in fatos if b["id"] in fortes]
    if fatos:
        vistos, linhas = set(), []
        for b in fatos:
            c = _chave(b["texto"])
            if c not in vistos:
                vistos.add(c)
                linhas.append(_linha(b, b["jev"]["fato"], []))
        s += ["## Fatos", ""] + linhas + [""]
    valores = [(b, palavra, v) for b in blocos for palavra, v in b["jev"].get("valor", {}).items() if v["usa"] >= MOSTRAR]
    if valores:
        s += ["## Palavras de valor nas decisões", ""]
        for b, palavra, v in valores:
            melhor = max(v["apoio"].items(), key=lambda kv: kv[1], default=(None, 0))
            s.append(f"- [{b['id']} · peça {b['peca']} · p. {b['pagina']}] \"{palavra}\" · apoio mais provável: "
                     f"{melhor[0]} ({melhor[1]:.2f})".replace("0.", "0,"))
        s.append("")
    if base["autoridades"]:
        s += ["## Autoridades citadas", ""]
        for a in base["autoridades"][:20]:
            s.append(f"- {a['nome']}: {len(a['blocos'])} citações, peças {', '.join(map(str, a['pecas']))}")
            for tr in a.get("trechos", [])[:2]:
                if tr["origem"] == "peça":
                    s.append(f"  - trecho transcrito na peça: {tr['bloco']} · {bloco_por_id[tr['bloco']]['texto'][:CORTE]}")
                else:
                    s.append(f"  - trecho da base de normas, art. {tr['artigo']}: {tr['texto'][:CORTE]}")
        s.append("")
    uteis = imagens_para_ler(base)
    if uteis:
        s += ["## Páginas em imagem para ler", "",
              "Abra cada imagem e use o que ela mostra. Cite em `blocos` o identificador mostrado junto de cada imagem.", ""]
        s += [f"- [{i.get('id') or 'IMG:%s:%s' % (i['peca'], i['pagina'])}] peça {i['peca']} · p. {i['pagina']} · {P.ROTULO_TIPO[i['tipo']]} · {i['imagem']}" for i in uteis]
        s.append("")
    s.append(FORMATO)
    return "\n".join(s), exigidos
