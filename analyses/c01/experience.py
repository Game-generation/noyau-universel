"""Tester une hypothèse de correction dans un répertoire temporaire.

Aucun fichier du dépôt source n'est modifié. Ce comparateur vise la révision
auditée. Les critères applicables à une correction ultérieure sont dans identites.
"""

from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile


def main():
    root = Path(__file__).resolve().parents[2]
    with tempfile.TemporaryDirectory() as workdir:
        work = Path(workdir)
        for directory in ("noyau", "tests", "analyses/c01"):
            shutil.copytree(root / directory, work / directory,
                            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        count = 0
        for path in sorted((work / "noyau").glob("*.py")):
            text, n = re.subn(r"not isinstance\(([a-z_.]+), StableId\)",
                              r"type(\1) is not StableId", path.read_text(encoding="utf-8"))
            if n:
                count += n
                path.write_text(text, encoding="utf-8")
        if count != 7:
            raise RuntimeError(f"Source différente de la base auditée ({count} contrôles)")
        print("Variante temporaire avec sept contrôles de type exact", flush=True)
        for args in (["unittest", "discover", "-s", "tests"], ["analyses.c01.identites"]):
            subprocess.run([sys.executable, "-B", "-S", "-E", "-m", *args],
                           cwd=work, check=True)


if __name__ == "__main__":
    main()
