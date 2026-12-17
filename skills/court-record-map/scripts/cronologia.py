"""Cronologia do caso: monta pagina.json, a descrição da página, a partir do mapa fechado.

Marcos são as decisões que a redação listou; as fases são os trechos do tempo entre eles. Cada ato é uma peça
de parte ou do juízo com conteúdo para mostrar, e cada ponto a decidir fica pendurado no ato da peça que o
levantou primeiro. Ajustes de revisão vêm de correcoes.json, nas entradas sem "id".
"""
from __future__ import annotations

import re

import ids_estaveis
from leitura import data_iso as iso
import autoria
import perguntas as P
import quem as quem_e_quem
import rede as rede_do_caso
from autoria import plano as _plano, primeiro_citado as _primeiro_citado

LADO_DO_POLO = {"Polo ativo": "autor", "Polo passivo": "reu", "Interno": "juizo"}
LADO_DO_ELENCO = {"ativo": "autor", "passivo": "reu", "juízo": "juizo"}
# Verbo de ato processual: só o fato que narra o próprio ato vira o texto dele.
VERBO_DE_ATO = re.compile(r"\b(ajuiz|prop[oô]s|impetr|contest|interp[oô]s|op[oô]s|apresent|manifest|recorr|requer|peticion|"
                          r"junt|emend|determin|decid|defer|indefer|posterg|remet|declin|julg|deu |negou|suspend|intim|cit|ci[êe]n)",
                          re.I)
# Verbo que só cabe a certas espécies de peça: o fato que narra a impetração não é o texto da apelação.
VERBO_DA_ESPECIE = ((re.compile(r"\b(?:ajuiz|impetr|prop[oô]s|distribu)", re.I), {"peticao_inicial"}),
                    (re.compile(r"\bcontest", re.I), {"contestacao", "manifestacao_de_parte"}),
                    (re.compile(r"\b(?:apel|recorr|interp[oô]s|agrav)", re.I), {"recurso", "embargos_de_declaracao", "peticao_inicial"}),
                    (re.compile(r"\bop[oô]s\b|\bembarg", re.I), {"embargos_de_declaracao", "recurso"}))


def verbo_cabe_na_peca(texto: str, tipo: str) -> bool:
    """O primeiro verbo de ato do texto é compatível com a espécie da peça."""
    verbo = VERBO_DE_ATO.search(texto)
    if not verbo:
        return True
    for padrao, especies in VERBO_DA_ESPECIE:
        if padrao.match(texto, verbo.start()):
            return tipo in especies
    return True


SUCUMBENCIA = re.compile(r"honor|custas|despesas|multa|litig", re.I)
RECURSO_INTERPOSTO = re.compile(r"(?:apela|agravo|recurso especial|recurso extraordin|recurso inominado)")
# Decisão de tutela: verbo na primeira pessoa seguido, no mesmo parágrafo, de tutela, liminar, urgência ou evidência.
TUTELA = re.compile(r"\b(defiro|indefiro|postergo|difiro)\b[^.;]{0,120}?\b(tutela|liminar|urg[êe]ncia|evid[êe]ncia)", re.I)
TUTELA_PROVISORIA = re.compile(r"\b(?:tutela\s+(?:provisoria|de\s+(?:urgencia|evidencia))|liminar(?:es)?)\b")
DESFECHO_FINAL = re.compile(r"\b(?:improcedencia liminar|(?:im)?procedentes?|extin(?:go|gue|guiu|cao) (?:o |do )?processo|"
                            r"(?:com|sem) resolucao (?:do |de )?merito|(?:julgo|julgou|decido|decidiu) o merito|"
                            r"(?:deneg[oa]|denegou|conced[oe]|concedeu) a seguranca)\b")
TEXTO_DA_TUTELA = {"defiro": "deferiu a tutela", "indefiro": "indeferiu a tutela",
                   "postergo": "postergou o exame da tutela", "difiro": "diferiu o exame da tutela"}
FRASE_DO_TIPO = {"peticao_inicial": "{p} ajuíza a ação", "contestacao": "{p} contesta", "replica": "{p} apresenta réplica",
                 "recurso": "{p} recorre", "embargos_de_declaracao": "{p} opõe embargos",
                 "manifestacao_de_parte": "{p} se manifesta", "parecer_ou_nota_tecnica": "{p} junta parecer",
                 "decisao_ou_despacho": "O juízo decide", "sentenca": "O juízo sentencia", "acordao_deste_processo": "O tribunal julga"}
ARTIGO = {"liminar": "a liminar", "sentença": "a sentença", "acórdão": "o acórdão", "terminativa": "a decisão final",
          "outra": "a decisão"}
TITULO_DO_TIPO = {"liminar": "Liminar", "sentença": "Sentença", "acórdão": "Acórdão", "terminativa": "Decisão final",
                  "outra": "Decisão"}
JULGADOS = ("deferido", "deferido em parte", "indeferido", "prejudicado")
MESES = ("janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro",
         "novembro", "dezembro")
MAX_QUESTOES = 6
GENERICAS = {"fazenda", "industria", "comercio", "associacao", "companhia", "empresa", "instituto", "sociedade", "cooperativa",
             "agropecuaria", "laboratorio", "distribuidora", "farmacia", "grupo", "banco", "fundacao", "sindicato",
             "federacao", "confederacao", "construtora", "hospital", "clinica", "centro", "organizacao"}
ACENTOS = {"juizo": "Juízo", "uniao": "União", "ministerio": "Ministério"}   # nomes curtos comuns escritos sem acento
ORDEM_RESULTADO = {"deferido": 0, "deferido em parte": 1, "indeferido": 2, "prejudicado": 3}
# Preliminares e prejudiciais: o rótulo nomeia o tema; a peça que julga precisa examiná-lo.
TEMAS_PRELIMINARES = ((r"cabimento|adequa", r"cab[ií]v|cabimento|adequa|via eleita"), (r"legitimidade", r"legitim"),
                      (r"compet[eê]ncia", r"compet[eê]n"), (r"decad", r"decad"), (r"prescri", r"prescri"))
# O réu pede o contrário do tema (inadequação, ilegitimidade): rejeitar o pedido reconhece o tema.
PRELIMINAR_CONTRARIA = re.compile(r"\b(?:inadequa|ilegitim|incompet|descab|n[aã]o cabimento|exclus[aã]o)", re.I)
PRELIMINAR_REJEITADA = re.compile(r"(?:rejeit|afast)\w*.{0,80}(?:preliminar|inadequa|ilegitim|incompet)|"
                                  r"preliminar.{0,120}(?:rejeit|afast|confunde com o m[eé]rito)", re.I | re.S)
PRELIMINAR_ACOLHIDA = re.compile(r"sem (?:resolu[cç][aã]o|julgamento|exame) d[oe] m[eé]rito|indefiro a inicial|"
                                 r"acolh\w* (?:a|as) (?:preliminar|alega)", re.I)
INVERSO = {"deferido": "indeferido", "indeferido": "deferido"}
# Designação de parte no singular que abre a frase do fato (texto sem acento, em minúsculas).
DESIGNACAO = re.compile(r"^(?:[ao]\s+)?(?:parte\s+)?(autora?|reu?|requerente|requerid[ao]|impetrante|impetrad[ao]|exequente|"
                        r"executad[ao]|apelante|apelad[ao]|agravante|agravad[ao]|embargante|embargad[ao]|recorrente|"
                        r"recorrid[ao])(?![\w-])")
DESIGNACAO_FIXA = {**dict.fromkeys(("autor", "autora", "requerente", "impetrante", "exequente"), "autor"),
                   **dict.fromkeys(("re", "reu", "requerido", "requerida", "impetrado", "impetrada", "executado",
                                    "executada"), "reu")}
PAPEL_RECURSAL = re.compile(r"\b(?:apelant|apelad|agravant|agravad|embargant|embargad|recorrent|recorrid)")
LIMITES = {"rotulo": (5, "palavras"), "curto": (8, "palavras"), "pergunta": (110, "caracteres"),
           "resposta": (160, "caracteres"), "decisao": (14, "palavras")}


# ---------------------------------------------------------------- utilidades

def data_curta(d: str) -> str:
    partes = d.split("-")
    return "/".join(reversed(partes)) if d else ""


def mes_ano(d: str) -> str:
    partes = d.split("-")
    return f"{MESES[int(partes[1]) - 1]} de {partes[0]}" if len(partes) >= 2 else partes[0] if d else ""


def periodo(datas: list[str]) -> str:
    datas = sorted(d for d in datas if d)
    if not datas:
        return ""
    a, b = mes_ano(datas[0]), mes_ano(datas[-1])
    return a if a == b else f"{a} a {b}"


def _excede(texto: str, campo: str) -> bool:
    limite, unidade = LIMITES[campo]
    return bool(texto) and (len(texto.split()) if unidade == "palavras" else len(texto)) > limite


FORMA_SOCIETARIA = re.compile(r"[\s,.-]+(LTDA|S/?A|ME|EPP|EIRELI|S\.A)\.?$", re.I)
SIGLA_MISTA = re.compile(r"[A-ZÀ-Ý]{2,}[a-zà-ÿ]?[A-ZÀ-Ý]+")
PARTICULAS = re.compile(r"\b(De|Da|Do|Dos|Das|E|Para|Em)\b")


def _bonito(nome: str) -> str:
    """Razão social em maiúsculas passa a inicial maiúscula, com partículas em minúscula e "Ltda."."""
    if not nome.isupper():
        return nome.strip()
    t = PARTICULAS.sub(lambda m: m.group(1).lower(), nome.strip().title())
    return re.sub(r"\bLtda\b\.?", "Ltda.", re.sub(r"\bS/?a\b", "S.A.", t))


