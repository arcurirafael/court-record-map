"""Identidade persistente do caso; funções locais, determinísticas, sem modelos.

IDs são SHA-256 completos. Ordens e páginas do PDF são coordenadas de exibição.
Aliases são separados por tipo: F1 pode ser um fato e uma fase distintos.
"""
from __future__ import annotations

import copy
import hashlib
import json
import re
import unicodedata
from bisect import bisect_left
from collections import defaultdict
from difflib import SequenceMatcher

VERSAO = 2
PREFIXOS = {'pecas': 'P', 'blocos': 'B', 'questoes': 'Q', 'fatos': 'F', 'pedidos': 'PED',
            'elementos': 'E', 'autoridades': 'AUT', 'elenco': 'PART', 'documentos': 'DOC',
            'pecas_mapa': 'PM', 'valores': 'V', 'decisoes': 'DEC', 'teses': 'T',
            'atos': 'A', 'marcos': 'M', 'fases': 'FASE', 'rede': 'N'}
LISTAS = ('questoes', 'pedidos', 'fatos', 'elementos', 'autoridades', 'elenco',
          'documentos', 'pecas_mapa', 'valores', 'decisoes', 'teses')
REFS = {'id', 'pai', 'bloco', 'blocos', 'blocos_decisao', 'bloco_apoio', 'trecho_resposta',
        'provas', 'questao', 'questoes', 'pretensao', 'pedido', 'fatos', 'item', 'fonte',
        'fontes', 'fonte_autor', 'fonte_reu', 'fonte_juizo', 'resposta_fonte', 'pedidos',
        'pedidos_descartados', 'bloco_questao', 'de_outro_polo', 'apoio', 'de', 'para', 'ato', 'marco'}


def normalizar(texto):
    return re.sub(r'\s+', ' ', unicodedata.normalize('NFKC', str(texto))).strip().casefold()


def digest(*partes):
    return hashlib.sha256(json.dumps(partes, ensure_ascii=False, sort_keys=True,
                                     separators=(',', ':')).encode()).hexdigest()


def id_semantico(tipo, texto, fontes):
    return PREFIXOS.get(tipo, 'N') + '_' + digest(tipo, normalizar(texto), sorted(set(fontes)))


def referencias(obj, mapa, campo=''):
    """Converte referências, inclusive chaves, preservando a prosa e os nomes."""
    if isinstance(obj, str):
        return mapa.get(obj, obj) if campo in REFS else obj
    if isinstance(obj, list):
        return [referencias(x, mapa, campo) for x in obj]
    if isinstance(obj, dict):
        return {(mapa.get(k, k) if campo in REFS else k): referencias(v, mapa, campo if campo in {'bloco_questao', 'pedidos_descartados', 'fontes', 'apoio'} else k)
                for k, v in obj.items()}
    return obj


def _estado(base, anterior=None):
    estado = copy.deepcopy((anterior or {}).get('identidades') or base.get('identidades') or {})
    estado.setdefault('versao', VERSAO)
    estado.setdefault('aliases', {})
    estado.setdefault('registros', {})
    estado.setdefault('ambiguidades', [])
    return estado


REDACAO = {'questoes': 'Q', 'pedidos': 'PED', 'fatos': 'F', 'elementos': 'E'}   # listas com IDs locais em itens.json


def _alias(estado, tipo, antigo, novo, atual=False):
    if antigo and antigo != novo:
        # Um rótulo de uma resposta nova pode ter sido reutilizado pelo modelo.
        # O apelido persistido continua apontando para o alvo da primeira versão,
        # salvo o ID local da última redação, que passa a apontar para o item que o usa.
        apelidos = estado['aliases'].setdefault(tipo, {})
        if atual:
            apelidos[str(antigo)] = novo
        else:
            apelidos.setdefault(str(antigo), novo)


def _lista_aliases(estado, tipo, ident, atual=None):
    """Apelidos do item; o da redação atual vem primeiro e é o exibido nos avisos."""
    todos = sorted(k for k, v in estado['aliases'].get(tipo, {}).items() if v == ident)
    return ([atual] if atual in todos else []) + [k for k in todos if k != atual]


