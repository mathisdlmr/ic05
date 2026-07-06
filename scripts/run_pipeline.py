#!/usr/bin/env python3
"""Point d'entrée alternatif à la commande `ic05` (pratique si le package n'est pas installé en
mode editable). Usage identique : `python scripts/run_pipeline.py <sous-commande> ...`."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ic05.src.ic05.cli import main  # noqa: E402

if __name__ == "__main__":
    main()