class Nomes:
    """Nome de exibição de cada participante. Sigla conhecida fica como está (ABC, União). Empresa e outro órgão
    ganham um nome curto distintivo, tirado da razão social sem palavras genéricas ("Alfa"), e um nome completo,
    preservado na ficha da parte. Pessoa: prenome e sobrenome, com os acentos do nome."""

    def __init__(self, elenco: list[dict], ajustes: list[dict] | None = None):
        self.internos = set()
        self.exibir: dict[str, str] = {}
        self.completo: dict[str, str] = {}
        # Palavras do nome completo de cada chave: o nome curto dentro do nome completo fica como está.
        self.do_nome: dict[str, set[str]] = {}
        fixos = {c["parte"]: c["curto"] for c in ajustes or [] if c.get("parte") and c.get("curto")}
        for e in elenco:
            curto = e.get("nome_curto") or e["nome"]
            nome = ACENTOS.get(_plano(curto), curto)
            sigla = curto.isupper() or nome != curto
            if not sigla and e.get("tipo") != "pessoa":
                razao = FORMA_SOCIETARIA.sub("", e["nome"]).strip()
                palavras = [w for w in re.findall(r"[\wÀ-ÿ]+", razao) if len(w) > 2 and _plano(w) not in GENERICAS]
                if palavras:
                    nome = palavras[0].capitalize() if palavras[0].isupper() else palavras[0]
                self.completo[curto] = _bonito(e["nome"])
            elif not sigla:
                for palavra in re.findall(r"[\wÀ-ÿ]+", e["nome"]):
                    if _plano(palavra) == _plano(curto) and palavra != curto:
                        nome = palavra.capitalize() if palavra.isupper() else palavra
                        break
            if not sigla and " " not in curto and curto != e["nome"] and not SIGLA_MISTA.fullmatch(curto):
                if re.search(r"[a-zà-ÿ][A-ZÀ-Ý]|[_\d]", curto) or (e.get("tipo") == "pessoa" and nome == curto
                        and not re.search(rf"\b{re.escape(curto)}\b", e["nome"], re.I)):
                    self.internos.add(curto)
                    nome = _bonito(e["nome"])
            self.exibir[curto] = fixos.get(curto, nome)
            self.do_nome[curto] = set(re.findall(r"[\wÀ-ÿ]+", e["nome"]))
        # Variações abreviadas presentes na redação conservam a identidade da parte.
        from nomes_partes import aliases
        for alias, chave in aliases(elenco).items():
            if chave in self.exibir and alias not in self.exibir:
                self.exibir[alias] = self.exibir[chave]
                self.do_nome[alias] = self.do_nome.get(chave, set())
        self.preparar_trocas()

    def preparar_trocas(self):
        # Uma só passagem impede que um sobrenome dentro do nome já expandido seja expandido outra vez.
        padroes = []
        for curto in sorted(self.exibir, key=len, reverse=True):
            guarda = "" if curto in self.internos else r"(?!\s+[A-ZÀ-Ý])(?!\.?\s*\d)"
            if curto:
                padroes.append(re.escape(curto) + guarda)
        self.trocas = re.compile(r"(?<!\w)(?:" + "|".join(padroes) + r")(?!\w)") if padroes else None

    def sem_forma(self, curto: str) -> str:
        """Nome reconhecível usado no título e na legenda."""
        from nomes_partes import sem_forma
        return sem_forma(self.exibir.get(curto, curto))

    def _troca(self, m: re.Match) -> str:
        """Forma de exibição do nome achado, salvo quando ele termina o nome completo já escrito no texto
        ("Ana Ribeiro Lima" não vira "Ana Ribeiro Ana Lima")."""
        achado, exibido = m.group(), self.exibir[m.group()]
        palavras = self.do_nome.get(achado, set())
        if exibido != achado and palavras:
            antes = re.findall(r"[\wÀ-ÿ]+", m.string[max(0, m.start() - 80):m.start()])
            while antes and antes[-1].islower() and antes[-1] in palavras:   # partículas do nome ("da", "de")
                antes.pop()
            if antes and antes[-1][:1].isupper() and antes[-1] in palavras and m.string[:m.start()].rstrip()[-1:].isalpha():
                return achado
        return exibido

    def texto(self, s: str) -> str:
        if self.trocas:
            s = self.trocas.sub(self._troca, s)
        # Separa nomes internos colados ("BrunoMichel"), sem partir siglas com minúscula ("CIEnP").
        exibidos = set(self.exibir.values())
        return re.sub(r"[\wÀ-ÿ]+", lambda m: m.group() if m.group() in exibidos or SIGLA_MISTA.fullmatch(m.group())
                      else re.sub(r'(?<=[a-zà-ÿ])(?=[A-ZÀ-Ý])', ' ', m.group()), s)


def _sem_segundo(texto: str) -> str:
    t = " ".join(texto.split())
    quem = re.match(r"^[Ss]egundo ([^,.;]+),\s*", t)
    if quem:   # "Segundo X, ela possui..." vira "X possui..."
        t = re.sub(r"^(?:ela|ele)\s+", quem.group(1) + " ", t[quem.end():], flags=re.I)
    t = re.sub(r",?\s*\bsegundo [^,.;]+(?=[,.;]|$)", "", t)
    t = re.sub(r"([;.])\s*,\s*", r"\1 ", t)
    return " ".join((t[:1].upper() + t[1:]).split())


def _sem_bastidor(texto: str) -> str:
    """Tira da resposta comentários sobre o material lido ("seu conteúdo não consta dos trechos"), que não
    informam o desfecho."""
    bastidor = r"[^.;,]*\bn[ãa]o (?:consta|constam|aparece|aparecem|h[áa])\b[^.;]*\b(?:trechos?|blocos?|fontes?|autos dispon[íi]veis)\b[^.;]*"
    t = re.sub(r"\s*[;,]" + bastidor + r"(?=[.;]|$)", "", texto)
    t = re.sub(r"(?:(?<=^)|(?<=[.;]\s))" + bastidor + r"[.;]?\s*", "", t)
    return t.strip()


# ---------------------------------------------------------------- montagem

FEMININO = {"autor": "autora", "reu": "ré", "réu": "ré", "apelado": "apelada", "agravado": "agravada", "impetrado": "impetrada",
            "embargado": "embargada", "recorrido": "recorrida", "terceiro interessado": "terceira interessada",
            "assistente": "assistente", "litisconsorte": "litisconsorte"}
NAO_PARTE = {"advogado", "advogada", "procurador", "procuradora", "defensor", "fiscal da lei", "custos legis"}


def papeis_da_capa(capa: str) -> list[tuple[str, str]]:
    """(nome em forma plana, papel) de cada parte listada na capa do PJe, como "UNIÃO FEDERAL (APELANTE)"."""
    trecho = re.search(r"Partes(.*?)(?:\n\s*Documentos\s*\n|$)", capa, re.S)
    if not trecho:
        return []
    achados, acumulado = [], ""
    for linha in trecho.group(1).splitlines()[1:]:
        esquerda = re.split(r"\s{3,}", linha.strip())[0] if linha.strip() else ""
        if not esquerda or esquerda.isspace():
            continue
        acumulado = f"{acumulado} {esquerda}".strip()
        m = re.search(r"\(([^()]+)\)\s*$", acumulado)
        if m:
            papel = m.group(1).strip().lower()
            if papel not in NAO_PARTE:
                achados.append((_plano(acumulado[:m.start()]), papel))
            acumulado = ""
    return achados


def ficha_da_capa(capa: str) -> dict:
    """Classe, número, tribunal e órgão, relator, valor da causa e distribuição, como a capa do PJe informa."""
    campo = lambda rotulo: (re.search(rf"{rotulo}\s*:\s*(.+)", capa) or [None, ""])[1].strip()  # noqa: E731
    tribunal = next((l.strip() for l in capa.splitlines() if l.strip()), "")
    # A região vem do cabeçalho ou, quando ele só diz "Tribunal (2º grau)", do número (justiça 4 = federal).
    regiao = (re.search(r"Tribunal Regional Federal da (\d)ª Região", tribunal)
              or re.search(r"\d{7}-\d{2}\.\d{4}\.4\.0?(\d)\.\d{4}", campo("Número")))
    colegiado, orgao = campo("Órgão julgador colegiado"), campo("Órgão julgador")
    relator = re.sub(r"^Gab\.\s*\d+\s*-\s*", "", orgao) if colegiado else ""
    if relator:
        relator = "Rel. " + PARTICULAS.sub(lambda m: m.group(1).lower(), relator.title()).replace("Desembargador Federal", "Des. Federal")
    return {"classe": _bonito(campo("Classe")),
            "orgao": (f"TRF{regiao.group(1)}, {colegiado}" if regiao and colegiado else orgao),
            "relator": relator, "valor": campo("Valor da causa"),
            "distribuicao": (re.search(r"\d{2}/\d{2}/\d{4}", campo("Última distribuição")) or [""])[0]}


def decisao_da_questao(q: dict, blocos: dict, pecas: dict) -> tuple[str | None, list[str], bool]:
    from fechamento import divergencia_decisao
    fontes = [i for i in q.get("blocos_decisao") or [] if i in blocos]
    return q.get("na_decisao"), fontes, divergencia_decisao(q, blocos, pecas)


