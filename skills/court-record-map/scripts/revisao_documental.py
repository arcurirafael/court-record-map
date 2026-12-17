"""Reconciliação documental para a página, preservando questões e rótulos coletados."""
import re
from autoria import plano


def dispositivo(blocos, tipo):
    padrao = (r'\b(?:denego|denegando|concedo|julgo|extingo|indefiro a (?:petição )?inicial)\b[^.;]*'
              if tipo == 'sentença' else
              r'\b(?:dar|negar|deu|negou|dou|nego)\s+(?:parcial\s+)?provimento\b[^.;]*')
    achados = [(b, m) for b in blocos if not b.get('titulo')
               for m in re.finditer(padrao, b['texto'], re.I)]
    if not achados:
        return None
    # O dispositivo fica depois do relatório, fundamentos e citações.
    b, m = next(((b, m) for b, m in reversed(achados) if not re.search(r'prejudic|tutela|liminar', m.group(), re.I)), achados[-1])
    return ' '.join(m.group().split()[:24]).lower(), [b['id']]


def preparar(base):
    from cli import corrigir_classificacao
    corrigir_classificacao(base)
    reconciliar_decisoes(base)
    return base


def normalizar_posicoes(base, mapa):
    """Preserva as teses e sinaliza para conferência as fontes do polo oposto."""
    pecas = {p['ordem']: p for p in base['pecas']}
    blocos = {b['id']: b for b in base['blocos']}
    for q in mapa.get('questoes', []):
        for lado, oposto in (('autor', 'Polo passivo'), ('reu', 'Polo ativo')):
            pos = q.get(lado)
            if not pos or not pos.get('blocos'):
                continue
            pos['de_outro_polo'] = [i for i in pos['blocos'] if i in blocos
                                    and pecas[blocos[i]['peca']].get('polo') == oposto]
    return mapa


def comando_do_ato(blocos):
    """Extrai comando próprio com fonte; inspeção administrativa não é decisão do caso."""
    texto = ' '.join(b['texto'] for b in blocos)
    if re.search(r'vistos em inspe[cç][aã]o', texto, re.I):
        return None
    # Primeiro o conteúdo decisório; depois os comandos de andamento.
    padroes = [
        r'\b(?:firmo|convalido|determino|declino|defiro|indefiro|postergo|difiro|reservo-me|apreciarei|examinarei|'
        r'analisarei|faculto|concedo (?:o )?prazo)\b[^.;]*',
        r'\b(?:redistribua[m]?|remeta[m]?|intime[m]?|notifique[m]?|cite[m]?|manifeste[m]?|manieste)-se\b[^.;]*',
    ]
    for n, padrao in enumerate(padroes):
        # Do fim para o começo; a fórmula de fecho ("Intimem-se.") não é o comando do ato.
        for b in reversed(blocos):
            if b.get('titulo'):
                continue
            m = re.search(padrao, b['texto'], re.I)
            if m and n and so_fecho(m.group()):
                continue
            if m:
                # Do primeiro comando da frase ao ponto final, sem a introdução nem cortes em abreviaturas.
                frase = frase_em(b['texto'], m.start())
                primeiro = min((x.start() for p in padroes for x in re.finditer(p, frase, re.I)), default=0)
                frase = frase[primeiro:]
                frase = frase.strip().rstrip('.;')
                inicio = frase[:1] if frase[1:2].isupper() else frase[:1].lower()   # "DECLINO" fica como está
                return 'O juízo: ' + limitar(inicio + frase[1:], 151), [b['id']]
    return None


FECHO = re.compile(r'^(?:(?i:(?:intime[m]?|publique[m]?|cumpra[m]?|registre[m]?|notifique[m]?|cite[m]?)-se)[\s.,;]*|'
                   r'(?i:e|p\.?\s*r\.?\s*i\.?)[\s.,;]+|[A-ZÀ-Ý][a-zà-ÿA-ZÀ-Ý]+(?:[/-][A-Z]{2})?\s*,\s*|'
                   r'\(?\s*(?i:assinado|datado)[^)]*\)?[\s.,;]*|(?i:na )?(?i:data da assinatura)[\s.,;\w]*)+$')


def so_fecho(texto):
    """Comando que só cumpre a fórmula de fecho ("Intime-se. Brasília/DF, (assinado digitalmente)"), sem objeto."""
    return bool(FECHO.match(' '.join(texto.split())))


# ---------------------------------------------------------------- frases e apoio literal

# Ponto que não fecha frase: abreviaturas jurídicas e números ("art. 22", "n. 5", "fls. 3").
ABREVIATURA = re.compile(r'(?:\b(?:arts?|n|nº|n°|inc|incs|fls?|p|pp|al|par|cf|v|ex|res|min|des|rel|dr|dra|sr|sra|ltda|s\.a))\.$', re.I)


