"""Analyse temporelle : volume, note, vues et engagement de la communauté par année.

Le rapport original (legacy/rapport_original.pdf) signalait un saut suspect d'environ 15 000
films entre 2013 et 2014 sans en chercher la cause. Ici on va plus loin : on vérifie si ce saut
vient de doublons de scraping (même titre + année insérés plusieurs fois) plutôt que d'un vrai
sursaut de production.
"""

from __future__ import annotations

from typing import Any

import matplotlib.pyplot as plt
import pandas as pd

from ic05.src.ic05.analyse.figures import configurer_style, sauvegarder_figure
from ic05.src.ic05.db import get_engine


def charger_evolution() -> pd.DataFrame:
    return pd.read_sql("SELECT * FROM v_evolution_temporelle ORDER BY annee", get_engine())


def detecter_doublons_titre() -> pd.DataFrame:
    """Films avec un titre + année identiques : signe probable d'un doublon de scraping plutôt
    que de deux films distincts portant le même nom."""
    requete = """
        SELECT titre, annee, COUNT(*) AS occurrences
        FROM films
        GROUP BY titre, annee
        HAVING COUNT(*) > 1
        ORDER BY occurrences DESC
    """
    return pd.read_sql(requete, get_engine())


def tracer_evolution(df: pd.DataFrame) -> Any:
    configurer_style()
    fig, axes = plt.subplots(2, 2, figsize=(11, 7))

    axes[0, 0].bar(df["annee"], df["nb_films"], color="#8a5a83")
    axes[0, 0].set_title("Nombre de films par année")

    axes[0, 1].plot(df["annee"], df["note_moyenne"], marker="o", color="#c8586c")
    axes[0, 1].set_title("Note moyenne par année")
    axes[0, 1].set_ylim(0, 5)

    axes[1, 0].plot(df["annee"], df["vues_moyennes"], marker="o", color="#e8a06b")
    axes[1, 0].set_title("Vues moyennes par film et par année")

    axes[1, 1].plot(df["annee"], df["engagement_moyen"], marker="o", color="#f0d290")
    axes[1, 1].set_title("Nombre moyen de votants par film (engagement)")

    fig.tight_layout()
    return sauvegarder_figure(fig, "evolution_temporelle")


def executer() -> dict[str, Any]:
    df = charger_evolution()
    doublons = detecter_doublons_titre()
    chemin_figure = tracer_evolution(df)

    return {
        "figure": str(chemin_figure),
        "annees": df.to_dict(orient="records"),
        "nb_titres_dupliques": len(doublons),
        "top_doublons": doublons.head(10).to_dict(orient="records"),
    }