def _montar(base: dict, correcoes: list[dict] | None = None, aplicadas=None) -> dict:
    import copy
    from revisao_documental import preparar
    base = preparar(copy.deepcopy(base))
    from fechamento import identificar_avisos, marcar_pendencias
    m = base["mapa"]
    marcar_pendencias(base, m)
    nomes = Nomes(m["elenco"], [c for c in correcoes or [] if "id" not in c])
    bloco = {b["id"]: b for b in base["blocos"]}
    imagens = {}
    for im in base.get("imagens", []):
        ident = im.get("id") or f"IMG:{im['peca']}:{im['pagina']}"
        imagens[ident] = {"peca": im["peca"], "pagina": im["pagina"], "tipo": "Página digitalizada",
                          "texto": "Trecho lido visualmente na página digitalizada dos autos."}
    bloco.update(imagens)
    peca = {p["ordem"]: p for p in base["pecas"]}
    lado_peca = {o: LADO_DO_POLO.get(p["polo"], "outro") for o, p in peca.items()}
    avisos: list[str] = []
    ajustes = [c for c in correcoes or [] if "id" not in c]

    def aplicada(c):
        if aplicadas is not None and "_entrada" in c:
            aplicadas.add(c["_entrada"])

    for c in ajustes:
        if c.get("curto") and any(e.get("nome_curto") == c.get("parte") for e in m["elenco"]):
            aplicada(c)

    # ------------------------------------------------ lados, título e identificação
    from nomes_partes import partes_confirmadas
    papeis = papeis_da_capa(base.get("capa_origem") or base.get("capa", ""))
    partes = partes_confirmadas(base, papeis, bloco, lado_peca)
    autores = autoria.autores_das_pecas(base, partes)
    for lado in partes:
        partes[lado].sort(key=lambda e: (-len(e.get("fatos") or []), -(e.get("mencoes") or 0)))

    def nomes_do_lado(lado: str, maximo: int = 2) -> str:
        n = [nomes.exibir.get(e.get("nome_curto"), e["nome"]) for e in partes[lado]]
        if not n:
            return "Parte autora" if lado == "autor" else "Parte ré"
        return " e ".join(n) if len(n) <= maximo else f"{n[0]} e outros"

    def papel(lado: str) -> tuple[str, bool]:
        """Rótulo do polo (autora, réus) e se é feminino, pelo papel que a redação deu à primeira parte."""
        texto = _plano(partes[lado][0].get("papel", "")) if partes[lado] else ""
        plural = len(partes[lado]) > 1
        if lado == "autor":
            feminino = texto.startswith("autora")
            return ("autora" if feminino else "autor") + (("s" if feminino else "es") if plural else ""), feminino
        feminino = texto.startswith("re") and not texto.startswith("reu")
        return ("ré" if feminino else "réu") + ("s" if plural else ""), feminino

    rotulo_lado = {lado: papel(lado) for lado in ("autor", "reu")}

    def a_favor(lado: str) -> str:
        r, fem = rotulo_lado[lado]
        artigo = ("das" if fem else "dos") if r.endswith("s") else ("da" if fem else "do")
        return f"A favor {artigo} {r}"

    capa = base.get("capa", "")
    numero = re.search(r"Número:[ \t]*(\d{7}-\d{2}\.\d{4}\.\d\.\d{2}\.\d{4})", capa) or re.search(r"\d{7}-\d{2}\.\d{4}\.\d\.\d{2}\.\d{4}", capa)
    orgao = re.search(r"Órgão julgador:\s*(.+)", capa)
    datas_pecas = [iso(p["data"]) for p in base["pecas"] if p.get("data")]
    caso = m.get("caso") or {}
    sujeito = re.match(r"^(?:[OA]s?\s+)?([A-ZÀ-Ý][\wÀ-ÿ .-]{0,40}?) pode\b", caso.get("pergunta", ""))
    if sujeito and len(partes["autor"]) == 1:
        alias = sujeito[1]
        nome_autor = _plano(partes["autor"][0]["nome"])
        if alias not in nomes.exibir and not (nome_autor + " ").startswith(_plano(alias) + " "):
            nomes.exibir[alias] = nomes.exibir.get(partes["autor"][0]["nome_curto"], alias)
            nomes.preparar_trocas()
    def titulo_do_lado(lado: str) -> str:
        n = [nomes.sem_forma(e.get("nome_curto")) for e in partes[lado]]
        return " e ".join(n[:2]) + (" e outros" if len(n) > 2 else "") if n else nomes_do_lado(lado)

    ficha = ficha_da_capa(capa)
    ficha.update(base.get("ficha_recursal", {}))
    # Na fase de cumprimento, a capa traz a classe e os polos da execução; a ação é a das decisões de conhecimento.
    fase_de_execucao = bool(re.search(r"cumprimento de senten|execu[cç][aã]o|liquida[cç][aã]o", ficha["classe"], re.I))
    if fase_de_execucao:
        original = next((c for b in base["blocos"] if peca[b["peca"]]["tratamento"] == "decisão"
                         for c in re.findall(r"CLASSE:\s*([^()\n]+?)\s*\(\d+\)", b["texto"])
                         if not re.search(r"cumprimento|execu|liquida|apela|agravo|embargos", c, re.I)), None)
        if original:
            ficha["classe"] = f"{_bonito(original.strip())}, em {ficha['classe'].lower()}"
        else:
            fase_de_execucao = False

    def papel_na_capa(e: dict, lado: str) -> str:
        chave = _plano(FORMA_SOCIETARIA.sub("", e["nome"]))[:25]
        achado = next((pp for nome, pp in papeis if chave and (chave in nome or nome[:25] in _plano(e["nome"]))), "")
        feminino = FEMININO.get(achado, achado)
        # Pessoa: o rótulo da capa é genérico; o feminino vem do papel descrito no elenco.
        if e.get("tipo") != "pessoa" or re.match(rf"{re.escape(_plano(feminino))}(?!\w)", _plano(e.get("papel") or "").strip()):
            achado = feminino
        origem = "autora" if lado == "autor" else "ré"
        if fase_de_execucao and re.match(r"(?:exequente|executad)", achado):
            return origem
        if achado and re.match(r"(?:apela|agrava|recorr|embarga)", achado):
            return f"{achado} ({origem} na origem)"
        return achado or origem

    def legenda(e: dict, lado: str) -> dict:
        curto = e.get("nome_curto")
        nome = nomes.exibir.get(curto, e["nome"])
        return {"id": lado, "nome": nome, "papel": papel_na_capa(e, lado)}

    pagina = {
        "titulo": f"{titulo_do_lado('autor')} x {titulo_do_lado('reu')}",
        "ficha": ficha,
        "processo": (numero.group(1) if numero and numero.groups() else numero.group(0) if numero else ""),
        "juizo": orgao.group(1).strip() if orgao else "",
        "situacao_em": max(datas_pecas) if datas_pecas else "",
        "pergunta": nomes.texto(caso.get("pergunta", "")), "resposta": _sem_bastidor(nomes.texto(caso.get("resposta", ""))),
        "resposta_fonte": caso.get("blocos", []),
        "lados": [legenda(e, "autor") for e in partes["autor"][:2]] + [legenda(e, "reu") for e in partes["reu"][:3]]
                 + [{"id": "juizo", "nome": "Juízo", "papel": ""}],
        "colunas": {"autor": f"{rotulo_lado['autor'][0].capitalize()} {'dizem' if rotulo_lado['autor'][0].endswith('s') else 'diz'}",
                    "reu": f"{rotulo_lado['reu'][0].capitalize()} {'dizem' if rotulo_lado['reu'][0].endswith('s') else 'diz'}"},
    }
    if not caso.get("pergunta") or not caso.get("resposta"):
        avisos.append("caso: falta a pergunta central ou a resposta até agora")
    elif caso.get("apoio") is not None and caso["apoio"] < P.SIM:
        avisos.append(f"caso: a resposta tem apoio {caso['apoio']} nos blocos citados")
    for campo in ("pergunta", "resposta"):
        if _excede(pagina[campo], campo):
            avisos.append(f"caso: {campo} acima de {LIMITES[campo][0]} {LIMITES[campo][1]}")

    # ------------------------------------------------ marcos
    # Documentos contíguos do mesmo julgamento compartilham o marco do acórdão.
    julgamento: dict[int, int] = {}
    anterior = None
    for p in base["pecas"]:
        if p["tipo"] != "acordao_deste_processo" or p["tratamento"] != "decisão":
            anterior = None
            continue
        componente = re.search(r"(?:^|\()\s*(relat[oó]rio|voto|ementa|certid[aã]o)", p.get("nome", ""), re.I)
        if anterior and componente and iso(p.get("data")) == iso(anterior.get("data")):
            julgamento[p["ordem"]] = julgamento[anterior["ordem"]]
        else:
            julgamento[p["ordem"]] = p["ordem"]
        anterior = p
    marcos: dict[int, dict] = {}
    principais = set()
    for d in m.get("decisoes", []):
        original = bloco[d["bloco"]]["peca"]
        o = julgamento.get(original, original)
        if peca[o]["tratamento"] != "decisão" or not d.get("texto"):
            continue
        principal = d.get("tipo") in ("sentença", "acórdão")
        if o in marcos:
            anterior = marcos[o]
            if not principal or (o in principais and not _excede(anterior["texto"], "decisao")):
                anterior["fonte"].append(d["bloco"])
                continue
        if principal:
            principais.add(o)
        tipo = "acórdão" if o in julgamento else "sentença" if peca[o]["tipo"] == "sentenca" else d.get("tipo")
        marcos[o] = {"tipo": tipo if tipo in ARTIGO else "outra", "texto": nomes.texto(d["texto"]),
                     "fonte": [d["bloco"]] + marcos.get(o, {}).get("fonte", [])}
    ocultos = {int(c["marco"][1:]) for c in ajustes if c.get("ocultar") and re.fullmatch(r"M\d+", c.get("marco") or "")}
    # Recupera o comando literal de sentença/acórdão não listado na redação.
    for p in base["pecas"]:
        o = julgamento.get(p["ordem"], p["ordem"])
        if o in marcos or p["tratamento"] != "decisão" or p["tipo"] not in ("sentenca", "acordao_deste_processo"):
            continue
        for b in base["blocos"]:
            if b["peca"] != p["ordem"] or b.get("titulo"):
                continue
            comando = re.search(r"\b(?:julgo|denego|concedo|extingo|nego provimento|dou provimento|negar provimento|dar provimento)\b[^.;]*", b["texto"], re.I)
            if comando:
                texto = " ".join(comando.group().split()[:14])
                marcos[o] = {"tipo": "acórdão" if o in julgamento else "sentença", "texto": texto, "fonte": [b["id"]]}
                break
    for o, raiz in julgamento.items():
        if raiz in marcos:
            marcos[raiz]["fonte"] = list(dict.fromkeys(marcos[raiz]["fonte"] +
                [b["id"] for b in base["blocos"] if b["peca"] == o and not b.get("titulo")]))
    # Decisão de tutela que a redação não listou vira marco de liminar com aviso; despacho não conta.
    for p in base["pecas"]:
        if p["tratamento"] != "decisão" or p["ordem"] in marcos or p["ordem"] in julgamento or _plano(p.get("nome", "")).startswith("despacho"):
            continue
        achado = next(((b, t) for b in base["blocos"] if b["peca"] == p["ordem"] for t in [TUTELA.search(b["texto"])] if t), None)
        if achado:
            b, t = achado
            marcos[p["ordem"]] = {"tipo": "liminar", "texto": TEXTO_DA_TUTELA[t.group(1).lower()], "fonte": [b["id"]]}
            if p["ordem"] not in ocultos:
                avisos.append(f"decisões: decisão de tutela {p.get('id_pje') or ''} de {p['data']} (peça {p['ordem']}, {b['id']}) "
                              "fora das decisões da redação; marco tirado do texto da peça")
    for p in base["pecas"]:
        if p["tratamento"] != "decisão" or p["ordem"] in marcos:
            continue
        bs = [b for b in base["blocos"] if b["peca"] == p["ordem"]]
        for b in bs:
            comando = re.search(r"\b(?:n[ãa]o admito|n[ãa]o conhe[çc]o)\b", b["texto"], re.I)
            if comando:
                from revisao_documental import clausula
                marcos[p["ordem"]] = {"tipo": "terminativa", "texto": clausula(b["texto"], comando.start()).lower(),
                                      "fonte": [b["id"]]}
                break
    for c in ajustes:
        if c.get("ocultar") and c.get("marco") in {f"M{o}" for o in marcos}:
            aplicada(c)
    for o in ocultos:
        marcos.pop(o, None)
    from revisao_documental import dispositivo
    for o, mc in marcos.items():
        if mc["tipo"] == "outra" and peca[o]["tipo"] == "decisao_ou_despacho":
            texto = _plano(" ".join([mc["texto"]] + [bloco[i]["texto"] for i in mc["fonte"]]))
            if TUTELA_PROVISORIA.search(texto) and not DESFECHO_FINAL.search(texto):
                mc["tipo"] = "liminar"
        if o not in principais and mc["tipo"] == "sentença" and not re.search(r"deneg|julg|improced|proced|extin|rejeit.*pedido|segurança", mc["texto"], re.I):
            literal = dispositivo([b for b in base["blocos"] if julgamento.get(b["peca"], b["peca"]) == o], mc["tipo"])
            if literal:
                mc["texto"], mc["fonte"] = literal
    # A decisão juntada semanas depois, como a do STJ trazida na baixa dos autos, vale pela data em que foi
    # assinada; a diferença de poucos dias é só o registro no PJe, cuja data prevalece.
    from datetime import date
    from revisao_documental import data_da_assinatura
    data_marco: dict[int, str] = {}
    for o, mc in marcos.items():
        bs = [b for b in base["blocos"] if b["peca"] == o]
        posicoes = [n for n, b in enumerate(bs) if b["id"] in mc["fonte"][:1]]
        assinada = data_da_assinatura(bs, posicoes[0] + 1) if posicoes else None
        juntada = iso(peca[o].get("data"))
        if assinada and len(juntada) == 10 and (date.fromisoformat(juntada) - date.fromisoformat(assinada)).days > 15:
            data_marco[o] = assinada
    chave_tempo = lambda o: (data_marco.get(o) or iso(peca[o].get("data")), o)  # noqa: E731
    ordem_marcos = sorted(marcos, key=chave_tempo)

    def fase_de(ordem: int) -> int:
        """1 a n: trechos que terminam em cada marco; n + 1: depois do último."""
        return 1 + sum(1 for o in ordem_marcos if chave_tempo(o) < chave_tempo(ordem))

    # ------------------------------------------------ atos: peças do mesmo lado no mesmo dia são um ato só
    # (no PJe, a petição e a peça que ela junta costumam vir em documentos separados)
    alias: dict[int, int] = {}
    primeira_do_dia: dict[tuple, int] = {}
    for p in base["pecas"]:
        if p["tratamento"] not in ("argumento", "decisão"):
            continue
        chave = (p["data"], lado_peca[p["ordem"]])
        if p["data"] and chave in primeira_do_dia and p["ordem"] not in marcos:
            alias[p["ordem"]] = primeira_do_dia[chave]
        else:
            alias[p["ordem"]] = p["ordem"]
            if p["ordem"] not in marcos:
                primeira_do_dia[chave] = p["ordem"]
    grupo: dict[int, set[int]] = {}
    for o, a in alias.items():
        grupo.setdefault(a, set()).add(o)

    def ato_da_peca(ordem: int) -> int:
        return alias.get(ordem, ordem)

    # pontos a decidir: folhas do esboço
    questoes = m["questoes"]
    filhos = {q["id"]: [x for x in questoes if x.get("pai") == q["id"]] for q in questoes if not q.get("pai")}
    folhas = [q for q in questoes if q.get("pai") or not filhos.get(q["id"])]
    por_id = {q["id"]: q for q in questoes}

    def pecas_de_parte(ids: list[str]) -> list[int]:
        return sorted({bloco[i]["peca"] for i in ids if i in bloco and peca[bloco[i]["peca"]]["tratamento"] == "argumento"})

    origem: dict[str, int] = {}
    for q in folhas:
        ids = list(q.get("blocos") or []) + [i for lado in ("autor", "reu") for i in (q.get(lado) or {}).get("blocos", [])]
        candidatas = pecas_de_parte(ids)
        piso = pecas_de_parte(por_id[q["pai"]].get("blocos") or []) if q.get("pai") else []
        validas = [o for o in candidatas if not piso or o >= piso[0]] or candidatas
        if not validas:
            validas = [d["peca"] for d in q.get("discutida_em", []) if peca[d["peca"]]["tratamento"] == "argumento"]
        if validas:
            origem[q["id"]] = ato_da_peca(validas[0])

    # fato que narra o próprio ato: mesma data da peça, de preferência ligado a ela e do mesmo lado
    ligados = {p["ordem"]: set(p.get("fatos", [])) for p in m.get("pecas", [])}
    usados: set[str] = set()

    def fato_do_ato(ordem: int) -> dict | None:
        dia = iso(peca[ordem]["data"])
        if not dia:
            return None
        do_grupo = set().union(*(ligados.get(o, set()) for o in grupo.get(ordem, {ordem})))
        candidatos = []
        ordens = grupo.get(ordem, {ordem})
        for f in m["fatos"]:
            da_peca = any(bloco[i]["peca"] in ordens for i in f.get("blocos", []) if i in bloco)
            if f["id"] in usados or (iso(f.get("data")) != dia and not da_peca) or not VERBO_DE_ATO.search(f["texto"]):
                continue
            if not verbo_cabe_na_peca(f["texto"], peca[ordem]["tipo"]):
                continue
            quem = _primeiro_citado(_sem_segundo(f["texto"]), m["elenco"], inicio=4, prenome=True)   # o fato começa por quem agiu
            if not quem:
                continue
            mesmo_lado = bool(quem) and LADO_DO_ELENCO.get(quem.get("polo")) == lado_peca[ordem]
            candidatos.append((iso(f.get("data")) != dia, not mesmo_lado, f["id"] not in do_grupo, f))
        if not candidatos:
            return None
        escolhido = min(candidatos, key=lambda c: c[:3])
        if escolhido[1] and lado_peca[ordem] != "juizo":
            return None
        return escolhido[3]

    pedidos_julgados = {ato_da_peca(bloco[i]["peca"]) for x in m["pedidos"] if x.get("resultado") in JULGADOS
                        and x.get("pretensao") != P.ANDAMENTO for i in x.get("blocos") or [] if i in bloco}

    def parte_da_peca(ordem: int) -> str:
        textos = [b["texto"] for b in base["blocos"] if b["peca"] == ordem]
        orgao = autoria.orgao_da_peca(textos)
        if orgao:
            return orgao
        lado = lado_peca[ordem]
        if lado not in partes or not partes[lado]:
            dono = autoria.autor_da_peca(textos, m["elenco"])
            return nomes.exibir.get(dono, dono) if dono else ("O juízo" if lado == "juizo" else "Parte")
        if len(partes[lado]) == 1:
            return nomes.exibir.get(partes[lado][0].get("nome_curto"), partes[lado][0]["nome"])
        inicio = " ".join(b["texto"] for b in base["blocos"] if b["peca"] == ordem)[:2500]
        quem = _primeiro_citado(inicio, partes[lado])
        if quem:
            return nomes.exibir.get(quem.get("nome_curto"), quem["nome"])
        return nomes_do_lado(lado)

    lado_de = {e.get("nome_curto"): LADO_DO_ELENCO.get(e.get("polo"), "outro") for e in m["elenco"]}
    from nomes_partes import aliases
    for variante, chave in aliases(m["elenco"]).items():
        lado_de.setdefault(variante, lado_de.get(chave, "outro"))
    posicao = {b["id"]: n for n, b in enumerate(base["blocos"])}
    # Em cada pretensão, vale o resultado dos pedidos do lado que a formulou primeiro: o pedido oposto só o espelha.
    def lado_pedido(x):
        lado = lado_de.get(x.get("quem_pede"), "outro")
        if lado == "outro":
            lados = {lado_peca[bloco[i]["peca"]] for i in x.get("blocos", []) if i in bloco}
            lados &= {"autor", "reu"}
            if len(lados) == 1:
                lado = next(iter(lados))
        return lado

    # Espécies de recurso e o nome da peça que as interpõe.
    ESPECIES = {r"recurso especial|\bespecial\b": r"recurso especial|\bresp\b",
                r"extraordin": r"extraordin", r"apela": r"apela", r"embargos": r"embargos",
                r"agravo": r"agravo"}
    # Conteúdo de um ato de parte: o pedido ou a posição que a própria peça sustenta, nunca o de outra peça.
    from revisao_documental import apoiado, comando_do_ato, limitar
    texto_da_peca: dict[int, str] = {}
    for b in base["blocos"]:
        if not b.get("titulo"):
            texto_da_peca[b["peca"]] = texto_da_peca.get(b["peca"], "") + " " + b["texto"]
    # Trecho transcrito de outra decisão dentro da petição ("(...) julgo procedente", seguido da referência ao outro
    # processo) não é o argumento da peça.
    deste = {n[:10] for n in re.findall(r"\d{7}-\d{2}\.\d{4}\.\d\.\d{2}\.\d{4}", capa)}
    transcritos: set[str] = set()
    da_peca: dict[int, list[dict]] = {}
    for b in base["blocos"]:
        if not b.get("titulo"):
            da_peca.setdefault(b["peca"], []).append(b)
    for o, bs in da_peca.items():
        if peca[o]["tratamento"] != "argumento":
            continue
        for n, b in enumerate(bs):
            seguintes = " ".join(x["texto"] for x in bs[n + 1:n + 4] if x["pagina"] == b["pagina"])
            alheio = any(c[:10] not in deste for c in re.findall(r"\d{7}-\d{2}\.\d{4}\.\d\.\d{2}\.\d{4}", seguintes))
            if re.match(r"\s*(?:\(\s*\.\.\.\s*\)|\[\s*\.\.\.\s*\])", b["texto"]) or (
                    alheio and re.search(r"\b(?:julgo|concedo|denego|ante o exposto|dispositivo)\b", b["texto"], re.I)):
                transcritos.add(b["id"])
    pretensoes = {q["id"]: q for q in questoes if not q.get("pai")}
    PROVISORIO = re.compile(r"liminar|tutela|urg[êe]ncia|evid[êe]ncia", re.I)
    JUNTADA = re.compile(r"^\s*(?:juntada|juntar)\b", re.I)
    ARQUIVAMENTO = re.compile(r"\b(?:ajuiz|impetr|interp[oô]s|prop[oô]s)", re.I)

    def pedido_da_peca(ordens: set[int], lado: str, inicial: bool = False):
        """(verbo, texto, fonte, peça) do pedido que as peças do ato formulam ou renovam, com apoio no texto delas."""
        candidatos = []
        for x in m["pedidos"]:
            meus = [i for i in x.get("blocos", []) if i in bloco and bloco[i]["peca"] in ordens]
            if not meus or lado_pedido(x) != lado or JUNTADA.search(x.get("texto", "")):
                continue
            andamento = x.get("pretensao") not in pretensoes
            if inicial and andamento:
                continue
            conteudo = nomes.texto(x.get("curto") or x.get("texto", "")).rstrip(".")
            alvo = max(meus, key=lambda i: ((bloco[i].get("jev") or {}).get("pedido", 0), -posicao.get(i, 0)))
            if not apoiado(conteudo, texto_da_peca.get(bloco[alvo]["peca"], "")):
                continue
            todos = [i for i in x["blocos"] if i in bloco]
            primeiro = min(todos, key=lambda i: posicao.get(i, 10**9))
            provisorio = bool(PROVISORIO.search(pretensoes.get(x.get("pretensao"), {}).get("rotulo", "") + " " + conteudo))
            if inicial:   # a pretensão principal antes da tutela provisória, na ordem da petição
                chave = (not provisorio, -posicao.get(primeiro, 0))
            else:         # o pedido da espécie da peça ("Recurso especial"), o que ela mais destaca e o mais próprio dela
                especie = any(re.search(nome, pretensoes.get(x.get("pretensao"), {}).get("rotulo", ""), re.I)
                              and re.search(nome, " ".join(peca[k].get("nome", "") for k in ordens), re.I)
                              for nome in ESPECIES)
                chave = (not andamento, especie, round(sum((bloco[i].get("jev") or {}).get("pedido", 0) for i in meus), 2),
                         len(meus) / len(todos))
            verbo = "pede" if inicial else "requer" if bloco[primeiro]["peca"] in ordens else "reitera"
            if verbo == "reitera" and any(peca[k]["tipo"] == "recurso" and re.search(r"^apela", peca[k].get("nome", ""), re.I) for k in ordens):
                verbo = "apela"   # a apelação renova o pedido da inicial; não é repetição
            fonte = [i for i in meus if bloco[i]["peca"] == bloco[alvo]["peca"]]
            candidatos.append((chave, verbo, conteudo, fonte, bloco[alvo]["peca"], x))
        if not candidatos:
            return None
        _, verbo, conteudo, fonte, o_alvo, x = max(candidatos, key=lambda c: c[0])
        return verbo, conteudo, fonte, o_alvo, x

    def tutela_concedida_ate(o: int) -> bool:
        return any(x.get("resultado") in ("deferido", "deferido em parte") and lado_pedido(x) == "autor"
                   and PROVISORIO.search(pretensoes.get(x.get("pretensao"), {}).get("rotulo", "") + " " + x.get("texto", ""))
                   and any(i in bloco and chave_tempo(bloco[i]["peca"]) < chave_tempo(o) for i in x.get("blocos_decisao") or [])
                   for x in m["pedidos"])

    def posicao_da_peca(ordens: set[int], lado: str):
        for q in folhas:
            pos = q.get(lado) or {}
            meus = [i for i in pos.get("blocos", []) if i in bloco and bloco[i]["peca"] in ordens and i not in transcritos]
            conteudo = nomes.texto(pos.get("curto") or pos.get("texto", "")).rstrip(".")
            if meus and conteudo and apoiado(conteudo, texto_da_peca.get(bloco[meus[0]]["peca"], "")):
                return "sustenta", conteudo, meus, bloco[meus[0]]["peca"], None
        return None

    def parecer_da_peca(ordens: set[int], o: int):
        """Fiscal da lei sem pedido próprio: o sentido da conclusão do parecer ("opina pelo provimento da ação")."""
        for b in reversed([b for b in base["blocos"] if b["peca"] in ordens]):
            achado = OPINIAO.search(b["texto"])
            if not achado:
                continue
            favoravel = not re.match(r"des|im|in|deneg|manuten", achado[1], re.I)
            if re.match(r"recurso|apela|agravo|embargos", achado[2], re.I):
                recursos = [k for k in peca if peca[k]["tipo"] in ("recurso", "embargos_de_declaracao")
                            and chave_tempo(k) < chave_tempo(o) and lado_peca.get(k) in ("autor", "reu")]
                if not recursos:
                    return None
                lado = lado_peca[max(recursos, key=chave_tempo)]
            else:
                lado = "autor"
            if not favoravel:
                lado = "reu" if lado == "autor" else "autor"
            return f"{parte_da_peca(o)} opina a favor de {nomes_do_lado(lado)}", [b["id"]]
        return None

    atos: dict[str, dict] = {}
    por_ato: dict[int, list[str]] = {}
    for qid, o in origem.items():
        por_ato.setdefault(o, []).append(qid)
    for p in base["pecas"]:
        o = p["ordem"]
        if p["tratamento"] not in ("argumento", "decisão") or alias.get(o) != o or o in marcos or o in julgamento:
            continue
        inicial = p["tipo"] == "peticao_inicial"
        fato = fato_do_ato(o) if p["tratamento"] != "decisão" else None
        if fato and (re.search(r"\bjunt(?:ou|a)\b", fato["texto"], re.I) or (inicial and not ARQUIVAMENTO.search(fato["texto"]))):
            fato = None
        ordens = grupo.get(o, {o})
        # A interposição de recurso pela parte é ato do processo, ainda que a redação não tenha lido a peça.
        interposto = lado_peca[o] in ("autor", "reu") and any(
            peca[k]["tipo"] == "recurso" and RECURSO_INTERPOSTO.match(_plano(peca[k].get("tipo_na_capa") or peca[k].get("nome", "")))
            for k in ordens)
        if not (por_ato.get(o) or fato or o in pedidos_julgados or inicial or p["tratamento"] == "decisão" or interposto):
            continue
        if ordem_marcos and chave_tempo(o) > chave_tempo(ordem_marcos[-1]) and not (por_ato.get(o) or interposto):
            continue   # depois da última decisão, só o que levanta questão ou recorre fica em aberto
        representante = o
        if p["tratamento"] == "decisão":
            comando = comando_do_ato([b for b in base["blocos"] if b["peca"] == o])
            if not comando:
                continue
            texto, fonte = comando
        elif inicial and re.search(r"mandado de seguran", base.get("capa", "") + " ".join(
                texto_da_peca.get(k, "")[:6000] for k in sorted(ordens)), re.I):
            quem = parte_da_peca(o)
            texto = f"{quem} {'impetram' if ' e ' in quem else 'impetra'} mandado de segurança"
            fonte = [b["id"] for b in base["blocos"] if b["peca"] in ordens and not b["titulo"]][:1]
        elif fato:
            usados.add(fato["id"])
            fonte = [i for i in fato["blocos"] if i in bloco]
            texto = com_cargo(nomes.texto(_sem_segundo(fato["texto"])), [bloco[i]["texto"] for i in fonte])
        else:
            achado = pedido_da_peca(ordens, lado_peca[o], inicial) or (None if inicial else posicao_da_peca(ordens, lado_peca[o]))
            if achado:
                verbo, conteudo, fonte, representante, x = achado
                if not tutela_concedida_ate(o):   # só se confirma a tutela que alguma decisão concedeu
                    conteudo = CONFIRMAR_TUTELA.sub("", conteudo).strip() or conteudo
                quem = [nomes.exibir.get(n) for n in re.split(r",\s*", (x or {}).get("quem_pede") or "")]
                autor = " e ".join(quem) if quem and all(quem) else parte_da_peca(representante)
                if " e " in autor:   # coautoras falam no plural
                    verbo = {"requer": "requerem", "pede": "pedem", "reitera": "reiteram", "sustenta": "sustentam", "apela": "apelam"}[verbo]
                minuscula = verbo not in ("pede", "pedem") and not conteudo[1:2].isupper()   # sigla fica como está ("ABC pode…")
                texto = limitar(f"{autor} {verbo}: {conteudo[:1].lower() if minuscula else conteudo[:1]}{conteudo[1:]}")
            elif inicial:
                texto = f"{parte_da_peca(o)} apresenta a petição inicial"
                fonte = [b["id"] for b in base["blocos"] if b["peca"] in ordens and not b["titulo"]][:1]
            elif interposto:
                anterior = [om for om in ordem_marcos if chave_tempo(om) < chave_tempo(o)]
                recorrida = {"sentença": " da sentença", "acórdão": " do acórdão", "liminar": " da decisão"}.get(
                    marcos[anterior[-1]]["tipo"], "") if anterior else ""
                especie = _plano(next((peca[k].get("tipo_na_capa") or peca[k].get("nome", "")) for k in sorted(ordens)
                                      if peca[k]["tipo"] == "recurso"))
                verbo = "apela" if especie.startswith("apela") else "agrava" if especie.startswith("agravo") else "recorre"
                texto = f"{parte_da_peca(o)} {verbo}{recorrida}"
                pedido = [b["id"] for b in base["blocos"] if b["peca"] in ordens and not b["titulo"]
                          and re.match(r"\s*(?:requer|pede|postula)", b["texto"], re.I)]
                fonte = pedido[:1] or [b["id"] for b in base["blocos"] if b["peca"] in ordens and not b["titulo"]][:1]
            elif lado_peca[o] not in ("autor", "reu") and parecer_da_peca(ordens, o):
                texto, fonte = parecer_da_peca(ordens, o)
            elif por_ato.get(o):
                texto = f"{parte_da_peca(o)} discute " + "; ".join(nomes.texto(por_id[q].get("rotulo", por_id[q]["texto"])) for q in por_ato[o])
                fonte = [b["id"] for b in base["blocos"] if b["peca"] in ordens and not b["titulo"]][:1]
            else:
                continue
        if not fonte:
            continue
        # A peça exibida é a que contém o conteúdo, não a capa de juntada do mesmo dia.
        atos[f"A{o}"] = {"id": f"A{o}", "ordem": representante, "fase": fase_de(o), "data": iso(p["data"]),
                         "lado": lado_peca[o], "texto": texto, "fonte": fonte, "questoes": []}

    tem_papel_recursal = any(PAPEL_RECURSAL.search(_plano(p)) for _, p in papeis) or any(
        PAPEL_RECURSAL.search(_plano(e.get("papel", ""))) for e in m["elenco"]
        if LADO_DO_ELENCO.get(e.get("polo")) in ("autor", "reu"))

    def lado_designado(texto: str) -> str | None:
        """Polo da designação que abre a frase ("A autora...", "O apelante..."). A designação recursal vale pelo
        papel que a capa ou o elenco dá a uma parte."""
        achado = DESIGNACAO.match(_plano(texto))
        if not achado:
            return None
        termo = achado[1]
        # "Requerente" é o autor só sem papel recursal; no tribunal, pode ser quem pede no recurso.
        if termo in DESIGNACAO_FIXA and (termo != "requerente" or not tem_papel_recursal):
            return DESIGNACAO_FIXA[termo]
        raiz = re.sub(r"(?<=d)[ao]$", "", termo)
        lados = set()
        for e in m["elenco"]:
            lado = LADO_DO_ELENCO.get(e.get("polo"))
            nome = _plano(e["nome"])
            if lado in ("autor", "reu") and (re.match(rf"(?:parte )?{raiz}", _plano(e.get("papel", ""))) or any(
                    p.startswith(raiz) and n and (n in nome or nome in n) for n, p in papeis)):
                lados.add(lado)
        return next(iter(lados)) if len(lados) == 1 else None

    def ato_do_fato(f: dict, fase: int) -> dict:
        fonte = [i for i in f["blocos"] if i in bloco]
        texto = _sem_segundo(f["texto"])
        quem = _primeiro_citado(texto, m["elenco"], prenome=True)
        lado = lado_designado(texto) or (LADO_DO_ELENCO.get(quem.get("polo"), "outro") if quem else "outro")
        return {"id": f["id"], "ordem": -1, "fase": fase, "data": f["data"], "lado": lado,
                "texto": com_cargo(nomes.texto(texto), [bloco[i]["texto"] for i in fonte]),
                "fonte": fonte, "questoes": [], "mais_questoes": 0}

    fatos_datados = [f for f in m["fatos"] if f.get("data") and f["id"] not in usados
                     and any(i in bloco for i in f.get("blocos") or [])]
    # fatos-chave anteriores à ação
    inicial = next((iso(p["data"]) for p in base["pecas"] if p["tipo"] == "peticao_inicial" and p.get("data")),
                   min(datas_pecas) if datas_pecas else "")
    for f in fatos_datados:
        if f.get("chave") and inicial and f["data"] < inicial[:len(f["data"])]:
            atos[f["id"]] = ato_do_fato(f, 0)

    # ------------------------------------------------ questões: coluna do juízo
    pedidos_da = {}
    for x in m["pedidos"]:
        pedidos_da.setdefault(x.get("pretensao"), []).append(x)
    ultimo_marco = ordem_marcos[-1] if ordem_marcos else None

    def juizo(q: dict, o: int) -> tuple:
        corrigida = q.get("na_decisao_corrigida")
        nd, _, conferir = decisao_da_questao(q, bloco, peca)
        if nd == "a favor de quem pede":
            return a_favor("autor"), "autor", conferir
        if nd == "a favor de quem responde":
            return a_favor("reu"), "reu", conferir
        if not corrigida and (q.get("posterior_a_decisao") or ultimo_marco is None or chave_tempo(o) > chave_tempo(ultimo_marco)):
            return "Pendente", "vazio", conferir
        resultados = {x["resultado"] for x in pedidos_da.get(q.get("pai") or q["id"], [])}
        if not corrigida and resultados and resultados <= {"prejudicado"}:
            return "Prejudicado", "vazio", conferir
        if nd == "não decidida":
            return "Não decidiu", "vazio", conferir
        return "Não tratou", "vazio", conferir

    def rotulo(q: dict) -> str:
        if q.get("rotulo"):
            return q["rotulo"]
        return re.sub(r"(?<=[a-zà-ÿ])(?=[A-Z])", " ", q.get("nome_curto", q["id"])).capitalize()

    ocultas = {c["questao"] for c in ajustes if c.get("questao") and c.get("ocultar")}
    ids_folhas = {q["id"] for q in folhas}
    for c in ajustes:
        if c.get("questao") in ocultas and c["questao"] in origem and c.get("ocultar"):
            aplicada(c)
        if c.get("questao") in ids_folhas and c.get("ato"):
            if c["ato"] in atos and re.fullmatch(r"A\d+", c["ato"]):
                origem[c["questao"]] = int(c["ato"][1:])
                aplicada(c)
            else:
                avisos.append(f"correção: ato {c['ato']} inexistente")
    chave_de = {q["id"]: q.get("chave", False) for q in questoes}
    for q in folhas:
        if q["id"] in ocultas:
            continue
        if q["id"] not in origem:
            avisos.append(f"questão {q['id']} sem ato: nenhum bloco de peça de parte")
            continue
        if f"A{origem[q['id']]}" not in atos:
            continue
        a = atos[f"A{origem[q['id']]}"]
        texto_juizo, marca, conferir = juizo(q, origem[q["id"]])
        item = {"id": q["id"], "rotulo": nomes.texto(rotulo(q)),
                "autor": nomes.texto((q.get("autor") or {}).get("curto") or (q.get("autor") or {}).get("texto", "")),
                "reu": nomes.texto((q.get("reu") or {}).get("curto") or (q.get("reu") or {}).get("texto", "")),
                "juizo": texto_juizo, "marca": marca, "conferir": conferir,
                "fonte_autor": [i for i in (q.get("autor") or {}).get("blocos", []) if i in bloco],
                "fonte_reu": [i for i in (q.get("reu") or {}).get("blocos", []) if i in bloco],
                "fonte_juizo": decisao_da_questao(q, bloco, peca)[1],
                "fonte": [i for i in q.get("blocos") or [] if i in bloco], "_chave": chave_de.get(q["id"], False)}
        if not item["autor"] and not item["reu"]:
            continue   # sem posição de parte, não há debate a mostrar
        a["questoes"].append(item)
        if q.get("rotulo") and _excede(q["rotulo"], "rotulo"):
            avisos.append(f"questão {q['id']}: rótulo acima de {LIMITES['rotulo'][0]} palavras")
        for lado in ("autor", "reu"):
            curto = (q.get(lado) or {}).get("curto", "")
            if _excede(curto, "curto"):
                avisos.append(f"questão {q['id']}: posição {'da parte autora' if lado == 'autor' else 'da parte ré'} "
                              f"acima de {LIMITES['curto'][0]} palavras")
        ordem_decisao = q.get("decisao_peca")
        if ordem_decisao in peca and peca[ordem_decisao]["tratamento"] != "decisão":
            avisos.append(f"questão {q['id']}: a peça {ordem_decisao} citada como decisão é um documento de outro tipo")
            item["conferir"] = True
        if conferir:
            avisos.append(f"questão {q['id']}: na decisão, a redação leu \"{q.get('na_decisao')}\" e o Jev "
                          f"\"{q.get('na_decisao_jev')}\"")
    posicao_questao = {q["id"]: tuple(int(n) for n in q["numero"].split(".")) for q in questoes}
    for a in atos.values():
        # Só encurta depois de mover e ocultar questões. A redação manual prevalece nos ajustes abaixo.
        if a["questoes"] and a["ordem"] in peca:
            p = peca[a["ordem"]]
            frase = FRASE_DO_TIPO.get(p["tipo"], "{p} se manifesta")
            if p["tipo"] == "peticao_inicial" and re.search(r"\bimpetram? mandado de segurança$", a["texto"]):
                frase = "{p} impetra mandado de segurança"
            elif p["tipo"] == "recurso":
                especie = _plano(p.get("tipo_na_capa") or p.get("nome", ""))
                if especie.startswith("apela"):
                    frase = "{p} apela"
                elif especie.startswith("agravo"):
                    frase = "{p} agrava"
                elif especie.startswith("contrarrazo"):
                    frase = "{p} apresenta contrarrazões"
            parte = nomes.exibir.get(autores.get(a["ordem"])) or parte_da_peca(a["ordem"])
            if " e " in parte and frase.startswith("{p} "):
                frase = re.sub(r"^({p} (?:se )?\w+)", r"\1m", frase)
            a["texto"] = frase.format(p=parte)
        a["questoes"].sort(key=lambda x: (not x.pop("_chave"), posicao_questao[x["id"]]))
        a["mais_questoes"] = max(0, len(a["questoes"]) - MAX_QUESTOES)
        if a["mais_questoes"]:
            avisos.append(f"ato {a['id']}: {len(a['questoes'])} questões; aparecem {MAX_QUESTOES}")
            a["questoes_ocultas"] = [x["id"] for x in a["questoes"][MAX_QUESTOES:]]
            a["questoes"] = a["questoes"][:MAX_QUESTOES]

    # ------------------------------------------------ pedidos julgados em cada marco
    rotulo_pretensao = {q["id"]: rotulo(q) for q in questoes if not q.get("pai")}
    # Fiscal da lei e terceiros opinam sobre a pretensão; ela pertence à parte que a formulou.
    dono: dict[str, str] = {}
    for x in sorted(m["pedidos"], key=lambda x: (lado_pedido(x) not in ("autor", "reu"),
                                                 min((posicao.get(i, 10**9) for i in x.get("blocos") or []), default=10**9))):
        dono.setdefault(x.get("pretensao"), lado_pedido(x))
    # Recurso nomeado na pretensão ("Recurso especial de X") só existe depois de interposto.

    def interposto_ate(rotulo_pretensao: str, o: int) -> bool:
        for nome, especie in ESPECIES.items():
            if re.search(nome, rotulo_pretensao, re.I):
                return bool(re.search(especie, pagina["ficha"]["classe"], re.I)) or any(p["tratamento"] == "argumento" and chave_tempo(p["ordem"]) <= chave_tempo(o)
                           and re.search(especie, p.get("nome", "") + " " + P.ROTULO_TIPO.get(p["tipo"], ""), re.I)
                           for p in base["pecas"])
        return True

    def agregado(resultados: list[str]) -> str:
        """Resultado da pretensão: pedidos acolhidos e rejeitados do mesmo lado fazem um acolhimento parcial."""
        r = set(resultados) - ({"prejudicado"} if set(resultados) - {"prejudicado"} else set())
        if len(r) == 1:
            return next(iter(r))
        return "deferido em parte" if r & {"deferido", "deferido em parte"} and r & {"indeferido"} or r == {"deferido", "deferido em parte"} else ""

    texto_julgado: dict[int, str] = {}
    for b in base["blocos"]:
        texto_julgado.setdefault(julgamento.get(b["peca"], b["peca"]), []).append(b.get("texto", ""))
    texto_julgado = {k: " ".join(v) for k, v in texto_julgado.items()}

    def resultado_no_marco(x: dict, o: int) -> str | None:
        """Resultado exibido no marco. Preliminar e prejudicial só aparecem se a peça as examina, e o resultado
        segue o tema do rótulo: rejeitar a inadequação alegada pelo réu reconhece o cabimento."""
        nome = rotulo_pretensao.get(x.get("pretensao"), "")
        exame = next((e for t, e in TEMAS_PRELIMINARES if re.search(t, nome, re.I)), None)
        if not exame:
            return x["resultado"]
        texto = texto_julgado.get(o, "")
        if not re.search(exame, texto, re.I):
            return None
        if not PRELIMINAR_CONTRARIA.search(x["texto"]) or PRELIMINAR_CONTRARIA.search(nome):
            return x["resultado"]
        decisorio = " ".join(bloco[i].get("texto", "") for i in x.get("blocos_decisao") or []
                             if i in bloco and julgamento.get(bloco[i]["peca"], bloco[i]["peca"]) == o)
        resultado = ("indeferido" if PRELIMINAR_REJEITADA.search(texto)
                     else "deferido" if PRELIMINAR_ACOLHIDA.search(decisorio) else x["resultado"])
        return INVERSO.get(resultado, resultado)

    def especie_da_decisao(nome: str, texto: str) -> str | None:
        """Tutela de urgência e de evidência são espécies distintas: vale a que a decisão nomeia."""
        for esta, outra in ((r"urg[êe]ncia", r"evid[êe]ncia"), (r"evid[êe]ncia", r"urg[êe]ncia")):
            if re.search(esta, nome, re.I) and re.search(outra, texto, re.I) and not re.search(esta, texto, re.I):
                return next((nomes.texto(r) for r in rotulo_pretensao.values() if re.search(outra, r, re.I)), None)
        return nome

    lista_marcos = []
    for n, o in enumerate(ordem_marcos, 1):
        grupos: dict[str, list[str]] = {}
        for x in m["pedidos"]:
            if x.get("resultado") not in JULGADOS or x.get("contrario_de"):
                continue
            if not any(julgamento.get(bloco[i]["peca"], bloco[i]["peca"]) == o for i in x.get("blocos_decisao") or [] if i in bloco):
                continue
            fontes_pedido = [bloco[i]["peca"] for i in x.get("blocos", []) if i in bloco]
            if fontes_pedido and min(chave_tempo(o_) for o_ in fontes_pedido) > chave_tempo(o):
                continue
            andamento = x.get("pretensao") in (None, P.ANDAMENTO) or x.get("pretensao") not in rotulo_pretensao
            if andamento and not (SUCUMBENCIA.search(x["texto"]) and x["resultado"] != "indeferido"):
                continue
            if not andamento and dono.get(x["pretensao"]) != lado_pedido(x):
                continue
            resultado = x["resultado"] if andamento else resultado_no_marco(x, o)
            if resultado is None:
                continue
            nome = nomes.texto(x["texto"]).rstrip(".") if andamento else nomes.texto(rotulo_pretensao[x["pretensao"]])
            if not andamento:
                nome = especie_da_decisao(nome, marcos[o]["texto"])
                if nome is None:
                    continue
            grupos.setdefault(nome, [])
            if resultado not in grupos[nome]:
                grupos[nome].append(resultado)
                grupos[nome].sort(key=ORDEM_RESULTADO.get)
        mc = marcos[o]
        grupos = {k: [agregado(v)] for k, v in grupos.items() if agregado(v)}
        # Resultados de pedidos de outra etapa não descrevem este julgamento.
        if mc["tipo"] in ("sentença", "acórdão"):   # a tutela só aparece no julgamento final quando fica prejudicada
            grupos = {k: v for k, v in grupos.items() if not re.search(r"liminar|tutela|urgência", k, re.I) or v == ["prejudicado"]}
        grupos = {k: v for k, v in grupos.items() if interposto_ate(k, o)}
        if mc["tipo"] == "sentença":
            grupos = {k: v for k, v in grupos.items() if not re.search(r"apela|recurso|admiss", k, re.I)}
        if re.search(r"anul|cass|parcial", mc["texto"], re.I):
            grupos = {k: v for k, v in grupos.items() if not re.search(r"adequa|cabimento", k, re.I)}
        if _excede(mc["texto"], "decisao") and not any(c.get("marco") == f"M{o}" and c.get("texto") for c in ajustes):
            avisos.append(f"decisão M{o}: texto acima de {LIMITES['decisao'][0]} palavras")
        lista_marcos.append({"id": f"M{o}", "ordem": o, "fase": n, "data": chave_tempo(o)[0], "tipo": mc["tipo"],
                             "titulo": f"{TITULO_DO_TIPO[mc['tipo']]}" + (f": {mc['texto'][:1].lower()}{mc['texto'][1:]}".rstrip(".")
                                                                         if mc["texto"] else ""),
                             "fonte": mc["fonte"],
                             "pedidos": [{"pretensao": k, "resultado": ", ".join(v)} for k, v in grupos.items()]})

    # Certidão de remessa é andamento próprio, com sua data e fonte.
    remessas = []
    for b in base['blocos']:
        if peca[b['peca']]['tipo'] != 'certidao_ou_ato_de_secretaria':
            continue
        protocolo = re.search(r'protocolados.{0,90}número\s+(\d{4}/[\d-]+)', b['texto'], re.I)
        if protocolo and re.search(r'transmitidos eletronicamente ao Superior Tribunal de Justiça', b['texto'], re.I):
            remessas.append({'id': f"REM{b['peca']}", 'ordem': b['peca'],
                             'fase': fase_de(b['peca']), 'data': iso(peca[b['peca']]['data']),
                             'lado': 'outro', 'texto': 'Autos remetidos ao STJ, protocolo ' + protocolo[1] + '.',
                             'fonte': [b['id']], 'questoes': []})
    # Fatos posteriores à última peça ou decisão, como intimações recentes, entram na fase em aberto, que só existe
    # quando alguma peça vem depois da última decisão. Processo sem fase em aberto não estica uma fase encerrada.
    ocultados = {c["ato"] for c in ajustes if c.get("ato") and c.get("ocultar") and not c.get("questao")}
    das_pecas = [a for a in atos.values() if a["ordem"] in peca and a["id"] not in ocultados] + remessas
    ultima = max([a["data"] for a in das_pecas] + [mc["data"] for mc in lista_marcos], default="")
    em_aberto = len(ordem_marcos) + 1
    if ultima and any(a["fase"] == em_aberto for a in das_pecas):
        vistos = {(a["data"], a["texto"]) for a in list(atos.values()) + remessas}
        for f in fatos_datados:
            if f["data"] <= ultima or f["id"] in atos:
                continue
            ato = ato_do_fato(f, em_aberto)
            if (ato["data"], ato["texto"]) not in vistos:
                atos[ato["id"]] = ato
                vistos.add((ato["data"], ato["texto"]))

    # ------------------------------------------------ ajustes de atos
    nomes_das_fases: dict[str, int] = {}
    for c in ajustes:
        a = atos.get(c.get("ato") or "")
        if c.get("ato") and not c.get("questao") and a is None:
            avisos.append(f"correção: ato {c['ato']} inexistente")
            continue
        if a is not None and not c.get("questao"):
            if c.get("ocultar") or c.get("texto"):
                aplicada(c)
            if c.get("ocultar"):
                atos.pop(a["id"])
            if c.get("texto"):
                a["texto"] = c["texto"]
            if c.get("fase"):
                a["_fase_nome"] = c
        if c.get("campo") in ("titulo", "pergunta", "resposta") and "valor" in c:
            pagina[c["campo"]] = c["valor"]
            aplicada(c)
        if c.get("marco") and not c.get("ocultar"):
            alvo = next((mc for mc in lista_marcos if mc["id"] == c["marco"]), None)
            if alvo is None:
                avisos.append(f"correção: marco {c['marco']} inexistente")
            else:
                if c.get("texto") or "pedidos" in c:
                    aplicada(c)
                if c.get("texto"):
                    alvo["titulo"] = f"{TITULO_DO_TIPO[marcos[alvo['ordem']]['tipo']]}: {c['texto']}"
                if "pedidos" in c:
                    alvo["pedidos"] = c["pedidos"]

    # ------------------------------------------------ fases
    fases = []
    total = len(ordem_marcos)
    vistos_tipos: dict[str, int] = {}
    apelacao = bool(re.search(r"apela", pagina["ficha"]["classe"], re.I))
    for n in range(0, total + 2):
        if n == 0:
            nome = "Antes da ação"
        elif n <= total:
            nome = f"Até {ARTIGO[marcos[ordem_marcos[n - 1]]['tipo']]}" if total else "Em andamento"
        else:
            nome = "Em aberto" if total else "Em andamento"
            if apelacao:
                nome = "No tribunal · " + nome
        if 0 < n <= total:
            tipo = marcos[ordem_marcos[n - 1]]["tipo"]
            vistos_tipos[tipo] = vistos_tipos.get(tipo, 0) + 1
            texto_marco = _plano(marcos[ordem_marcos[n - 1]]["texto"])
            if apelacao:
                recursal = tipo == "liminar" and (vistos_tipos.get("sentença") or "recursal" in texto_marco or "agravo" in texto_marco)
                origem = tipo in ("liminar", "sentença") and not vistos_tipos.get("acórdão") and not recursal
                nome = ("Na origem · " if origem else "No tribunal · ") + ("Até a tutela recursal" if recursal else "Até a tutela na origem" if tipo == "liminar" else nome)
            elif tipo == "liminar" and vistos_tipos.get("sentença"):
                nome = "Após a sentença · tutela"
            elif tipo == "outra" and "efeito suspensivo" in texto_marco:
                nome = "Até o efeito suspensivo"
            if nome in nomes_das_fases:
                # O segundo marco do mesmo tipo recebe o nome do que decidiu, não um número.
                nome = ("Até o julgamento dos embargos" if tipo == "acórdão" and "embargos" in texto_marco else
                        "Até os embargos à sentença" if tipo == "sentença" and "embargos" in texto_marco else
                        "Até a sentença na execução" if tipo == "sentença" and re.search(r"execu|cumprimento", texto_marco) else
                        "Até a nova sentença" if tipo == "sentença" else
                        "Até a tutela recursal" if tipo == "liminar" and "recursal" in texto_marco else
                        "Até o julgamento do agravo" if re.search(r"\bagravo\b", texto_marco) else
                        "Até a nova " + nome.split("Até a ", 1)[1] if nome.startswith("Até a ") else
                        f"{nome} ({vistos_tipos[tipo]})")
        if nome in nomes_das_fases:
            nome = f"{nome} ({n})"
        nomes_das_fases[nome] = n
        fases.append({"id": f"F{n}", "n": n, "nome": nome, "aberto": n > total and total > 0})
    # Acórdão, embargos e admissibilidade pertencem à mesma fase recursal.
    remap, compactas = {}, []
    anterior_estagio = None
    for f in fases:
        n = f["n"]
        tipo = marcos[ordem_marcos[n - 1]]["tipo"] if 0 < n <= total else None
        estagio = "recursal" if tipo == "acórdão" or (tipo == "terminativa" and anterior_estagio == "recursal") else None
        if estagio and estagio == anterior_estagio and not any(
                a["fase"] == n for a in atos.values()):
            remap[n] = compactas[-1]["n"]
        else:
            remap[n] = n
            compactas.append(f)
        anterior_estagio = estagio
    fases = compactas
    nomes_das_fases = {nome: remap[n] for nome, n in nomes_das_fases.items()}
    for evento in list(atos.values()) + lista_marcos:
        evento["fase"] = remap[evento["fase"]]
    for a in atos.values():
        if "_fase_nome" in a:
            ajuste = a.pop("_fase_nome")
            nome = ajuste["fase"]
            if nome in nomes_das_fases:
                a["fase"] = nomes_das_fases[nome]
                aplicada(ajuste)
            else:
                avisos.append(f"correção: fase \"{nome}\" inexistente")
    lista_atos = sorted(atos.values(), key=lambda a: (a["fase"], a["data"], a["ordem"]))
    lista_atos += [dict(r, fase=remap[r['fase']]) for r in remessas]
    # A fase em aberto só aparece se já tiver atos.
    usadas = {a["fase"] for a in lista_atos} | {mc["fase"] for mc in lista_marcos}
    lista_atos.sort(key=lambda a: (a['fase'], a['data'], a['ordem']))
    for f in fases:
        datas = [a["data"] for a in lista_atos if a["fase"] == f["n"]] + [mc["data"] for mc in lista_marcos if mc["fase"] == f["n"]]
        f["periodo"] = periodo(datas)
    pagina["fases"] = [{k: v for k, v in f.items() if k != "n"} | {"id": f"F{f['n']}"} for f in fases if f["n"] in usadas]
    for a in lista_atos:
        a["fase"] = f"F{a['fase']}"
    for mc in lista_marcos:
        mc["fase"] = f"F{mc['fase']}"
    # Julgamento de tribunal superior posterior a tudo o que a resposta cita entra nela: a resposta vale até a última decisão.
    citadas = [bloco[i]["peca"] for i in pagina["resposta_fonte"] if i in bloco]
    if lista_marcos and citadas:
        ultimo = lista_marcos[-1]
        texto_ultimo = marcos[ultimo["ordem"]]["texto"]
        corte = _corte_da_peca(" ".join(b["texto"] for b in base["blocos"] if julgamento.get(b["peca"], b["peca"]) == ultimo["ordem"]))
        if (corte and chave_tempo(ultimo["ordem"]) > max(chave_tempo(o) for o in citadas) and RECURSO_JULGADO.search(texto_ultimo)
                and corte.split()[-1] not in pagina["resposta"]):
            pagina["resposta"] = (pagina["resposta"].rstrip(".") + f". {corte} {terceira_pessoa(texto_ultimo).rstrip('.')}"
                                  f" em {data_curta(ultimo['data'])}.")
            pagina["resposta_fonte"] = list(dict.fromkeys(pagina["resposta_fonte"] + ultimo["fonte"]))
    transito = next((b for b in reversed(base["blocos"]) if pecas_transito(base, b)), None)
    if transito and any(m["tipo"] in ("sentença", "acórdão") and chave_tempo(o) > chave_tempo(transito["peca"])
                        for o, m in marcos.items()):
        transito = None
    if transito:
        pagina["situacao"] = "Transitado em julgado"
        pagina["resposta_fonte"] = list(dict.fromkeys(pagina["resposta_fonte"] + [transito["id"]]))
        if not re.search(r"tr[aâ]nsit", pagina["resposta"], re.I):   # a redação pode já tê-lo dito
            pagina["resposta"] = pagina["resposta"].rstrip(".") + ". Trânsito em julgado certificado."
        # Com trânsito, o pedido extinto ou negado teve resposta: não. A perda de objeto não responde à pergunta.
        if (pagina["resposta"].startswith("Ainda sem resposta.") and re.search(r"extin|decad|indefer|deneg|negou|improced", pagina["resposta"], re.I)
                and not re.search(r"perd\w+ (?:d?o )?objeto|prejudicad", pagina["resposta"], re.I)):
            pagina["resposta"] = "Até agora, não." + pagina["resposta"][len("Ainda sem resposta."):]
        for a in lista_atos:
            for q in a["questoes"]:
                if q["juizo"] == "Pendente":
                    q["juizo"], q["fonte_juizo"] = "Encerrado", [transito["id"]]
        for fase in pagina["fases"]:
            if fase.get("aberto"):
                fase["nome"], fase["aberto"] = "Encerrado", False
    # O cartão do juízo identifica a origem, mesmo com capa recursal.
    origem = next((e['nome'] for e in m['elenco'] if e.get('polo') == 'juízo' and re.search(r'vara', e['nome'], re.I)), None)
    if not origem:
        origem = next((match[0].strip() for b in base['blocos'] if peca[b['peca']]['tipo'] == 'sentenca'
                       for match in [re.search(r'\d+[ªa]\s+Vara Federal[^\n]{0,65}', b['texto'], re.I)] if match), None)
    if origem:
        origem = re.split(r'\bN(?:[º°]|o\.)|[([{]|\b(?:senten[çc]a|decis[ãa]o|despacho|processo|classe|polo|assunto|'
                          r'autora?|r[ée]u?|requerente|requerid[oa]|advogad[oa]|autos|impetrante|impetrado|'
                          r'exequente|executado|apelante|apelado|agravante|agravado|recorrente|recorrido)\b',
                          origem, 1, flags=re.I)[0]
        origem = re.sub(r'[\W_]+$', '', origem)
    if origem:
        pagina['juizo'] = origem
    pagina["atos"] = lista_atos
    pagina["marcos"] = lista_marcos

    # ------------------------------------------------ páginas 2 e 3: a rede do caso e quem é quem
    def dono_da_peca(ordem: int, candidatos: list[dict]) -> str | None:
        return autoria.autor_da_peca([b["texto"] for b in base["blocos"] if b["peca"] == ordem], candidatos)

    ctx = {"nomes": nomes, "autores": autores, "questoes": {q["id"]: q for a in lista_atos for q in a["questoes"]},
           "lado_de": {e.get("nome_curto"): LADO_DO_ELENCO.get(e.get("polo"), "outro") for e in m["elenco"]},
           "lado_bloco": {i: lado_peca[b["peca"]] for i, b in bloco.items()},
           "partes": partes,
           "limpar": _sem_segundo, "verbo_de_ato": VERBO_DE_ATO, "data_curta": data_curta, "plano": _plano,
           "parte_da_peca": dono_da_peca, "rotulo_tipo": P.ROTULO_TIPO, "andamento": P.ANDAMENTO,
           "marcos": lista_marcos, "orgao": pagina.get("juizo", ""),
           # Na fase de execução, o papel da parte é o da ação, não o da capa.
           "papel_de": {e.get("nome_curto"): papel_na_capa(e, lado) for lado in ("autor", "reu") for e in partes[lado]}
                       if fase_de_execucao else {}}
    pagina["rede"] = rede_do_caso.montar(base, ctx)
    pagina["quem"] = quem_e_quem.montar(base, ctx)

    # ------------------------------------------------ fontes
    ids = set(pagina["resposta_fonte"]) | rede_do_caso.fontes_usadas(pagina["rede"]) | quem_e_quem.fontes_usadas(pagina["quem"])
    for a in lista_atos:
        ids.update(a["fonte"])
        for q in a["questoes"]:
            for campo in ("fonte", "fonte_autor", "fonte_reu", "fonte_juizo"):
                ids.update(q[campo])
    for mc in lista_marcos:
        ids.update(mc["fonte"])
    pagina["fontes"] = {i: {"peca": bloco[i]["peca"], "pagina": bloco[i]["pagina"],
                            "tipo": P.ROTULO_TIPO[peca[bloco[i]["peca"]]["tipo"]], "texto": bloco[i]["texto"]}
                        for i in sorted(ids) if i in bloco and i not in imagens}
    pagina["fontes"].update(imagens)
    indice = identificar_avisos(m, base["pecas"])

    def legivel(match):
        ident = match.group()
        ref = indice.get(ident)
        return f"{ref['apelido']} ({ident[:ident.index('_') + 9]}) — {ref['resumo']}" if ref else ident

    pagina["avisos"] = [re.sub(r"\b[A-Z]+_[a-f0-9]{64}\b", legivel, aviso) for aviso in avisos]
    return pagina


