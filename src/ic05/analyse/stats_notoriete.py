"""Effet d'un acteur notable sur le succès d'un film.

Le rapport original choisissait à la main un top 10/5 d'acteurs par pays et comparait des
moyennes dans Excel. Ici, les acteurs "notables" sont déterminés génériquement (percentile de
vues moyennes parmi les acteurs ayant au moins 5 films), et l'effet est mesuré par un test
statistique (Mann-Whitney, plus robuste aux distributions très asymétriques que la comparaison de
moyennes) puis par une régression qui isole l'effet acteur de ceux du pays, du genre et de l'année.
"""

from __future__ import annotations

from typing import Any

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns
import statsmodels.formula.api as smf
from scipy.stats import mannwhitneyu

from ic05.src.ic05.analyse.figures import configurer_style, sauvegarder_figure
from ic05.src.ic05.db import get_engine

SEUIL_NOTABLE = 0.90  # percentile de vues moyennes au-delà duquel un acteur est dit "notable"
MIN_FILMS_ACTEUR = 5


def calculer_acteurs_notables(seuil_percentile: float = SEUIL_NOTABLE) -> pd.DataFrame:
    df = pd.read_sql("SELECT * FROM v_note_moyenne_acteur", get_engine())
    if df.empty:
        return df
    seuil = df["vues_moyennes"].quantile(seuil_percentile)
    return df[df["vues_moyennes"] >= seuil].sort_values("vues_moyennes", ascending=False)


def top_acteurs_par_pays(n: int = 10, nb_pays: int = 3) -> pd.DataFrame:
    """Reproduit le "top 10 par pays" du rapport original, mais en sélectionnant automatiquement
    les `nb_pays` pays les plus producteurs plutôt qu'une liste choisie à la main."""
    engine = get_engine()
    pays_principaux = pd.read_sql(
        """
        SELECT p.nom AS pays, COUNT(*) AS nb_films
        FROM film_pays fp JOIN pays p ON p.id = fp.pays_id
        GROUP BY p.nom ORDER BY nb_films DESC LIMIT %(n)s
        """,
        engine,
        params={"n": nb_pays},
    )["pays"].tolist()

    requete = """
        SELECT p.nom AS pays, a.nom_complet AS acteur,
               AVG(f.vues) AS vues_moyennes, AVG(f.note) AS note_moyenne, COUNT(*) AS nb_films
        FROM jouer j
        JOIN films f ON f.id = j.film_id
        JOIN acteurs a ON a.id = j.acteur_id
        JOIN film_pays fp ON fp.film_id = f.id
        JOIN pays p ON p.id = fp.pays_id
        WHERE f.vues IS NOT NULL AND p.nom = ANY(%(pays)s)
        GROUP BY p.nom, a.nom_complet
        HAVING COUNT(*) >= %(min_films)s
    """
    df = pd.read_sql(requete, engine, params={"pays": pays_principaux, "min_films": MIN_FILMS_ACTEUR})
    return df.sort_values(["pays", "vues_moyennes"], ascending=[True, False]).groupby("pays").head(n)


def construire_jeu_films() -> pd.DataFrame:
    """Un film par ligne, avec une colonne `acteur_notable` (True si au moins un membre du
    casting fait partie des acteurs notables) et le pays/genre principal (premier par ordre
    alphabétique, faute de notion de "genre principal" dans les données Letterboxd)."""
    engine = get_engine()
    films = pd.read_sql(
        "SELECT id, annee, note, vues FROM films WHERE vues IS NOT NULL AND note IS NOT NULL",
        engine,
    )
    jouer = pd.read_sql("SELECT film_id, acteur_id FROM jouer", engine)
    pays = pd.read_sql(
        "SELECT fp.film_id, p.nom AS pays FROM film_pays fp JOIN pays p ON p.id = fp.pays_id",
        engine,
    )
    genres = pd.read_sql(
        "SELECT fg.film_id, g.nom AS genre FROM film_genres fg JOIN genres g ON g.id = fg.genre_id",
        engine,
    )

    notables = set(calculer_acteurs_notables()["id"])
    jouer["notable"] = jouer["acteur_id"].isin(notables)
    a_star = jouer.groupby("film_id")["notable"].any().rename("acteur_notable")

    pays_principal = pays.sort_values("pays").groupby("film_id")["pays"].first().rename("pays_principal")
    genre_principal = genres.sort_values("genre").groupby("film_id")["genre"].first().rename("genre_principal")

    df = films.set_index("id").join([a_star, pays_principal, genre_principal])
    # Après le join, les films sans aucun acteur fréquent ont NaN plutôt que False, ce qui bascule
    # la colonne en dtype "object" : `~df["acteur_notable"]` ferait alors un NOT bit-à-bit au lieu
    # d'un NOT logique (~True == -2 en Python). Le cast explicite en bool évite ce piège.
    df["acteur_notable"] = df["acteur_notable"].fillna(False).astype(bool)
    return df.dropna(subset=["pays_principal", "genre_principal"])


