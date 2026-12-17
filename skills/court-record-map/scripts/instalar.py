"""Instalação local compartilhada pelos instaladores Unix e PowerShell."""
import argparse
import shutil
import subprocess
import sys
from pathlib import Path

ORIGEM = Path(__file__).resolve().parents[1]


def instalar():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sem-abrir", action="store_true", help="Dispensa a abertura do editor.")
    args = parser.parse_args()
    destinos = [Path.home() / nome / "skills" / "court-record-map" for nome in (".claude", ".agents")]
    arquivos = [arq.relative_to(ORIGEM) for arq in ORIGEM.rglob("*") if arq.is_file()
                and arq.suffix.lower() in {".py", ".json", ".woff2", ".b64", ".md", ".txt"}
                and "secrets" not in arq.relative_to(ORIGEM).parts and not arq.is_symlink()]
    if Path("SKILL.md") not in arquivos or Path("scripts/cli.py") not in arquivos:
        raise SystemExit("Pacote incompleto. Confira SKILL.md e scripts/cli.py.")
    for destino in destinos:
        if destino.resolve() == ORIGEM:
            continue
        if destino.is_symlink() or destino.resolve() != destino.parent.resolve() / destino.name:
            raise SystemExit(f"O destino aponta para outra pasta. Confira {destino}.")
        for relativo in arquivos:
            alvo = destino / relativo
            if alvo.is_symlink() or alvo.resolve() != destino.resolve() / relativo:
                raise SystemExit(f"Link inesperado no destino. Confira {alvo}.")
    for destino in destinos:
        if destino.resolve() != ORIGEM:
            for relativo in arquivos:
                alvo = destino / relativo
                alvo.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(ORIGEM / relativo, alvo)
                if alvo.read_bytes() != (ORIGEM / relativo).read_bytes():
                    raise SystemExit(f"Falha na cópia de {alvo}.")
        print(f"Skill instalada em {destino}", flush=True)

    cli = [sys.executable, "-B", "-X", "utf8", str(destinos[0] / "scripts/cli.py")]
    subprocess.run([*cli, "configurar-chave", *(["--sem-abrir"] if args.sem_abrir else [])], check=True)
    resultado = subprocess.run([*cli, "diagnosticar"], capture_output=True, encoding="utf-8")
    if resultado.returncode not in (0, 1) or not resultado.stdout.strip():
        raise SystemExit(resultado.stderr or "Não foi possível verificar a instalação.")
    print(resultado.stdout.strip())
    if resultado.returncode == 1:
        print("Confira os requisitos indicados acima e rode o diagnóstico após salvar a chave no editor.")
    return 0


if __name__ == "__main__":
    sys.exit(instalar())
