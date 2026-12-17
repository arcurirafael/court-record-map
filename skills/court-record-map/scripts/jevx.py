"""Cliente direto da API da TypeSafe (Jev) com cache em disco, retry e medição de custo.

Totalmente autônomo: usa apenas a biblioteca padrão do Python e a chave local
configurada pelo usuário (via `chave.py` ou `TYPESAFE_API_KEY`).
Preço de referência oficial TypeSafe: US$ 0,042 por 1 milhão de tokens de entrada.
"""
from __future__ import annotations

import base64
import hashlib
import inspect
import json
import os
import re
import tempfile
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import chave as chave_mod

URL = os.environ.get("TYPESAFE_API_URL", "https://api.typesafe.ai/v1/systemone").strip()
MODELO_PADRAO = os.environ.get("MAPA_JEV_MODELO", "").strip() or "jev-1.16.0"
PRECO_POR_TOKEN = 0.042 / 1_000_000  # US$ 0,042 / 1M input tokens
MAX_TOKENS_LOTE = 150_000            # folga segura abaixo do limite de 262.144 tokens
MAX_CHARS_GRUPO = 110_000
MAX_TENTATIVAS = 4
TRABALHADORES = 4

modelo_usado = ""
caracteres_enviados = 0
_pasta: Path | None = None
_caso = ""
_trava = threading.RLock()


class ErroJev(RuntimeError):
    """Falha em chamada à API da TypeSafe."""


class ErroChaveAusente(ErroJev):
    """Chave de API da TypeSafe não configurada."""


class ErroImagemInvalida(ErroJev):
    """A API identificou uma imagem ilegível ou em formato inválido."""


class ErroTamanho(ErroJev):
    """Lote excede a janela aceita pela API."""


def configurar(pasta: Path | str, caso: str | None = None) -> None:
    global _pasta, _caso, modelo_usado, caracteres_enviados
    with _trava:
        caracteres_enviados = 0
        modelo_usado = ""
        _pasta = Path(pasta)
        _caso = caso or _pasta.name
        _pasta.mkdir(parents=True, exist_ok=True)
        (_pasta / "cache-decisao").mkdir(mode=0o700, exist_ok=True)


def conferir_chave() -> str:
    valor, origem = chave_mod.obter_chave()
    if not valor:
        raise ErroChaveAusente(
            f"Chave da API da TypeSafe não encontrada em {origem}. "
            f"Execute `cli.py configurar-chave` para criar e abrir o arquivo seguro, "
            f"cole sua chave lá e salve (nunca cole a chave no chat)."
        )
    return valor


def _json(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True)


def _estimar_tokens(state, questions: dict) -> int:
    return int(len(_json({"state": state, "questions": questions}).encode("utf-8")) / 2.8) + 512


def _registrar(dados: dict) -> None:
    global modelo_usado
    with _trava:
        if dados.get("sucesso") and dados.get("modelo"):
            modelo_usado = dados["modelo"]
        if _pasta:
            registro = {"data": datetime.now(timezone.utc).isoformat(), "caso": _caso, **dados}
            with (_pasta / "uso-decisao.jsonl").open("a", encoding="utf-8") as f:
                f.write(_json(registro) + "\n")


def resumo(status: str = "concluido") -> dict:
    with _trava:
        if not _pasta:
            return {}
        arquivo = _pasta / "uso-decisao.jsonl"
        etapas: dict[str, dict] = {}
        for linha in arquivo.read_text(encoding="utf-8").splitlines() if arquivo.exists() else []:
            if not linha.strip():
                continue
            r = json.loads(linha)
            if r.get("caso") != _caso:
                continue
            etapa = r.get("etapa") or "outros"
            e = etapas.setdefault(etapa, {"input_tokens": 0, "custo_usd": 0.0, "chamadas": 0, "cache": 0})
            e["input_tokens"] += int(r.get("input_tokens") or 0)
            e["chamadas"] += int(bool(r.get("sucesso")) and not r.get("cache"))
            e["cache"] += int(bool(r.get("cache")))
            e["custo_usd"] = round(e["custo_usd"] + float(r.get("custo_usd") or 0.0), 6)
        total_tokens = sum(e["input_tokens"] for e in etapas.values())
        total_custo = round(sum(e["custo_usd"] for e in etapas.values()), 6)
        total_chamadas = sum(e["chamadas"] for e in etapas.values())
        total_cache = sum(e["cache"] for e in etapas.values())
        dados = {
            "caso": _caso,
            "status": status,
            "modelo": modelo_usado or MODELO_PADRAO,
            "chamadas_api": total_chamadas,
            "chamadas_cache": total_cache,
            "input_tokens": total_tokens,
            "custo_usd": total_custo,
            "etapas": etapas,
        }
        (_pasta / "resumo-decisao.json").write_text(_json(dados), encoding="utf-8")
        return dados