CONFIRMAR_TUTELA = re.compile(r"\s*(?:,\s*|\be\s+)?confirm\w*\s+(?:a\s+|as\s+)?(?:tutelas?|liminar(?:es)?)\b[^,;.]*", re.I)
OPINIAO = re.compile(r"\bopin\w*\s+(?:pel[oa]s?|no sentido d[aoe])\s+(provimento|desprovimento|improvimento|proced[êe]ncia|"
                     r"improced[êe]ncia|concess[ãa]o|denega[çc][ãa]o|deferimento|indeferimento|reforma|manuten[çc][ãa]o)"
                     r"\s+(?:d[aoe]s?\s+)?(?:r\.\s*)?(\w+)", re.I)
RECURSO_JULGADO = re.compile(r"conhe[cç]|provimento|admit|agravo|recurso|embargos", re.I)
PRIMEIRA_PESSOA = {"conheço": "conheceu", "admito": "admitiu", "nego": "negou", "dou": "deu", "rejeito": "rejeitou",
                   "acolho": "acolheu", "julgo": "julgou", "defiro": "deferiu", "indefiro": "indeferiu",
                   "homologo": "homologou", "determino": "determinou", "mantenho": "manteve", "declaro": "declarou",
                   "extingo": "extinguiu", "denego": "denegou", "concedo": "concedeu", "reconheço": "reconheceu",
                   "anulo": "anulou"}
