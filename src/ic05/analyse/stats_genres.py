"""Genres et succès : reproduit et généralise l'analyse du rapport original (figures 12 à 16),
qui se limitait à l'Inde, au Royaume-Uni et aux USA choisis à la main. Ici la heatmap genre x
pays couvre tous les pays qui ont assez de films, et un test du chi² vérifie si la répartition
des genres dépend statistiquement du pays plutôt que de l'affirmer sur la seule lecture du
graphique.
"""

from __future__ import annotations

from typing import Any

import matplotlib.pyplot as plt
import pandas as pd
from scipy.stats import chi2_contingency

from ic05.src.ic05.analyse.figures import configurer_style, sauvegarder_figure, sauvegarder_html
from ic05.src.ic05.db import get_engine

TOP_GENRES = 12
TOP_PAYS = 10


def genres_par_vues_et_par_volume() -> pd.DataFrame:
    engine = get_engine()
    par_note = pd.read_sql("SELECT * FROM v_genres_meilleure_note", engine)

    par_vues = pd.read_sql(
        """
        SELECT g.nom AS genre, AVG(f.vues) AS vues_moyennes, COUNT(*) AS nb_films
        FROM film_genres fg
        JOIN genres g ON g.id = fg.genre_id
        JOIN films f ON f.id = fg.film_id
        WHERE f.vues IS NOT NULL
        GROUP BY g.nom
        """,
        engine,
    )
    return par_note.merge(par_vues, on="genre", suffixes=("_note", "_vues"))


def tracer_genres(df: pd.DataFrame):
    configurer_style()
    fig, axes = plt.subplots(1, 2, figsize=(12, 5))

    top_vues = df.sort_values("vues_moyennes", ascending=False).head(TOP_GENRES)
    axes[0].barh(top_vues["genre"], top_vues["vues_moyennes"], color="#c8586c")
    axes[0].invert_yaxis()
    axes[0].set_title("Genres les plus vus (moyenne par film)")

    top_volume = df.sort_values("nb_films_vues", ascending=False).head(TOP_GENRES)
    axes[1].barh(top_volume["genre"], top_volume["nb_films_vues"], color="#8a5a83")
    axes[1].invert_yaxis()
    axes[1].set_title("Genres les plus produits (nombre de films)")

    fig.tight_layout()
    return sauvegarder_figure(fig, "genres_vues_vs_volume")


def heatmap_genre_pays() -> pd.DataFrame:
    engine = get_engine()
    df = pd.read_sql("SELECT * FROM v_genre_pays", engine)

    top_pays = df.groupby("pays")["nb_films"].sum().nlargest(TOP_PAYS).index
    top_genres = df.groupby("genre")["nb_films"].sum().nlargest(TOP_GENRES).index
    return df[df["pays"].isin(top_pays) & df["genre"].isin(top_genres)]


def tracer_heatmap(df: pd.DataFrame):
    pivot = df.pivot(index="pays", columns="genre", values="note_moyenne")
    import plotly.express as px

    fig = px.imshow(
        pivot,
        color_continuous_scale="RdBu",
        aspect="auto",
        labels=dict(color="Note moyenne"),
        title="Note moyenne par genre et par pays de production",
    )
    return sauvegarder_html(fig, "heatmap_genre_pays")


def test_independance_genre_pays(df: pd.DataFrame | None = None) -> dict[str, Any]:
    """La répartition des genres dépend-elle du pays de production ? Test du chi² sur le tableau
    de contingence (pays x genre) restreint aux pays/genres les plus fréquents pour garder un
    tableau statistiquement raisonnable (effectifs suffisants par case)."""
    df = df if df is not None else heatmap_genre_pays()
    table = df.pivot(index="pays", columns="genre", values="nb_films").fillna(0)

    chi2, p, dof, _ = chi2_contingency(table)
    return {"chi2": float(chi2), "p_value": float(p), "degres_de_liberte": int(dof)}


def evolution_proportions_genres(top_n: int = 6) -> pd.DataFrame:
    engine = get_engine()
    df = pd.read_sql("SELECT * FROM v_proportion_genres_par_annee", engine)
    genres_dominants = df.groupby("genre")["proportion"].mean().nlargest(top_n).index
    return df[df["genre"].isin(genres_dominants)]


def tracer_evolution_genres(df: pd.DataFrame):
    configurer_style()
    pivot = df.pivot(index="annee", columns="genre", values="proportion").fillna(0)

    fig, ax = plt.subplots(figsize=(9, 5))
    ax.stackplot(pivot.index, pivot.T, labels=pivot.columns)
    ax.set_title("Évolution de la part des genres dominants dans le temps")
    ax.set_ylabel("% des films de l'année")
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.12), ncol=3)
    fig.tight_layout()
    return sauvegarder_figure(fig, "evolution_genres")


def executer() -> dict[str, Any]:
    df_genres = genres_par_vues_et_par_volume()
    chemin_genres = tracer_genres(df_genres)

    df_heatmap = heatmap_genre_pays()
    chemin_heatmap = tracer_heatmap(df_heatmap)
    resultat_chi2 = test_independance_genre_pays(df_heatmap)

    df_evolution = evolution_proportions_genres()
    chemin_evolution = tracer_evolution_genres(df_evolution)

    return {
        "figure_genres": str(chemin_genres),
        "heatmap_genre_pays": str(chemin_heatmap),
        "chi2_genre_pays": resultat_chi2,
        "figure_evolution_genres": str(chemin_evolution),
    }