def frases(texto):
    """Frases do texto, sem partir em abreviaturas ou números com ponto."""
    saida, inicio = [], 0
    for m in re.finditer(r'[.;](?=\s|$)', texto):
        if m.group() == '.' and ABREVIATURA.search(texto[max(0, m.start() - 6):m.end()]):
            continue
        saida.append((inicio, m.end()))
        inicio = m.end()
    if inicio < len(texto):
        saida.append((inicio, len(texto)))
    return [(a + len(texto[a:b]) - len(texto[a:b].lstrip()), b) for a, b in saida if texto[a:b].strip()]


def frase_em(texto, posicao):
    """Frase inteira que contém a posição."""
    return next((texto[a:b].strip() for a, b in frases(texto) if a <= posicao < b), texto.strip())


def clausula(texto, posicao):
    """Da posição até a primeira vírgula ou o fim da frase: o comando sem a fundamentação."""
    fim = next((b for a, b in frases(texto) if a <= posicao < b), len(texto))
    trecho = texto[posicao:fim]
    corte = trecho.find(',')
    return (trecho[:corte] if corte >= 0 else trecho).strip().rstrip('.;')


def limitar(texto, maximo=160):
    texto = ' '.join(texto.split())
    return texto if len(texto) <= maximo else texto[:maximo - 2].rsplit(' ', 1)[0] + '…'


PALAVRAS_VAZIAS = set('para como pela pelo sobre contra parte este esta esse essa pedido pede requer juizo tribunal '
                      'sentenca acordao decisao final autora autor reu reus recurso pelas pelos todas todos seus suas '
                      'cujo cuja entre desde'.split())
NUCLEOS = [(r'tutela de evid[eê]ncia', r'tutela.{0,30}evid[eê]ncia|art\.?\s*311'),
           (r'tutela de urg[eê]ncia', r'tutela.{0,30}urg[eê]ncia|liminar|art\.?\s*300'),
           (r'suspend', r'suspend|suspens|liminar'),
           (r'liminar', r'liminar|tutela')]


def termos(texto):
    return {t[:6] for t in re.findall(r'[a-z]{4,}', plano(texto)) if t not in PALAVRAS_VAZIAS}


def apoiado(conteudo, texto, minimo=.5):
    """O conteúdo exibido como pedido de uma peça precisa estar nela: núcleo e maioria dos termos."""
    texto = re.sub(r'Este documento foi gerado[^\n]{0,120}?\d{2}:\d{2}(?::\d{2})?', ' ', texto, flags=re.I)
    if any(re.search(a, conteudo, re.I) and not re.search(b, texto, re.I | re.S) for a, b in NUCLEOS):
        return False
    t = termos(conteudo)
    return bool(t) and len(t & termos(texto)) / len(t) >= minimo


MESES = ('janeiro', 'fevereiro', 'marco', 'abril', 'maio', 'junho', 'julho', 'agosto', 'setembro', 'outubro',
         'novembro', 'dezembro')


def data_da_assinatura(blocos, inicio):
    """Data em que a decisão foi assinada, no fecho que segue o comando ("Brasília, 28 de fevereiro de 2026",
    "Assinado em: 28/02/2026"). Serve à decisão juntada depois por outro órgão, como a do STJ."""
    for b in blocos[inicio:inicio + 8]:
        t = plano(b['texto'])
        m = re.search(r'^[a-z/ -]{3,40},\s*(\d{1,2}) de ([a-z]+) de (\d{4})\.?$', t.strip())
        if m and m.group(2) in MESES:
            return f"{m.group(3)}-{MESES.index(m.group(2)) + 1:02d}-{int(m.group(1)):02d}"
        m = re.search(r'assinado em:?\s*(\d{2})/(\d{2})/(\d{4})', t)
        if m:
            return f"{m.group(3)}-{m.group(2)}-{m.group(1)}"
    return None


UNIDADES_TURMA = ('primeira', 'segunda', 'terceira', 'quarta', 'quinta', 'sexta', 'setima', 'oitava', 'nona')
DEZENAS_TURMA = ('decima', 'vigesima', 'trigesima', 'quadragesima', 'quinquagesima', 'sexagesima',
                 'septuagesima', 'octogesima', 'nonagesima')
# Rótulo da ementa ou do relatório seguido do texto deles, e não de outro rótulo ou da própria turma.
FIM_DO_CABECALHO = re.compile(r'\b(?:ementa|relatorio)\b(?!\W*(?:voto|acordao|ementa|relatorio)\b)'
                              r'(?!\W*(?:\d+a\s*|[a-z-]+\s+)turma\b)(?=\W*\w)')
