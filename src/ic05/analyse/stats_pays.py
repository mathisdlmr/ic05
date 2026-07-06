"""Effet du pays de production sur le succès d'un film.

Le rapport original se contentait d'un camembert Excel des parts de production par pays. Ici on
ajoute une ANOVA (le pays de production a-t-il un effet statistiquement significatif sur la note,
et de quelle ampleur ?) et une carte choroplèthe interactive à la place du camembert.
"""

from __future__ import annotations

from typing import Any

import pandas as pd
import plotly.express as px
import statsmodels.api as sm
import statsmodels.formula.api as smf

from ic05.src.ic05.analyse.figures import sauvegarder_html
from ic05.src.ic05.db import get_engine

MIN_FILMS_PAYS = 20

# Letterboxd utilise des noms courts qui ne correspondent pas toujours aux noms attendus par
# Plotly (mode "country names") pour la carte choroplèthe.
ALIAS_PAYS = {
    "UK": "United Kingdom",
    "USA": "United States",
    "South Korea": "Korea, Rep.",
    "Russia": "Russian Federation",
    "Iran": "Iran, Islamic Rep.",
}


def charger_notes_par_pays() -> pd.DataFrame:
    df = pd.read_sql("SELECT * FROM v_notes_par_pays", get_engine())
    return df[df["nb_films"] >= MIN_FILMS_PAYS]


def anova_note_pays(min_films: int = MIN_FILMS_PAYS) -> dict[str, Any]:
    """Le pays de production a-t-il un effet significatif sur la note moyenne d'un film ?"""
    engine = get_engine()
    pays_valides = pd.read_sql(
        "SELECT pays FROM v_notes_par_pays WHERE nb_films >= %(min)s",
        engine,
        params={"min": min_films},
    )["pays"].tolist()

    requete = """
        SELECT p.nom AS pays, f.note AS note
        FROM films f
        JOIN film_pays fp ON fp.film_id = f.id
        JOIN pays p ON p.id = fp.pays_id
        WHERE f.note IS NOT NULL AND p.nom = ANY(%(pays)s)
    """
    df = pd.read_sql(requete, engine, params={"pays": pays_valides})

    modele = smf.ols("note ~ C(pays)", data=df).fit()
    table = sm.stats.anova_lm(modele, typ=2)

    ss_pays = table.loc["C(pays)", "sum_sq"]
    ss_total = table["sum_sq"].sum()
    eta_carre = ss_pays / ss_total

    return {
        "f_value": float(table.loc["C(pays)", "F"]),
        "p_value": float(table.loc["C(pays)", "PR(>F)"]),
        "eta_carre": float(eta_carre),
        "nb_pays_compares": df["pays"].nunique(),
        "nb_films": len(df),
    }


def tracer_carte_pays(df: pd.DataFrame | None = None):
    df = df if df is not None else charger_notes_par_pays()
    df = df.copy()
    df["pays_plotly"] = df["pays"].map(lambda p: ALIAS_PAYS.get(p, p))

    fig = px.choropleth(
        df,
        locations="pays_plotly",
        locationmode="country names",
        color="note_moyenne",
        hover_name="pays",
        hover_data={"nb_films": True, "vues_moyennes": ":.0f", "pays_plotly": False},
        color_continuous_scale="RdBu",
        title="Note moyenne par pays de production (films ayant reçu au moins "
        f"{MIN_FILMS_PAYS} notes)",
    )
    return sauvegarder_html(fig, "carte_notes_par_pays")


def executer() -> dict[str, Any]:
    df = charger_notes_par_pays()
    resultat_anova = anova_note_pays()
    chemin_carte = tracer_carte_pays(df)

    return {
        "carte": str(chemin_carte),
        "anova_note_pays": resultat_anova,
        "notes_par_pays": df.sort_values("note_moyenne", ascending=False).to_dict(orient="records"),
    }