def tester_effet_acteur_notable(df: pd.DataFrame) -> dict[str, Any]:
    avec_vues = df.loc[df["acteur_notable"], "vues"]
    sans_vues = df.loc[~df["acteur_notable"], "vues"]
    avec_note = df.loc[df["acteur_notable"], "note"]
    sans_note = df.loc[~df["acteur_notable"], "note"]

    _, p_vues = mannwhitneyu(avec_vues, sans_vues, alternative="greater")
    _, p_note = mannwhitneyu(avec_note, sans_note, alternative="two-sided")

    return {
        "n_avec_acteur_notable": int(len(avec_vues)),
        "n_sans_acteur_notable": int(len(sans_vues)),
        "vues_mediane_avec": float(avec_vues.median()),
        "vues_mediane_sans": float(sans_vues.median()),
        "mannwhitney_vues_p_value": float(p_vues),
        "note_mediane_avec": float(avec_note.median()),
        "note_mediane_sans": float(sans_note.median()),
        "mannwhitney_note_p_value": float(p_note),
    }


def regression_log_vues(df: pd.DataFrame, top_n: int = 15):
    """OLS log(vues) ~ acteur_notable + pays + genre + année, pour isoler l'effet acteur des
    effets pays/genre/année plutôt que de comparer des moyennes brutes comme dans le rapport
    original."""
    df = df.copy()
    df["log_vues"] = np.log1p(df["vues"])

    top_pays = df["pays_principal"].value_counts().head(top_n).index
    top_genres = df["genre_principal"].value_counts().head(top_n).index
    df = df[df["pays_principal"].isin(top_pays) & df["genre_principal"].isin(top_genres)]

    return smf.ols(
        "log_vues ~ acteur_notable + C(pays_principal) + C(genre_principal) + annee",
        data=df,
    ).fit()


def tracer_comparaison(df: pd.DataFrame):
    configurer_style()

    fig, ax = plt.subplots(figsize=(7, 5))
    plot_df = df.copy()
    plot_df["log_vues"] = np.log1p(plot_df["vues"])
    plot_df["groupe"] = plot_df["acteur_notable"].map({True: "Avec acteur notable", False: "Sans"})
    sns.boxplot(data=plot_df, x="groupe", y="log_vues", ax=ax)
    ax.set_ylabel("log(1 + vues)")
    ax.set_xlabel("")
    ax.set_title("Vues des films selon la présence d'un acteur notable")
    fig.tight_layout()
    return sauvegarder_figure(fig, "notoriete_acteurs")


def executer() -> dict[str, Any]:
    df = construire_jeu_films()
    resultats = tester_effet_acteur_notable(df)
    modele = regression_log_vues(df)
    chemin_figure = tracer_comparaison(df)

    return {
        "figure": str(chemin_figure),
        "test_statistique": resultats,
        "regression_r2": float(modele.rsquared),
        "regression_coef_acteur_notable": float(modele.params.get("acteur_notable[T.True]", float("nan"))),
        "regression_pvalue_acteur_notable": float(modele.pvalues.get("acteur_notable[T.True]", float("nan"))),
        "top_acteurs_par_pays": top_acteurs_par_pays().to_dict(orient="records"),
    }