TURMA = re.compile(r'(\d+)a\s*turma\b|\b((?:[a-z]*(?:esima|ecima)[\s-]+)*[a-z]+)\s+turma\b')


DECIDE_A_TURMA = re.compile(r'\bdecidem?\s+a\s+([^.;]{0,40}?\bturma\b)')


def numero_da_turma(texto):
    """Número da primeira turma nomeada no texto plano ("8a turma", "decima primeira turma"), ou None."""
    for turma in TURMA.finditer(texto):
        if turma[1]:
            return turma[1]
        # Consuma o ordinal inteiro para não tomar a unidade de uma dezena desconhecida.
        partes = re.split(r'[\s-]+', turma[2])
        numero = 0
        if partes[0] in DEZENAS_TURMA:
            numero = 10 * (DEZENAS_TURMA.index(partes.pop(0)) + 1)
        if partes:
            if len(partes) != 1 or partes[0] not in UNIDADES_TURMA:
                continue
            numero += UNIDADES_TURMA.index(partes[0]) + 1
        return numero
    return None


def orgao_decisao(base, peca):
    """Órgão do próprio documento ou de outra peça do mesmo acórdão."""
    if peca.get('orgao_decisor'):
        return peca['orgao_decisor']
    textos = {}
    for bloco in base['blocos']:
        textos.setdefault(bloco['peca'], []).append(bloco['texto'])

    def no_documento(doc):
        bs = textos.get(doc['ordem'], [])
        cabeca = ' '.join(bs[:4])
        tribunal = re.search(r'Tribunal Regional Federal da (?:(\d+)[ªa]?|primeira) Regi[ãa]o', cabeca, re.I)
        if not tribunal:
            return None
        nome = 'TRF' + (tribunal.group(1) or '1')
        if 'admissibilidade' in plano(doc.get('nome', '')):
            return nome + ', Vice-Presidência'
        # O cabeçalho termina onde começa o texto da ementa ou do relatório, que pode citar a turma de um precedente.
        cabeca, *resto = FIM_DO_CABECALHO.split(plano(cabeca.replace('ª', 'a')), maxsplit=1)
        numero = numero_da_turma(cabeca)
        # Depois do corte, só a fórmula do próprio julgamento ("Decide a Sexta Turma…") diz a turma.
        for formula in DECIDE_A_TURMA.finditer(' '.join(resto)):
            numero = numero or numero_da_turma(formula[1])
        if numero:
            return f'{nome}, {numero}ª Turma'
        corpo = re.sub(r'd[ée]cima primeira', '11ª', ' '.join(bs[4:]), flags=re.I)
        turma = re.search(r'(\d+)[ªa]\s*Turma', corpo, re.I)
        return f'{nome}, {turma[1]}ª Turma' if turma else nome

    orgao = no_documento(peca)
    if orgao or peca.get('tipo') != 'acordao_deste_processo' or not (peca.get('data') or '').strip():
        return orgao
    # Relatório, ementa e voto pertencem ao mesmo julgamento.
    irmas = [outra for outra in base['pecas'] if outra['ordem'] != peca['ordem']
             and outra.get('tipo') == peca['tipo'] and outra.get('data') == peca.get('data')]
    for outra in irmas:
        if outra.get('orgao_decisor'):
            return outra['orgao_decisor']
    for outra in irmas:
        orgao = no_documento(outra)
        if orgao:
            return orgao
    return None


def reconciliar_decisoes(base):
    """Classifica anexos e reúne apenas cópias da mesma questão, sem inferir o resultado."""
    from ids_estaveis import digest, referencias

    for p in base['pecas']:
        if re.search(r'(?:outros documentos|anexo|c[oó]pia).*ac[oó]rd[aã]o', p.get('nome', ''), re.I):
            p.update(tratamento='prova', tipo='documento_de_prova')

    mapa = base.get('mapa', {})
    vistos, troca = {}, {}
    for q in mapa.get('questoes', []):
        # Sem pretensão, fundamento escrito ou fonte, conserve as identidades distintas.
        if not all(q.get(k) for k in ('pai', 'rotulo', 'texto', 'blocos')):
            continue
        chave = digest({k: v for k, v in q.items() if k not in ('id', 'numero', 'nome_curto')})
        anterior = vistos.setdefault(chave, q['id'])
        if anterior != q['id']:
            troca[q['id']] = anterior
    if troca:
        mapa['questoes'] = [q for q in mapa['questoes'] if q['id'] not in troca]
        mapa.update(referencias(mapa, troca))
    return base
