"""Exporta el registro a CSV (RF-17): python scripts/export_csv.py [salida.csv]"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from parlaypro.config import load_config  # noqa: E402
from parlaypro.db import Database  # noqa: E402
from parlaypro.ledger import export_csv  # noqa: E402

if __name__ == "__main__":
    cfg = load_config()
    text = export_csv(Database(), cfg.timezone_display)
    if len(sys.argv) > 1:
        Path(sys.argv[1]).write_text(text, encoding="utf-8")
        print(f"escrito {sys.argv[1]}")
    else:
        print(text)
