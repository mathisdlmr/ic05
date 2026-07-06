"""Chargement idempotent des fichiers JSON bruts (produits par `ic05.collecte`) dans PostgreSQL.

Chaque insertion s'appuie sur les contraintes UNIQUE du schéma (voir db/schema.sql) via
`ON CONFLICT` : relancer le chargement sur les mêmes fichiers, ou sur des fichiers qui se
recoupent (même acteur/réalisateur/genre dans plusieurs films), ne crée pas de doublons.
Remplace `legacy/sgbd_python/transfertBdd.py` + `rangementBdd.py`, qui dédoublonnaient après coup
des données déjà dupliquées.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from ic05.src.ic05 import config
from ic05.src.ic05.db import get_connection
from ic05.src.ic05.nettoyage.transform import normaliser_nom, parser_compteur

LOGGER = logging.getLogger(__name__)


def _get_or_create(cur, table: str, valeur: str) -> int:
    cur.execute(
        f"""
        INSERT INTO {table} (nom) VALUES (%s)
        ON CONFLICT (nom) DO UPDATE SET nom = EXCLUDED.nom
        RETURNING id
        """,
        (valeur,),
    )
    return cur.fetchone()[0]


def _get_or_create_personne(cur, table: str, nom_complet: str, page_url: str | None) -> int:
    cur.execute(
        f"""
        INSERT INTO {table} (nom_complet, page_url) VALUES (%s, %s)
        ON CONFLICT (nom_complet) DO UPDATE
            SET page_url = COALESCE({table}.page_url, EXCLUDED.page_url)
        RETURNING id
        """,
        (nom_complet, page_url),
    )
    return cur.fetchone()[0]


def charger_film(cur, data: dict[str, Any]) -> int:
    """Charge un film (et ses relations genres/thèmes/pays/casting) dans la base, retourne son
    id. Les relations sont rechargées en entier (DELETE puis réinsertion) pour rester idempotent
    même si la liste des genres/acteurs d'un film a changé depuis un scraping précédent."""
    realisateur_id = None
    realisateur = data.get("realisateur")
    if realisateur:
        nom_realisateur = normaliser_nom(realisateur.get("nom_complet"))
        if nom_realisateur:
            realisateur_id = _get_or_create_personne(
                cur, "realisateurs", nom_realisateur, realisateur.get("url")
            )

    fans = parser_compteur(data.get("fans_brut"))

    cur.execute(
        """
        INSERT INTO films (url, titre, annee, realisateur_id, note, nb_notes, vues, fans, likes)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (url) DO UPDATE SET
            titre = EXCLUDED.titre,
            annee = EXCLUDED.annee,
            realisateur_id = EXCLUDED.realisateur_id,
            note = EXCLUDED.note,
            nb_notes = EXCLUDED.nb_notes,
            vues = EXCLUDED.vues,
            fans = EXCLUDED.fans,
            likes = EXCLUDED.likes,
            scrape_ts = now()
        RETURNING id
        """,
        (
            data["url"],
            data["titre"],
            data.get("annee"),
            realisateur_id,
            data.get("note"),
            data.get("nb_notes"),
            data.get("vues"),
            fans,
            data.get("likes"),
        ),
    )
    film_id = cur.fetchone()[0]

    cur.execute("DELETE FROM film_pays WHERE film_id = %s", (film_id,))
    for nom_pays in data.get("pays") or []:
        nom_pays = normaliser_nom(nom_pays)
        if not nom_pays:
            continue
        pays_id = _get_or_create(cur, "pays", nom_pays)
        cur.execute(
            "INSERT INTO film_pays (film_id, pays_id, est_langue) VALUES (%s, %s, %s) "
            "ON CONFLICT (film_id, pays_id) DO NOTHING",
            (film_id, pays_id, bool(data.get("pays_est_langue"))),
        )

    cur.execute("DELETE FROM film_genres WHERE film_id = %s", (film_id,))
    for nom_genre in data.get("genres") or []:
        nom_genre = normaliser_nom(nom_genre)
        if not nom_genre:
            continue
        genre_id = _get_or_create(cur, "genres", nom_genre)
        cur.execute(
            "INSERT INTO film_genres (film_id, genre_id) VALUES (%s, %s) ON CONFLICT DO NOTHING",
            (film_id, genre_id),
        )

    cur.execute("DELETE FROM film_themes WHERE film_id = %s", (film_id,))
    for nom_theme in data.get("themes") or []:
        nom_theme = normaliser_nom(nom_theme)
        if not nom_theme:
            continue
        theme_id = _get_or_create(cur, "themes", nom_theme)
        cur.execute(
            "INSERT INTO film_themes (film_id, theme_id) VALUES (%s, %s) ON CONFLICT DO NOTHING",
            (film_id, theme_id),
        )

    cur.execute("DELETE FROM jouer WHERE film_id = %s", (film_id,))
    for acteur in data.get("acteurs") or []:
        nom_complet = normaliser_nom(acteur.get("nom_complet"))
        if not nom_complet:
            continue
        acteur_id = _get_or_create_personne(cur, "acteurs", nom_complet, acteur.get("url"))
        cur.execute(
            "INSERT INTO jouer (film_id, acteur_id) VALUES (%s, %s) ON CONFLICT DO NOTHING",
            (film_id, acteur_id),
        )

    return film_id


def charger_repertoire(repertoire: Path | None = None) -> int:
    """Charge tous les fichiers JSON de `data/raw/films/` (ou `repertoire`) dans Postgres.

    Commit fichier par fichier : un fichier corrompu ou une erreur ponctuelle n'annule pas le
    travail déjà fait sur les fichiers précédents. Retourne le nombre de films chargés.
    """
    repertoire = repertoire or config.DATA_RAW_DIR
    fichiers = sorted(repertoire.glob("*.json"))

    nb_charges = 0
    with get_connection() as conn:
        for fichier in fichiers:
            data = json.loads(fichier.read_text(encoding="utf-8"))
            try:
                with conn.cursor() as cur:
                    charger_film(cur, data)
                conn.commit()
                nb_charges += 1
            except Exception:
                conn.rollback()
                LOGGER.exception("Échec du chargement de %s", fichier)

    LOGGER.info("%d/%d films chargés depuis %s", nb_charges, len(fichiers), repertoire)
    return nb_charges
