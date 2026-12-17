"""Nomes reconhecíveis para exibição, preservando as chaves internas do elenco."""
import re
from autoria import eh_parte, plano

FORMA = re.compile(r"[\s,.-]+(?:LTDA|S/?A|ME|EPP|EIRELI|S\.A)\.?$", re.I)
FRACOS = {"verde", "art", "botica", "estado", "manipulacao", "formula", "farmacia", "fazenda"}
GENERICAS = {"de", "do", "da", "dos", "das", "e", "farmacia", "laboratorio", "manipulacao", "comercio", "industria", "fazenda"}


def sem_forma(nome):
    while FORMA.search(nome):
        nome = FORMA.sub('', nome).strip()
    return nome


CARGO = re.compile(r'^(?:DIRETOR[A]?|PRESIDENTE|CHEFE|SECRET[AÁ]RIO|SUPERINTENDENTE|COORDENADOR[A]?|GERENTE)\b', re.I)


def autoridade(nome, elenco):
    """Autoridade designada pelo cargo: "Presidente da Autarquia Beta", com a sigla do órgão que o elenco ou o nome trazem."""
    cargo = 'Presidente' if re.search(r'\bPRESIDENTE\b', nome, re.I) else CARGO.match(nome).group().capitalize()
    orgaos = [x for x in elenco or [] if x.get('tipo') != 'pessoa' and x.get('nome_curto') and x is not None]
    orgao = next((x['nome_curto'] for x in orgaos if re.fullmatch(r'[A-Z]{3,}', x['nome_curto'])
                  and re.search(rf'\b{x["nome_curto"]}\b', nome)), None)
    if not orgao:
        sigla = re.search(r'\(([A-Z]{3,})\)|-\s*([A-Z]{3,})\s*$', nome)
        orgao = next((g for g in sigla.groups() if g), None) if sigla else None
    if not orgao:
        alvo = plano(nome)
        orgao = next((x['nome_curto'] for x in orgaos
                      if len(plano(sem_forma(re.sub(r'\s*-\s*[A-Z]{3,}$', '', x['nome'])))) > 10
                      and plano(sem_forma(re.sub(r'\s*-\s*[A-Z]{3,}$', '', x['nome']))) in alvo), None)
    return f'{cargo} da {orgao}' if orgao else None


def abreviar(e, elenco=None):
    curto, nome = sem_forma(e.get('nome_curto', '')), sem_forma(e['nome'])
    if CARGO.match(nome) and nome.split()[0].isupper():
        chefe = autoridade(nome, elenco)
        if chefe:
            return chefe
    if re.fullmatch(r'[A-ZÀ-Ý]{2,}[a-zà-ÿ]?[A-ZÀ-Ý]+', curto):
        return curto
    letras = re.sub(r'\W', '', curto)
    if 0 < len(letras) <= 2 and curto.upper() == curto and re.sub(r'\W', '', plano(nome)).startswith(plano(letras)) \
            and not re.match(r'[A-Z]\.\s*[A-Z]\.', nome):
        # Sigla curta da razão social ("LL", "I & Z") fica como está, seguida da palavra que a distingue.
        resto = re.sub(r'^\W*' + r'\W*'.join(map(re.escape, letras)) + r'\b', '', nome, flags=re.I).split()
        seguinte = resto[0].strip('.,') if resto else ''
        complemento = seguinte.title()
        return f'{curto} {complemento}'.strip()
    curto = re.sub(r'(?<=[a-zà-ÿ])(?=[A-ZÀ-Ý])', ' ', curto)
    curto = re.sub(r'(?<=[A-ZÀ-Ý])(?=[A-ZÀ-Ý][a-zà-ÿ])', ' ', curto)
    curto = re.sub(r'(?<=\.)(?=[A-Za-zÀ-ÿ])', ' ', curto)
    if e.get('tipo') == 'pessoa':
        palavras = nome.split()
        return ' '.join([palavras[0], palavras[-1]]) if len(palavras) > 1 else nome
    if plano(curto) == 'uniao':
        return 'União'
    if plano(curto) not in FRACOS and len(re.sub(r'\W', '', curto)) > 2:
        return re.sub(r'(?<=[a-zà-ÿ])(?=[A-ZÀ-Ý])', ' ', curto)
    while FORMA.search(nome):
        nome = FORMA.sub('', nome).strip()
    if plano(nome).startswith('estado '):
        return nome.title().replace(' Do ', ' do ').replace(' De ', ' de ')
    palavras = nome.split()
    distintivas = [w for w in palavras if plano(w.strip('.')) not in GENERICAS]
    if len(re.sub(r'\W', '', curto)) <= 2:
        return ' '.join(palavras[:2]).title()
    return ' '.join(distintivas[:(1 if plano(curto) == 'fazenda' else 2)] or palavras[:3]).title()


