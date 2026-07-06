"""Style graphique partagé par les modules d'analyse (cohérence visuelle d'un graphe à l'autre)."""

from __future__ import annotations

from pathlib import Path

import matplotlib.pyplot as plt
import seaborn as sns

from ic05.src.ic05 import config

PALETTE = "flare"


def configurer_style() -> None:
    sns.set_theme(style="whitegrid", palette=PALETTE, font_scale=0.95)
    plt.rcParams["figure.dpi"] = 110
    plt.rcParams["savefig.bbox"] = "tight"


def sauvegarder_figure(fig: plt.Figure, nom: str) -> Path:
    config.OUTPUT_FIGURES_DIR.mkdir(parents=True, exist_ok=True)
    chemin = config.OUTPUT_FIGURES_DIR / f"{nom}.png"
    fig.savefig(chemin)
    plt.close(fig)
    return chemin


def sauvegarder_html(fig, nom: str, dossier: Path | None = None) -> Path:
    """Sauvegarde une figure Plotly interactive."""
    dossier = dossier or config.OUTPUT_FIGURES_DIR
    dossier.mkdir(parents=True, exist_ok=True)
    chemin = dossier / f"{nom}.html"
    fig.write_html(chemin, include_plotlyjs="cdn")
    return chemin