def estabilizar_blocos(base):
    arquivos = {a['arquivo']: a['sha256'] for a in base['execucao']['arquivos']}
    estado = _estado(base)
    pecas = {p['ordem']: p for p in base['pecas']}
    for p in pecas.values():
        chave = ('pje', str(p['id_pje'])) if p.get('id_pje') else ('arquivo', arquivos[p['arquivo']])
        if not p.get('id_pje') and p['pagina_inicial'] != 1:
            chave += (p['pagina_inicial'],)
        novo = 'P_' + digest(*chave)
        _alias(estado, 'pecas', p.get('id') or p.get('id_pje') or f"P{p['ordem']}", novo)
        _alias(estado, 'pecas', f"peça {p['ordem']}", novo)
        p['id'] = novo
    posicoes = defaultdict(int)
    mapa = {}
    for b in base['blocos']:
        p = pecas[b['peca']]
        pagina = b['pagina'] - p['pagina_inicial'] + 1
        texto = normalizar(b['texto'])
        chave = (p['id'], pagina)
        inicio = posicoes[chave]
        posicao = [inicio, inicio + len(texto)]
        posicoes[chave] = posicao[1] + 1
        novo = 'B_' + digest('bloco', p['id'], pagina, posicao, texto)
        mapa[b['id']] = novo
        _alias(estado, 'blocos', b['id'], novo)
        b.update(pagina_pdf=b['pagina'], pagina_peca=pagina, posicao_normalizada=posicao,
                 peca_id=p['id'])
    for imagem in base.get('imagens', []):
        p = pecas[imagem['peca']]
        velho = f"IMG:{imagem['peca']}:{imagem['pagina']}"
        novo = 'IMG_' + digest('imagem', p['id'], imagem['pagina'] - p['pagina_inicial'] + 1)
        mapa[velho] = novo
        _alias(estado, 'imagens', velho, novo)
        imagem['id'] = novo
    convertido = referencias({k: v for k, v in base.items() if k != 'identidades'}, mapa)
    base.clear()
    base.update(convertido, identidades=estado)
    return mapa


def _texto(x):
    return x.get('texto') or x.get('nome') or x.get('palavra') or x.get('titulo') or ''


def _fontes(x):
    ids = list(x.get('blocos') or [])
    if x.get('bloco'):
        ids.append(x['bloco'])
    return sorted(set(ids))


def _marcadores(texto):
    # Mesma fonte não torna equivalentes enunciados com negação, resultado ou data distintos.
    return sorted(re.findall(r'\d+|\b(?:não|nao|nunca|nem|sem|defer\w*|indefer\w*|neg\w*|conced\w*|autor|autora|réu|ré|reu)\b', texto))


def _atribuir(tipo, entradas, estado, redacao=False):
    antigos = copy.deepcopy(estado['registros'].get(tipo, {}))
    atribuicoes, saida = {}, {}
    # Resolva todos antes de gravar: uma entrada ambígua não pode roubar o ID de outra.
    candidatos = {}
    ids_pais = {i[4:] for _, _, fontes in entradas for i in fontes if i.startswith('pai:')}
    for n, (x, texto, fontes) in enumerate(entradas):
        t = normalizar(texto)
        qualificadores = {i for i in fontes if i.startswith(('tipo:', 'polo:', 'pai:', 'fundamento:'))}
        f = set(fontes) - qualificadores
        exato = id_semantico(tipo, texto, fontes)
        if exato in antigos:
            candidatos[n] = [exato]
            continue
        mesmo_id_antigo = id_semantico(tipo, texto, f) if tipo == 'questoes' and qualificadores else None
        possiveis = []
        for ident, r in antigos.items():
            rq = {i for i in r['fontes'] if i.startswith(('tipo:', 'polo:', 'pai:', 'fundamento:'))}
            if qualificadores != rq:
                # Reutilize um ID anterior sem pai apenas para uma correspondência exata e única.
                if (tipo == 'questoes' and qualificadores and not rq and mesmo_id_antigo == ident
                        and ident not in ids_pais):
                    possiveis.append(ident)
                continue
            rf = set(r['fontes']) - rq
            comum = bool(f & rf)
            mesmo_texto = t == r['texto']
            mesma_fonte = bool(f) and f == rf
            similar = SequenceMatcher(None, t, r['texto']).ratio()
            if (mesmo_texto and (comum or (not f and not rf))) or (mesma_fonte and ((similar >= .90 and _marcadores(t) == _marcadores(r['texto'])) or tipo in ('atos', 'marcos', 'fases'))):
                possiveis.append(ident)
        candidatos[n] = possiveis
    frequencia = defaultdict(int)
    for ids in candidatos.values():
        for ident in ids:
            frequencia[ident] += 1
    for n, (x, texto, fontes) in enumerate(entradas):
        calculado = id_semantico(tipo, texto, fontes)
        ids = candidatos[n]
        ident = ids[0] if len(ids) == 1 and frequencia[ids[0]] == 1 else calculado
        # Colisão semântica exata é o mesmo item, não dois IDs arbitrários.
        if len(ids) > 1:
            aviso = {'tipo': tipo, 'hash': calculado, 'candidatos': sorted(ids)}
            if aviso not in estado['ambiguidades']:
                estado['ambiguidades'].append(aviso)
        antigo = x.get('id')
        if tipo == 'elenco':
            _alias(estado, tipo, x.get('nome_curto'), ident)
            _alias(estado, tipo, x.get('nome'), ident)
        if antigo:
            saida[antigo] = ident
            _alias(estado, tipo, antigo, ident, atual=redacao)
        x['id'] = ident
        x['aliases'] = _lista_aliases(estado, tipo, ident, antigo if redacao else None)
        atribuicoes[ident] = {'texto': normalizar(texto), 'fontes': sorted(set(fontes)), 'hash': calculado}
    estado['registros'].setdefault(tipo, {}).update(atribuicoes)
    return saida