CARGO = re.compile(r"\b(Diretora?(?:-Presidente)?|Ministr[oa]|Desembargador(?:a)?|Ju[ií]za?|Relator(?:a)?|Procurador(?:a)?|"
                   r"Secret[áa]ri[oa]|Gerente|Presidente)\s+((?:[A-ZÀ-Ý][a-zà-ÿ]+\s+){1,3}[A-ZÀ-Ý][a-zà-ÿ]+)")
CARGO_ANTES = re.compile(r"\b(?:diretora?|ministr[oa]|desembargador|ju[ií]za?|relator|procurador|secret[áa]ri|gerente|presidente)\w*\s*$", re.I)


def com_cargo(texto: str, fontes: list[str]) -> str:
    """Pessoa citada sem cargo no texto ganha o cargo que a fonte lhe dá: "Diretor Fernando Mendes" → "O diretor Fernando Mendes"."""
    for t in fontes:
        for m in CARGO.finditer(t):
            palavras = m[2].split()
            for n in range(len(palavras), 1, -1):
                achado = re.search(r"\b" + re.escape(" ".join(palavras[:n])) + r"\b", texto)
                if not achado:
                    continue
                antes = texto[:achado.start()]
                if re.search(CARGO_ANTES, antes):
                    return texto
                cargo = m[1].lower()
                artigo = "A" if cargo.endswith("a") else "O"
                return antes + f"{artigo if not antes else artigo.lower()} {cargo} " + texto[achado.start():]
    return texto


