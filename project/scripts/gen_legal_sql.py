"""Emit scripts/generated_sql/02_legal_sources.sql from the legal source files.

Runs import_legal_corpus.py once per source with the current Python
interpreter; never connects to a database. Run from anywhere:
    python scripts/gen_legal_sql.py
"""

import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SOURCES = PROJECT_ROOT / "data" / "legal" / "sources"
OUTPUT = PROJECT_ROOT / "scripts" / "generated_sql" / "02_legal_sources.sql"
IMPORTER = PROJECT_ROOT / "scripts" / "import_legal_corpus.py"


def main() -> None:
    metadata_files = [SOURCES / "lk-domestic-violence-34-2005.en.json", *sorted(SOURCES.glob("demo-*.json"))]
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    with OUTPUT.open("w", encoding="utf-8") as out:
        for metadata in metadata_files:
            document = metadata.with_suffix(".md")
            result = subprocess.run(
                [sys.executable, str(IMPORTER), "--metadata", str(metadata), "--document", str(document)],
                capture_output=True, encoding="utf-8", cwd=PROJECT_ROOT,
            )
            if result.returncode != 0:
                print("REJECTED", metadata.relative_to(PROJECT_ROOT), result.stderr.strip())
            else:
                out.write(result.stdout)
                out.write("\n")
    print("done")


if __name__ == "__main__":
    main()