def _validar(questoes: dict, respostas: dict) -> None:
    if not isinstance(respostas, dict):
        raise ErroJev("Resposta inválida da API da TypeSafe (esperava objeto JSON).")
    for k, q in questoes.items():
        a = respostas.get(k)
        if not isinstance(a, dict):
            raise ErroJev(f"Resposta incompleta da API da TypeSafe (faltou '{k}').")
        if q.get("type") == "choice":
            opcoes = q["criteria"]
            probs = a.get("probabilities", {})
            if a.get("choice") not in opcoes or not isinstance(probs, dict) or set(probs) != set(opcoes):
                raise ErroJev(f"Resposta 'choice' inválida para '{k}'.")
        elif q.get("type") == "noul":
            if not isinstance(a.get("noul"), (int, float)):
                raise ErroJev(f"Resposta 'noul' inválida para '{k}'.")


def _chamar_api(state, questions: dict, *, assets: dict | None = None,
                timeout: float = 90.0, modelo: str = MODELO_PADRAO) -> tuple[dict, int, str, float]:
    segredo = conferir_chave()
    payload = {"model": modelo, "state": state, "questions": questions}
    if assets:
        payload["assets"] = assets
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    headers = {
        "Content-Type": "application/json",
        "User-Agent": "court-record-map-skill/1.0",
        "TypeSafe-Danger-Zone-Long-Context": "true",
    }
    if assets:
        headers["TypeSafe-Danger-Zone-Images"] = "true"

    ultimo_erro: Exception | None = None
    for tentativa in range(1, MAX_TENTATIVAS + 1):
        t0 = time.monotonic()
        req = urllib.request.Request(URL, data=body, headers=headers)
        # Evita encaminhar a credencial em um redirecionamento HTTP.
        req.add_unredirected_header("Authorization", f"Bearer {segredo}")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                dados = json.load(resp)
            duracao = round(time.monotonic() - t0, 3)
            if not isinstance(dados, dict) or not isinstance(dados.get("usage", {}), dict):
                raise ErroJev("Formato de resposta inválido.")
            if segredo in _json(dados):
                raise ErroJev("Resposta da API descartada por segurança.")
            answers = dados.get("answers")
            _validar(questions, answers)
            tokens = int(dados.get("usage", {}).get("input_tokens") or 0)
            mod_resp = str(dados.get("model") or modelo)
            return answers, tokens, mod_resp, duracao
        except urllib.error.HTTPError as exc:
            detalhe = ""
            try:
                detalhe = exc.read(2048).decode("utf-8", "replace").strip()
            except OSError:
                pass
            if exc.code in (401, 403):
                raise ErroJev(
                    f"Chave da API da TypeSafe recusada (HTTP {exc.code}). "
                    f"Verifique o arquivo seguro com `cli.py configurar-chave`."
                ) from None
            if exc.code == 402:
                raise ErroJev(
                    "Saldo insuficiente na conta TypeSafe (HTTP 402). "
                    "Recarregue seus créditos em https://typesafe.ai e repita o comando para retomar do cache."
                ) from None
            if assets and exc.code in (400, 415, 422) and re.search(
                r"\b(?:invalid[ _-]image(?:[ _-](?:format|data)|(?=\s*(?:$|[^\w\s])))|unsupported[ _-]image[ _-]format|"
                r"unreadable[ _-]image|(?:cannot|failed to) decode (?:the )?image|"
                r"image (?:is )?(?:invalid|unreadable)|imagem (?:inválida|ilegível))\b", detalhe, re.I
            ):
                raise ErroImagemInvalida(f"Imagem ilegível ou formato inválido (HTTP {exc.code}).") from None
            if exc.code in (400, 413) and ("context" in detalhe.lower() or "token" in detalhe.lower() or "too large" in detalhe.lower() or exc.code == 413):
                raise ErroTamanho(f"Lote excede limite da API (HTTP {exc.code})") from None
            ultimo_erro = ErroJev(f"TypeSafe HTTP {exc.code}")
            if exc.code in (429, 500, 502, 503, 504) and tentativa < MAX_TENTATIVAS:
                espera = min(20.0, 2.0 ** tentativa)
                try:
                    ra = (exc.headers or {}).get("Retry-After")
                    if ra:
                        espera = max(1.0, min(30.0, float(ra)))
                except (TypeError, ValueError):
                    pass
                time.sleep(espera)
                continue
            raise ultimo_erro from None
        except (OSError, ValueError, TypeError, KeyError, ErroJev) as exc:
            ultimo_erro = exc
            if tentativa < MAX_TENTATIVAS and not isinstance(exc, (ErroChaveAusente, ErroTamanho)):
                time.sleep(min(12.0, 1.5 * tentativa))
                continue
            if isinstance(exc, ErroJev):
                raise
            raise ErroJev(f"Falha ao comunicar com a API da TypeSafe ({type(exc).__name__})") from None
    raise ErroJev(f"API da TypeSafe indisponível após {MAX_TENTATIVAS} tentativas: {ultimo_erro}")


