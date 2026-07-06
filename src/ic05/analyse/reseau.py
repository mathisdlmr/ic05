"""Analyse de réseau : remplace le passage par Gephi (export CSV de sommets/arcs, mise en page
manuelle) par un pipeline networkx entièrement scriptable. Trois graphes :

* acteur-acteur (projection du graphe biparti film-acteur : deux acteurs sont reliés s'ils ont
  joué dans un même film) -> centralités + détection de communautés (Louvain) ;
* réalisateur-acteur pondéré -> duos récurrents (ex. Scorsese/DiCaprio) détectés systématiquement
  plutôt qu'anecdotiquement ;
* genre-genre (co-occurrence de genres sur un même film) -> tendances de mélange de genres.

Les deux premiers graphes sont exportés en HTML interactif (pyvis) plutôt qu'en CSV pour Gephi.
"""

from __future__ import annotations

from itertools import combinations
from pathlib import Path
from typing import Any

import community as community_louvain
import networkx as nx
import pandas as pd
from pyvis.network import Network

from ic05.src.ic05 import config
from ic05.src.ic05.db import get_engine

MIN_FILMS_ACTEUR = 3
MAX_CASTING_PAR_FILM = 10  # ne relie que les têtes d'affiche : sinon le graphe explose en taille
MAX_NOEUDS_EXPORT = 150


def _casting_par_film(min_films_acteur: int = MIN_FILMS_ACTEUR) -> pd.DataFrame:
    engine = get_engine()
    acteurs_frequents = pd.read_sql(
        """
        SELECT acteur_id FROM (
            SELECT acteur_id, COUNT(*) AS nb_films FROM jouer GROUP BY acteur_id
        ) t WHERE nb_films >= %(min)s
        """,
        engine,
        params={"min": min_films_acteur},
    )["acteur_id"]

    if acteurs_frequents.empty:
        return pd.DataFrame(columns=["film_id", "acteur_id", "nom"])

    jouer = pd.read_sql(
        "SELECT film_id, acteur_id FROM jouer WHERE acteur_id = ANY(%(ids)s)",
        engine,
        params={"ids": acteurs_frequents.tolist()},
    )
    noms = pd.read_sql("SELECT id, nom_complet FROM acteurs", engine).set_index("id")["nom_complet"]
    jouer["nom"] = jouer["acteur_id"].map(noms)
    return jouer


def _graphe_par_projection(paires_par_groupe: list[list[tuple[int, str]]]) -> nx.Graph:
    graphe = nx.Graph()
    for paires in paires_par_groupe:
        for (id_a, nom_a), (id_b, nom_b) in combinations(paires[:MAX_CASTING_PAR_FILM], 2):
            if graphe.has_edge(id_a, id_b):
                graphe[id_a][id_b]["weight"] += 1
            else:
                graphe.add_edge(id_a, id_b, weight=1)
            graphe.nodes[id_a]["nom"] = nom_a
            graphe.nodes[id_b]["nom"] = nom_b
    return graphe


def construire_graphe_acteurs(min_films_acteur: int = MIN_FILMS_ACTEUR) -> nx.Graph:
    """Projection du graphe biparti film-acteur : deux acteurs sont reliés s'ils partagent au
    moins un film, avec un poids = nombre de films en commun. Restreint aux acteurs ayant au
    moins `min_films_acteur` films, et par film aux `MAX_CASTING_PAR_FILM` premiers noms
    crédités (les têtes d'affiche)."""
    jouer = _casting_par_film(min_films_acteur)
    groupes = [
        list(zip(groupe["acteur_id"], groupe["nom"])) for _, groupe in jouer.groupby("film_id")
    ]
    return _graphe_par_projection(groupes)


def construire_graphe_genres() -> nx.Graph:
    """Deux genres sont reliés s'ils sont attribués à un même film (mélange de genres)."""
    engine = get_engine()
    df = pd.read_sql(
        "SELECT fg.film_id, g.id AS genre_id, g.nom FROM film_genres fg JOIN genres g ON g.id = fg.genre_id",
        engine,
    )
    groupes = [
        list(zip(groupe["genre_id"], groupe["nom"])) for _, groupe in df.groupby("film_id")
    ]
    return _graphe_par_projection(groupes)