def terceira_pessoa(texto: str) -> str:
    """"não conheço do agravo" → "não conheceu do agravo": o comando do juiz contado por quem descreve."""
    return re.sub(r"\b(" + "|".join(PRIMEIRA_PESSOA) + r")\b", lambda m: PRIMEIRA_PESSOA[m[1].lower()], texto, flags=re.I)


def _corte_da_peca(texto: str) -> str:
    """Tribunal superior que assina a decisão; vazio nas demais instâncias."""
    if re.search(r"Superior Tribunal de Justi[cç]a|e-STJ", texto, re.I):
        return "O STJ"
    if re.search(r"Supremo Tribunal Federal|e-STF", texto, re.I):
        return "O STF"
    return ""


def pecas_transito(base, b):
    p = next(p for p in base["pecas"] if p["ordem"] == b["peca"])
    return ((p["tipo"] == "certidao_ou_ato_de_secretaria" or p.get("tipo_na_capa") == "Informação") and
            re.search(r"(?:transitou em julgado|trânsito em julgado (?:em|no dia))", b["texto"], re.I))


def montar(base: dict, ajustes: list[dict] | None = None, aplicadas=None) -> dict:
    if "identidades" not in base:
        return _montar(base, ajustes, aplicadas)
    pagina = _montar(base, ids_estaveis.ajustes_posicionais(ajustes or [], base), aplicadas)
    ids_estaveis.estabilizar_pagina(pagina, base)
    return pagina