def _enviar(state, questions: dict, *, assets: dict | None = None,
            timeout: float = 90.0, etapa: str = "outros") -> dict:
    global caracteres_enviados
    modelo = MODELO_PADRAO
    corpo_cache = {"caso": _caso, "modelo": modelo, "state": state, "questions": questions, "tem_assets": bool(assets)}
    if assets:
        corpo_cache["assets_hash"] = hashlib.sha256(_json(assets).encode("utf-8")).hexdigest()
    digest = hashlib.sha256(_json(corpo_cache).encode("utf-8")).hexdigest()
    cache = _pasta / "cache-decisao" / f"cache-{digest}.json" if _pasta else None
    for arquivo in (cache, cache.with_name(f"ts-{digest}.json")) if cache else ():
        if not arquivo.exists():
            continue
        try:
            r = json.loads(arquivo.read_text(encoding="utf-8"))
            _validar(questions, r)
            _registrar({
                "etapa": etapa, "rota": "cache", "modelo": modelo, "sucesso": True,
                "cache": True, "input_tokens": 0, "custo_usd": 0.0, "perguntas": len(questions),
            })
            return r
        except (OSError, ValueError, ErroJev):
            try:
                arquivo.unlink()
            except OSError:
                pass
    try:
        r, tokens, mod_resp, duracao = _chamar_api(state, questions, assets=assets, timeout=timeout, modelo=modelo)
    except ErroTamanho:
        if len(questions) > 1:
            pares = list(questions.items())
            meio = len(pares) // 2
            return (_enviar(state, dict(pares[:meio]), assets=assets, timeout=timeout, etapa=etapa)
                    | _enviar(state, dict(pares[meio:]), assets=assets, timeout=timeout, etapa=etapa))
        raise
    custo = round(tokens * PRECO_POR_TOKEN, 6)
    with _trava:
        caracteres_enviados += len(_json({"state": state, "questions": questions}))
    _registrar({
        "etapa": etapa, "rota": "typesafe", "modelo": mod_resp, "sucesso": True,
        "cache": False, "input_tokens": tokens, "custo_usd": custo,
        "duracao": duracao, "perguntas": len(questions),
    })
    if cache:
        temporario = tempfile.NamedTemporaryFile(dir=cache.parent, delete=False)
        tmp = Path(temporario.name)
        try:
            with temporario:
                temporario.write(_json(r).encode("utf-8"))
            tmp.replace(cache)
        finally:
            tmp.unlink(missing_ok=True)
    return r


def _particionar(state, questoes: dict) -> list[dict]:
    """Divide questões em lotes seguros tanto em caracteres quanto em tokens estimados."""
    lotes: list[dict] = []
    atual: dict = {}
    chars = 0
    for k, q in questoes.items():
        n = len(json.dumps(q, ensure_ascii=False))
        if atual and (chars + n > MAX_CHARS_GRUPO or _estimar_tokens(state, {**atual, k: q}) > MAX_TOKENS_LOTE):
            lotes.append(atual)
            atual, chars = {}, 0
        atual[k] = q
        chars += n
    if atual:
        lotes.append(atual)
    return lotes


def lote(questoes: dict, *, state: str = "Parágrafos de peças de um processo judicial brasileiro.",
         timeout: float = 90.0, etapa: str | None = None) -> dict:
    if not questoes:
        return {}
    conferir_chave()
    etapa = etapa or inspect.currentframe().f_back.f_code.co_name  # type: ignore[union-attr]
    partes = _particionar(state, questoes)
    respostas: dict = {}
    if len(partes) == 1:
        return _enviar(state, partes[0], timeout=timeout, etapa=etapa)
    with ThreadPoolExecutor(max_workers=min(TRABALHADORES, len(partes))) as pool:
        futuros = [pool.submit(_enviar, state, parte, timeout=timeout, etapa=etapa) for parte in partes]
        for fut in futuros:
            respostas.update(fut.result())
    return respostas


def buscar(linhas: list[str], perguntas: list[str], **kwargs):
    import buscar as _buscar
    return _buscar.buscar(
        linhas, perguntas,
        perguntar_fn=lambda state, questions, **opts: lote(questions, state=state, etapa="busca_fatos", **opts),
        **kwargs,
    )


def sobre_imagem(caminho: str, questoes: dict, timeout: float = 60.0) -> dict:
    conferir_chave()
    formato = "png" if caminho.lower().endswith(".png") else "jpg"
    assets = {
        "IMAGEM_DA_PAGINA": {
            "type": "image",
            "format": formato,
            "data_base64": base64.b64encode(Path(caminho).read_bytes()).decode("ascii"),
        }
    }
    return _enviar({"pagina": "IMAGEM_DA_PAGINA"}, questoes, assets=assets, timeout=timeout, etapa="imagens")