def _desambiguar_questoes(entradas):
    """Distingue questões diferentes que compartilham pergunta, pai e blocos citados."""
    contagem = defaultdict(int)
    for _, texto, fontes in entradas:
        contagem[id_semantico('questoes', texto, fontes)] += 1
    saida = []
    vistos = defaultdict(int)
    for x, texto, fontes in entradas:
        if contagem[id_semantico('questoes', texto, fontes)] > 1:
            partes = [
                normalizar(x.get('rotulo') or ''),
                normalizar(x.get('nome_curto') or ''),
                normalizar((x.get('autor') or {}).get('texto') or ''),
                normalizar((x.get('reu') or {}).get('texto') or ''),
                '|'.join(sorted(normalizar(t) for t in (x.get('termos') or []) if t)),
            ]
            assinatura = '|'.join(partes)
            vistos[assinatura] += 1
            if vistos[assinatura] > 1:
                assinatura = f"{assinatura}#{vistos[assinatura]}"
            fontes = fontes + ['fundamento:' + assinatura]
        saida.append((x, texto, fontes))
    return saida


def _entradas(tipo, m, base):
    if tipo == 'teses':
        # O polo distingue posições idênticas no mesmo trecho.
        return [(x, texto, fontes + ['polo:' + l]) for q in m.get('questoes', [])
                for l in ('autor', 'reu') if (x := q.get(l))
                for texto, fontes in [(x['texto'], _fontes(x))]]
    entradas = []
    for x in m.get('pecas' if tipo == 'pecas_mapa' else tipo, []):
        fontes = _fontes(x)
        if tipo in ('documentos', 'pecas_mapa'):
            fontes = [next(p['id'] for p in base['pecas'] if p['ordem'] == x['ordem'])]
        if tipo == 'elenco' and not fontes:
            # Um participante não depende de seu nome curto nem da posição no elenco.
            fontes = [b['id'] for b in base['blocos'] if normalizar(x['nome']) in normalizar(b['texto'])]
        entradas.append((x, _texto(x), fontes))
    return entradas


def _filhos(entradas, pais):
    # O mesmo fundamento pode ser discutido em pretensões diferentes: o pai estável compõe o ID.
    return _desambiguar_questoes([(x, texto, fontes + ['pai:' + pais.get(x['pai'], x['pai'])])
                                  for x, texto, fontes in entradas if x.get('pai')])


