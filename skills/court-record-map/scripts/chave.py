"""Gerenciamento seguro da chave de API da TypeSafe (Jev).

A chave fica em um arquivo local fora de qualquer repositório Git, com permissão
restrita ao usuário (0600 em macOS/Linux). Este módulo nunca imprime o valor
completo da chave.
"""
from __future__ import annotations

import os
import platform
import shutil
import subprocess
from pathlib import Path

ENV_VAR = "TYPESAFE_API_KEY"
ARQUIVO_PADRAO = Path.home() / ".config" / "court-record-map" / "typesafe.env"

MODELO_ARQUIVO = """# Chave da API da TypeSafe (Jev) — https://typesafe.ai
# Cole sua chave logo após o sinal de igual, salve e feche este arquivo.
# Exemplo: TYPESAFE_API_KEY=ts_sua_chave_aqui
#
# Segurança: nunca cole sua chave no chat de IA nem salve este arquivo em um repositório Git.
TYPESAFE_API_KEY=
"""

PLACEHOLDERS = {
    "",
    "sua_chave_aqui",
    "ts_sua_chave_aqui",
    "coloque_sua_chave_aqui",
    "your_api_key_here",
    "changeme",
    "xxx",
}


def caminho_chave() -> Path:
    custom = os.environ.get("MAPA_CHAVE_ARQUIVO", "").strip()
    return Path(custom).expanduser() if custom else ARQUIVO_PADRAO


def _ler_arquivo(caminho: Path) -> str:
    try:
        linhas = caminho.read_text(encoding="utf-8-sig").splitlines()
    except (OSError, UnicodeError):
        return ""
    for linha in linhas:
        limpa = linha.strip()
        if not limpa or limpa.startswith("#"):
            continue
        limpa = limpa.removeprefix("export ").strip()
        if limpa.startswith(ENV_VAR + "="):
            valor = limpa.split("=", 1)[1].strip().strip("'\"")
            if valor:
                return valor
    return ""


def valida(valor: str | None) -> bool:
    if not valor:
        return False
    v = valor.strip()
    if len(v) < 8 or not v.isascii() or not v.isprintable() or " " in v:
        return False
    if v.lower() in PLACEHOLDERS or "sua_chave" in v.lower() or "your_api_key" in v.lower():
        return False
    return True


def obter_chave() -> tuple[str | None, str]:
    """Devolve (chave, origem). Origem indica de onde veio sem expor o segredo."""
    env_val = os.environ.get(ENV_VAR, "").strip()
    if valida(env_val):
        return env_val, f"variável de ambiente {ENV_VAR}"
    arq = caminho_chave()
    arq_val = _ler_arquivo(arq)
    if valida(arq_val):
        return arq_val, str(arq)
    return None, str(arq)


def mascarar(valor: str | None) -> str:
    if not valida(valor):
        return "ausente"
    return f"***{valor[-4:]}"


def garantir_arquivo() -> tuple[Path, bool]:
    """Cria o diretório (0700) e o arquivo modelo (0600) se não existirem."""
    arq = caminho_chave()
    arq.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    # Criação exclusiva com modo restrito desde o primeiro byte. Uma pasta
    # personalizada pode ser compartilhada e deve preservar suas permissões.
    try:
        fd = os.open(arq, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        if arq.is_symlink() or not arq.is_file():
            raise ValueError("Escolha um arquivo regular para a chave.")
        criado = False
    else:
        with os.fdopen(fd, "w", encoding="utf-8") as arquivo:
            arquivo.write(MODELO_ARQUIVO)
        criado = True
    if os.name != "nt":
        arq.chmod(0o600)
    return arq, criado


def tentar_abrir(arq: Path) -> tuple[bool, str]:
    """Tenta abrir o arquivo no editor local do sistema sem depender do chat."""
    sistema = platform.system()
    try:
        if sistema == "Darwin" and shutil.which("open"):
            subprocess.Popen(["open", "-t", str(arq)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return True, "Editor de texto do macOS (TextEdit)"
        if sistema == "Windows":
            subprocess.Popen([str(Path(os.environ["SystemRoot"]) / "System32/notepad.exe"), str(arq)])
            return True, "Bloco de Notas / editor padrão do Windows"
        if sistema == "Linux" and (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
            if shutil.which("xdg-open"):
                subprocess.Popen(["xdg-open", str(arq)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                return True, "Editor padrão do sistema (xdg-open)"
    except OSError as exc:
        return False, f"não foi possível abrir automaticamente ({exc})"
    return False, "ambiente sem interface gráfica (terminal/SSH)"


def configurar(abrir: bool = True) -> dict:
    """Garante o arquivo seguro e tenta abri-lo para o próprio usuário preencher."""
    arq, criado = garantir_arquivo()
    valor, origem = obter_chave()
    ja_configurada = valida(valor)
    aberto, detalhe_abertura = (False, "abertura desativada")
    if abrir and not ja_configurada:
        aberto, detalhe_abertura = tentar_abrir(arq)
    return {
        "arquivo": str(arq),
        "criado": criado,
        "configurada": ja_configurada,
        "mascara": mascarar(valor) if ja_configurada else "ausente",
        "origem": origem if ja_configurada else "não configurada",
        "aberto_automaticamente": aberto,
        "detalhe_abertura": detalhe_abertura,
    }