def ajustes(elenco):
    return [{'parte': e['nome_curto'], 'curto': abreviar(e, elenco)} for e in elenco
            if e.get('nome_curto') and eh_parte(e)]


def aliases(elenco):
    """Prefixo distintivo só resolve quando identifica uma única parte."""
    candidatos = {}
    for e in elenco:
        if not eh_parte(e):
            continue
        chave = e.get('nome_curto') or e['nome']
        primeiro = re.sub(r'(?<=[a-zà-ÿ])(?=[A-ZÀ-Ý])', ' ', chave).split()[0]
        # A redação também abrevia pela primeira palavra da razão social ("Irmaos", de IRMAOS TEIXEIRA).
        razao = (sem_forma(e['nome']).split() or [''])[0].strip('.,')
        razao = razao.capitalize() if razao.isupper() else razao
        variantes = {abreviar(e)} if e.get("tipo") == "pessoa" else {primeiro, abreviar(e)}
        if len(razao) >= 4 and e.get("tipo") != "pessoa":
            variantes.add(razao)
        for alias in variantes:
            if len(alias) >= 3:
                candidatos.setdefault(alias, set()).add(chave)
    return {a: next(iter(c)) for a, c in candidatos.items() if len(c) == 1}


PAPEIS = {
    "autor": re.compile(r"^(?:parte )?(?:autora?(?!\s+(?:de|da|do)\s+(?!a[cç]ao\b|processo\b|demanda\b))|impetrante|requerente|recorrente|apelante|agravante|embargante|exequente|polo ativo)s?\b"),
    "reu": re.compile(r"^(?:parte )?(?:reu?|requerid[oa]|impetrad[oa]|autoridade coatora|recorrid[oa]|apelad[oa]|agravad[oa]|embargad[oa]|executad[oa]|polo passivo)s?\b"),
}


def lado_do_papel(papel):
    return next((lado for lado, padrao in PAPEIS.items() if padrao.match(plano(papel).strip())), None)


def partes_confirmadas(base, papeis, blocos, lado_peca):
    """Uma menção no relato ou o polo sugerido pelo modelo não comprovam autoria."""
    from autoria import autoria_explicita
    mapa = base["mapa"]
    candidatos = [e for e in mapa["elenco"] if eh_parte(e) or lado_do_papel(e.get("papel", ""))]
    proprios = {}
    textos = {}
    for b in base["blocos"]:
        textos.setdefault(b["peca"], []).append(b["texto"])
    for p in base["pecas"]:
        lado = lado_peca[p["ordem"]]
        if p["tratamento"] == "argumento" and lado in PAPEIS:
            autor = autoria_explicita(textos.get(p["ordem"], []), candidatos)
            if autor:
                proprios.setdefault(autor, lado)
    for pedido in mapa.get("pedidos", []):
        lados = {lado_peca[blocos[i]["peca"]] for i in pedido.get("blocos", []) if i in blocos} & PAPEIS.keys()
        for nome in re.split(r",\s*", pedido.get("quem_pede") or ""):
            if nome:
                proprios.setdefault(nome, next(iter(lados)) if len(lados) == 1 else None)

    def normal(nome):
        return re.sub(r"\W+", "", plano(sem_forma(re.sub(r"\s*[-–]\s*[A-Z]{2,}$", "", nome, flags=re.I))))

    capa = {normal(nome): lado_do_papel(papel) for nome, papel in papeis if lado_do_papel(papel)}
    for linha in (base.get("capa_origem") or base.get("capa", "")).splitlines():
        if re.match(r"^\s*Documentos\b", linha, re.I):
            break
        m = re.match(r"\s*Polo (ativo|passivo)\s*:\s*(.+)", linha, re.I)
        if m:
            nomes = re.split(r"Representantes polo", m[2], flags=re.I)[0]
            for nome in re.split(r";|\s{3,}", nomes):
                if nome.strip():
                    capa[normal(nome)] = "autor" if m[1].lower() == "ativo" else "reu"
    partes = {"autor": [], "reu": []}
    for e in candidatos:
        curto = e["nome_curto"]
        papel = lado_do_papel(e.get("papel", ""))
        na_capa = capa.get(normal(e["nome"])) or capa.get(normal(curto))
        if not (papel or na_capa or curto in proprios):
            continue
        # Em recurso, mantenha os polos da ação originária.
        lado = {"ativo": "autor", "passivo": "reu"}.get(e.get("polo")) or proprios.get(curto) or papel or na_capa
        if lado:
            partes[lado].append(e)
    return partes