def estabilizar_base(base, anterior=None):
    """Migra a leitura e o mapa, reconciliando somente candidatos não ambíguos."""
    if anterior:
        base['identidades'] = _estado(base, anterior)
    estabilizar_blocos(base)
    estado = base['identidades']
    m = base.get('mapa', {})
    geral = {}
    locais = {}
    for tipo in LISTAS:
        entradas = _entradas(tipo, m, base)
        if tipo == 'questoes':
            # Resolva primeiro os pais para que a numeração local não componha o ID.
            pais = _atribuir(tipo, _desambiguar_questoes([e for e in entradas if not e[0].get('pai')]), estado, True)
            geral.update(pais)
            locais.update({v: k for k, v in pais.items()})
            entradas = _filhos(entradas, pais)
        mudancas = _atribuir(tipo, entradas, estado, tipo in REDACAO)
        if tipo not in ('elenco', 'documentos', 'pecas_mapa', 'teses'):
            geral.update(mudancas)
        if tipo in REDACAO:
            locais.update({v: k for k, v in mudancas.items()})
        if tipo == 'questoes':
            # Conferência e lacunas antigas usam a numeração de exibição.
            for q in m.get('questoes', []):
                if q.get('numero'):
                    _alias(estado, 'questoes', q['numero'], q['id'], atual=True)
            numeros = {q['numero']: q['id'] for q in m.get('questoes', []) if q.get('numero')}
            for nome in ('conferir', 'lacunas'):
                for x in m.get(nome, []):
                    x['item'] = numeros.get(x['item'], x['item'])
    # Um apelido reatribuído nesta redação sai da lista do item que o usava antes.
    for tipo in REDACAO:
        for x in m.get(tipo, []):
            if x.get('id'):
                x['aliases'] = _lista_aliases(estado, tipo, x['id'], locais.get(x['id']))
    # A fila de conferência também usava nomes curtos e ordens de peça.
    participantes = {x['nome_curto']: x['id'] for x in m.get('elenco', [])}
    das_pecas = {f"peça {p['ordem']}": p['id'] for p in base['pecas']}
    for nome in ('conferir', 'lacunas'):
        for x in m.get(nome, []):
            x['item'] = participantes.get(x['item'], das_pecas.get(x['item'], x['item']))
    # Autoridades da leitura e do mapa compartilham o ID persistente.
    autoridades = {normalizar(x['nome']): x['id'] for x in m.get('autoridades', [])}
    if autoridades:
        for a in base.get('autoridades', []):
            if normalizar(a['nome']) in autoridades:
                geral[a['id']] = autoridades[normalizar(a['nome'])]
    else:
        geral.update(_atribuir('autoridades', [(a, a['nome'], _fontes(a)) for a in base.get('autoridades', [])], estado))
    dados = referencias({k: v for k, v in base.items() if k != 'identidades'}, geral)
    base.clear()
    base.update(dados, identidades=estado)
    return geral


def aliases(base, *tipos):
    estado = base.get('identidades', {})
    saida = {}
    for tipo in tipos:
        saida.update(estado.get('aliases', {}).get(tipo, {}))
    return saida


class _Referencias:
    """Apelidos exatos e prefixos inequívocos, só na entrada de dados do usuário."""

    def __init__(self, base, *tipos, itens=None):
        self.apelidos = {}
        self.locais = {}
        self.proprios = set()
        ids = set()
        listas = []
        for tipo in tipos:
            origem = base if tipo in ('blocos', 'imagens') else base.get('mapa', {})
            atuais = {item['id'] for item in origem.get(tipo, []) if item.get('id')}
            listas.append((tipo, origem, atuais))
            # Apelido de item que já não existe não vale; sem lista atual, todos valem.
            self.apelidos.update({k: v for k, v in aliases(base, tipo).items() if not atuais or v in atuais})
        for tipo, origem, atuais in listas:
            for item in origem.get(tipo, []):
                if item.get('id'):
                    for apelido in item.get('aliases', []):
                        self.apelidos.setdefault(apelido, item['id'])
            # Apelidos históricos não tornam ambíguo um prefixo único no mapa atual.
            ids.update(atuais or aliases(base, tipo).values())
            # No fechamento, a redação usa IDs locais até a estabilização.
            for item in (itens or {}).get(tipo) or []:
                if isinstance(item, dict) and isinstance(local := item.get('id'), str) and local:
                    # O ID local da redação atual designa o próprio item, mesmo se outro item já usou esse apelido.
                    self.proprios.add(local)
                    if local in self.apelidos:
                        self.locais[self.apelidos[local]] = local
                    elif re.fullmatch(r'[A-Z]+_[0-9a-f]{64}', local):
                        ids.add(local)
        self.ids = sorted(ids)

    def get(self, chave, padrao):
        if chave in self.proprios:
            return chave
        if chave in self.apelidos:
            destino = self.apelidos[chave]
            return self.locais.get(destino, destino)
        if chave in self.locais:
            return self.locais[chave]
        if not isinstance(chave, str) or not re.fullmatch(r'[A-Z]+_[0-9a-f]{1,63}', chave):
            return padrao
        i = bisect_left(self.ids, chave)
        if i == len(self.ids) or not self.ids[i].startswith(chave):
            return padrao
        if self.ids[i] != chave and i + 1 < len(self.ids) and self.ids[i + 1].startswith(chave):
            raise ValueError(f"Prefixo ambíguo: {chave}. Use mais caracteres do identificador.")
        return self.locais.get(self.ids[i], self.ids[i])


