"""Busca linha a linha com o Jev: encontra os trechos de um texto que tratam de cada pergunta."""
from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor

import jevx

MAX_LINHAS = 240          # o Jev aceita até 255 opções numa pergunta de escolha
MAX_CARACTERES = 40_000   # cerca de 13 mil tokens, folga no limite de 32 mil por pergunta
MAX_TOKENS = 55_000       # estado + perguntas; estimativa conservadora em português
RESPONDIDA, AUSENTE = 0.7, 0.35
PERGUNTA = (
    'Qual linha do documento responde a: "{p}"?',
    'Alguma linha do documento trata ou responde: "{p}"?',
)
AFIRMACAO = (
    'Qual linha do documento trata desta afirmação: "{p}"?',
    'Alguma linha do documento trata desta afirmação: "{p}"?',
)


def veredito(existe: float) -> str:
    if existe >= RESPONDIDA:
        return "respondida"
    return "ausente" if existe < AUSENTE else "parcial"


def _janelas(linhas: list[tuple[int, str]]) -> list[list[tuple[int, str]]]:
    janelas, atual, tamanho = [], [], 0
    for n, texto in linhas:
        if atual and (len(atual) >= MAX_LINHAS or tamanho + len(texto) > MAX_CARACTERES):
            janelas.append(atual)
            atual, tamanho = [], 0
        atual.append((n, texto[:MAX_CARACTERES]))
        tamanho += len(texto)
    if atual:
        janelas.append(atual)
    return janelas


def _tokens(estado, questoes) -> int:
    return int(len(json.dumps({"state": estado, "questions": questoes}, ensure_ascii=False)) / 2.8) + 512


def _lotes(estado, questoes):
    atual = {}
    for k, q in questoes.items():
        if _tokens(estado, {k: q}) > MAX_TOKENS or _tokens("", {k: q}) > 31_000:
            raise jevx.ErroJev("pergunta ou estado excede o orçamento de tokens")
        if atual and _tokens(estado, {**atual, k: q}) > MAX_TOKENS:
            yield atual
            atual = {}
        atual[k] = q
    if atual:
        yield atual


def _enviar(estado, questoes, timeout, perguntar_fn=None):
    respostas = {}
    fn = perguntar_fn or (lambda st, qs, **kw: jevx.lote(qs, state=st, **kw))
    for lote in _lotes(estado, questoes):
        respostas.update(fn(estado, lote, timeout=timeout))
    return respostas


def _consultar(janela: list[tuple[int, str]], perguntas: list[str], timeout: float,
               formato: tuple[str, str] = PERGUNTA, triagem: bool = False, perguntar_fn=None) -> list[dict]:
    numeros = {str(i): n for i, (n, _) in enumerate(janela, 1)}
    estado = "\n".join(f"{i}| {texto}" for i, (_, texto) in enumerate(janela, 1))
    opcoes = {c: None for c in numeros}
    existencia, escolhas = {}, {}
    for i, p in enumerate(perguntas):
        escolhas[f"onde_{i}"] = {"type": "choice", "instructions": formato[0].format(p=p), "criteria": opcoes}
        existencia[f"existe_{i}"] = {
            "type": "noul", "instructions": formato[1].format(p=p),
            "criteria": {"true": "Pelo menos uma linha afirma ou implica diretamente a resposta.",
                         "false": "Nenhuma linha do documento trata disso."},
        }
    custo_escolhas = _tokens("", escolhas) - 512
    custo_estado = _tokens(estado, {}) - 512
    triagem = triagem or (len(opcoes) >= 80 and custo_escolhas > custo_estado)
    if triagem:
        r = _enviar(estado, existencia, timeout, perguntar_fn)
        escolhas = {k: q for k, q in escolhas.items() if r[k.replace("onde_", "existe_")]["noul"] >= AUSENTE}
        if escolhas:
            r.update(_enviar(estado, escolhas, timeout, perguntar_fn))
    else:
        r = _enviar(estado, {**existencia, **escolhas}, timeout, perguntar_fn)
    return [{"existe": r[f"existe_{i}"]["noul"],
             "probs": {str(numeros[c]): p for c, p in r.get(f"onde_{i}", {}).get("probabilities", {}).items()}}
            for i in range(len(perguntas))]


def buscar(linhas: list[str], perguntas: list[str], *, top: int = 3, timeout: float = 30.0,
           formato: tuple[str, str] = PERGUNTA, perguntar_fn=None) -> list[dict]:
    numeradas = [(i + 1, l.rstrip()) for i, l in enumerate(linhas) if l.strip()]
    if not numeradas or not perguntas:
        return [{"pergunta": p, "existe": 0.0, "veredito": "ausente", "linhas": []} for p in perguntas]
    texto_de = dict(numeradas)
    janelas = _janelas(numeradas)
    with ThreadPoolExecutor(max_workers=min(4, len(janelas))) as pool:
        respostas = list(pool.map(lambda janela: _consultar(janela, perguntas, timeout, formato,
                                                            len(janelas) > 1, perguntar_fn), janelas))
    resultado = []
    for k, pergunta in enumerate(perguntas):
        existe, notas = 0.0, []
        for resp in respostas:
            e = resp[k]["existe"]
            existe = max(existe, e)
            notas += [(int(c), p * e) for c, p in resp[k]["probs"].items()]
        notas.sort(key=lambda x: -x[1])
        resultado.append({
            "pergunta": pergunta, "existe": round(existe, 3), "veredito": veredito(existe),
            "linhas": [{"n": n, "nota": round(s, 3), "texto": texto_de[n]} for n, s in notas[:top]],
        })
    return resultado