def detecter_communautes(graphe: nx.Graph) -> dict[int, int]:
    if graphe.number_of_edges() == 0:
        return {}
    return community_louvain.best_partition(graphe, weight="weight", random_state=42)


def centralites(graphe: nx.Graph, top_n: int = 20) -> pd.DataFrame:
    if graphe.number_of_nodes() == 0:
        return pd.DataFrame(columns=["acteur_id", "nom", "degre_centralite", "intermediarite"])

    degre = nx.degree_centrality(graphe)
    k = min(500, graphe.number_of_nodes())
    intermediarite = nx.betweenness_centrality(graphe, k=k, weight="weight", seed=42)

    df = pd.DataFrame(
        {
            "acteur_id": list(degre.keys()),
            "nom": [graphe.nodes[n].get("nom") for n in degre],
            "degre_centralite": list(degre.values()),
            "intermediarite": [intermediarite[n] for n in degre],
        }
    )
    return df.sort_values("degre_centralite", ascending=False).head(top_n)


def top_duos_realisateur_acteur(min_films_ensemble: int = 2, top_n: int = 20) -> pd.DataFrame:
    """Duos réalisateur-acteur récurrents, détectés systématiquement (le rapport original ne
    citait que des exemples repérés à la main, ex. Gary Oldman / Christopher Nolan)."""
    requete = """
        SELECT r.nom_complet AS realisateur, a.nom_complet AS acteur, COUNT(*) AS nb_films
        FROM films f
        JOIN jouer j ON j.film_id = f.id
        JOIN acteurs a ON a.id = j.acteur_id
        JOIN realisateurs r ON r.id = f.realisateur_id
        GROUP BY r.nom_complet, a.nom_complet
        HAVING COUNT(*) >= %(min)s
        ORDER BY nb_films DESC
        LIMIT %(top_n)s
    """
    return pd.read_sql(requete, get_engine(), params={"min": min_films_ensemble, "top_n": top_n})


def exporter_pyvis(
    graphe: nx.Graph,
    nom_fichier: str,
    communautes: dict[int, int] | None = None,
    max_noeuds: int | None = MAX_NOEUDS_EXPORT,
) -> Path:
    config.OUTPUT_NETWORK_DIR.mkdir(parents=True, exist_ok=True)

    sous_graphe = graphe
    if max_noeuds and graphe.number_of_nodes() > max_noeuds:
        top_noeuds = sorted(graphe.degree(weight="weight"), key=lambda x: x[1], reverse=True)
        sous_graphe = graphe.subgraph([n for n, _ in top_noeuds[:max_noeuds]])

    reseau = Network(height="800px", width="100%", notebook=False, cdn_resources="in_line")
    for noeud, data in sous_graphe.nodes(data=True):
        groupe = (communautes or {}).get(noeud, 0)
        reseau.add_node(int(noeud), label=data.get("nom", str(noeud)), group=int(groupe))
    for a, b, data in sous_graphe.edges(data=True):
        reseau.add_edge(int(a), int(b), value=data.get("weight", 1))

    chemin = config.OUTPUT_NETWORK_DIR / f"{nom_fichier}.html"
    reseau.write_html(str(chemin), notebook=False)
    return chemin


def executer(max_noeuds_export: int = MAX_NOEUDS_EXPORT) -> dict[str, Any]:
    graphe_acteurs = construire_graphe_acteurs()
    communautes = detecter_communautes(graphe_acteurs)
    df_centralites = centralites(graphe_acteurs)
    chemin_acteurs = exporter_pyvis(
        graphe_acteurs, "reseau_acteurs", communautes, max_noeuds=max_noeuds_export
    )

    graphe_genres = construire_graphe_genres()
    chemin_genres = exporter_pyvis(graphe_genres, "reseau_genres", max_noeuds=None)

    return {
        "reseau_acteurs_html": str(chemin_acteurs),
        "reseau_genres_html": str(chemin_genres),
        "nb_acteurs_graphe": graphe_acteurs.number_of_nodes(),
        "nb_communautes": len(set(communautes.values())) if communautes else 0,
        "top_centralites_acteurs": df_centralites.to_dict(orient="records"),
        "top_duos_realisateur_acteur": top_duos_realisateur_acteur().to_dict(orient="records"),
    }