def converter_itens(itens, base):
    refs = _Referencias(base, 'blocos', 'imagens', 'questoes', 'pedidos', 'atos', 'marcos', itens=itens)
    return referencias(itens, refs)


def converter_correcoes(correcoes, base):
    gerais = _Referencias(base, *LISTAS, 'blocos', 'imagens')
    questoes = _Referencias(base, 'questoes')
    atos = _Referencias(base, 'atos', 'fatos')
    marcos = _Referencias(base, 'marcos')
    saida = copy.deepcopy(correcoes)
    for c in saida:
        for campo, refs in (('id', gerais), ('questao', questoes), ('ato', atos), ('marco', marcos)):
            if campo in c:
                c[campo] = refs.get(c[campo], c[campo])
        if 'valor' in c and c.get('campo') in REFS:
            refs = questoes if c['campo'] in ('pretensao', 'questao', 'pai') else gerais
            c['valor'] = referencias(c['valor'], refs, c['campo'])
        if 'pedidos' in c:
            c['pedidos'] = referencias(c['pedidos'], gerais, 'pedidos')
    return saida


def ajustes_posicionais(ajustes, base):
    """A cronologia calcula posições internamente; converta seus ajustes por peça estável."""
    saida = converter_correcoes(ajustes, base)
    pecas = {p['id']: p['ordem'] for p in base['pecas']}
    estado = base.get('identidades', {})
    for c in saida:
        for campo, tipo, prefixo in (('ato', 'atos', 'A'), ('marco', 'marcos', 'M')):
            r = estado.get('registros', {}).get(tipo, {}).get(c.get(campo))
            if r and r.get('peca') in pecas:
                c[campo] = prefixo + str(pecas[r['peca']])
    return saida


def estabilizar_pagina(pagina, base):
    estado = base['identidades']
    pecas = {p['ordem']: p['id'] for p in base['pecas']}
    geral = {}
    for tipo in ('atos', 'marcos'):
        entradas = []
        for x in pagina.get(tipo, []):
            fonte = [pecas[x['ordem']]] if x['ordem'] in pecas else list(x.get('fonte') or [])
            entradas.append((x, _texto(x), fonte))
        geral.update(_atribuir(tipo, entradas, estado))
        for x in pagina.get(tipo, []):
            if x['ordem'] in pecas:
                estado['registros'][tipo][x['id']]['peca'] = pecas[x['ordem']]
    for f in pagina.get('fases', []):
        marcos = [x for x in pagina.get('marcos', []) if x['fase'] == f['id']]
        # Fase delimitada pela decisão final; inserções de decisões não renumeram as anteriores.
        fontes = [estado['registros']['marcos'][x['id']]['peca'] for x in marcos]
        if not fontes:
            fontes = ['antes' if f['id'] == 'F0' else 'aberto']
        geral.update(_atribuir('fases', [(f, f['nome'], fontes)], estado))
    for x in pagina.get('atos', []) + pagina.get('marcos', []):
        x['fase'] = geral.get(x['fase'], x['fase'])
    for x in pagina.get('rede', {}).get('nos', []):
        # O ID estrutural contém pais já estáveis; só participantes usam nome curto.
        antigo = x['id']
        fontes = list(x.get('fonte', []))
        fonte_pai = ['pai:' + i for i in antigo.split(':')[1:2]]
        _atribuir('rede', [(x, x.get('texto', ''), fontes + fonte_pai + ['tipo:' + x['tipo']])], estado)
    pagina['identidades'] = {'versao': VERSAO, 'aliases': {t: copy.deepcopy(estado['aliases'].get(t, {})) for t in ('atos', 'marcos', 'fases', 'rede')}}
    # Abrir trechos antigos funciona no servidor existente, que consulta as chaves de fontes.
    fontes = pagina.setdefault('fontes', {})
    blocos = {b['id']: b for b in base['blocos']}
    tipos = {p['ordem']: p['nome'] for p in base['pecas']}
    for antigo, novo in aliases(base, 'blocos').items():
        if novo in blocos:
            b = blocos[novo]
            fontes.setdefault(antigo, dict(peca=b['peca'], pagina=b['pagina'], texto=b['texto'], tipo=tipos[b['peca']], alias_de=novo))
    return geral
