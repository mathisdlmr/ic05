#!/usr/bin/env python3
"""Script ponctuel : reconstruit l'échantillon de données `db/seed/sample_dump.sql.gz` à partir
de l'ancien `films2010s.sqlite` (projet académique original, voir legacy/).

Ce n'est PAS une étape du pipeline normal (qui est collecte -> nettoyage -> analyse, voir
README) : c'est l'outil qui a servi une seule fois à fabriquer l'échantillon de démonstration
fourni avec le dépôt, en réutilisant le même chargeur idempotent que `ic05.nettoyage.load` pour
que l'échantillon soit produit exactement comme le serait un vrai run de scraping.

Prérequis : `docker compose up -d db` (base vide, schéma déjà appliqué par
docker-entrypoint-initdb.d) et `films2010s.sqlite` présent à la racine du dépôt.
"""

from __future__ import annotations

import argparse
import sqlite3
import subprocess
from pathlib import Path
from typing import Any, Iterator

from ic05.src.ic05 import config
from ic05.src.ic05.db import get_connection
from ic05.src.ic05.nettoyage.load import charger_film

ROOT_DIR = Path(__file__).resolve().parents[1]


def _nom_complet(prenom: str | None, nom: str | None) -> str:
    return " ".join(partie for partie in (prenom, nom) if partie).strip()


def _est_nom_de_personne(nom_complet: str) -> bool:
    """Le scraper R d'origine capturait parfois le bouton "Show All…" de la page de casting
    comme s'il s'agissait d'un acteur (id 766 dans films2010s.sqlite, lié à plusieurs milliers
    de films) : une ellipse dans le nom est un signe fiable qu'il ne s'agit pas d'une personne."""
    return "…" not in nom_complet


def _lire_films_legacy(
    chemin_sqlite: Path, annee_min: int, annee_max: int, limite: int
) -> Iterator[dict[str, Any]]:
    conn = sqlite3.connect(chemin_sqlite)
    conn.row_factory = sqlite3.Row
    curseur = conn.cursor()

    curseur.execute(
        """
        SELECT id, nom, annee, realisateur, pays, note, nbNotes, vues, fans, likes
        FROM Films
        WHERE note IS NOT NULL AND note != -1 AND annee BETWEEN ? AND ?
        ORDER BY id
        LIMIT ?
        """,
        (annee_min, annee_max, limite),
    )
    films = curseur.fetchall()

    for film in films:
        realisateur = None
        if film["realisateur"]:
            ligne = curseur.execute(
                "SELECT nom, prenom, page FROM Realisateurs WHERE id = ?", (film["realisateur"],)
            ).fetchone()
            if ligne:
                realisateur = {
                    "nom_complet": _nom_complet(ligne["prenom"], ligne["nom"]),
                    "url": ligne["page"],
                }

        genres = [
            r["nom"]
            for r in curseur.execute(
                "SELECT g.nom FROM genreFilms gf JOIN Genres g ON g.id = gf.genre WHERE gf.film = ?",
                (film["id"],),
            )
        ]
        themes = [
            r["nom"]
            for r in curseur.execute(
                "SELECT t.nom FROM themeFilms tf JOIN Themes t ON t.id = tf.theme WHERE tf.film = ?",
                (film["id"],),
            )
        ]
        acteurs = [
            {"nom_complet": _nom_complet(r["prenom"], r["nom"]), "url": None}
            for r in curseur.execute(
                "SELECT a.nom, a.prenom FROM Jouer j JOIN Acteurs a ON a.id = j.acteur WHERE j.film = ?",
                (film["id"],),
            )
            if _est_nom_de_personne(_nom_complet(r["prenom"], r["nom"]))
        ]

        # Le schéma legacy ne trace pas si `pays` a été déduit de la langue faute de mieux
        # (voir legacy/rapport_original.pdf, section "Nettoyage des données") : on ne peut pas
        # reconstituer cette information rétroactivement, donc `pays_est_langue` reste à False.
        pays = [film["pays"]] if film["pays"] and film["pays"] != "NA" else []

        def _valeur_ou_none(valeur):
            return None if valeur is None or valeur == -1 else valeur

        yield {
            "url": f"https://letterboxd.com/film/legacy-{film['id']}/",
            "titre": film["nom"] or f"Film {film['id']}",
            "annee": film["annee"],
            "pays": [p for p in pays if p],
            "pays_est_langue": False,
            "realisateur": realisateur,
            "genres": [g for g in genres if g],
            "themes": [t for t in themes if t],
            "acteurs": [a for a in acteurs if a["nom_complet"]],
            "note": film["note"],
            "nb_notes": _valeur_ou_none(film["nbNotes"]),
            "fans_brut": str(_valeur_ou_none(film["fans"]) or ""),
            "vues": _valeur_ou_none(film["vues"]),
            "likes": _valeur_ou_none(film["likes"]),
        }

    conn.close()


def charger_dans_postgres(chemin_sqlite: Path, annee_min: int, annee_max: int, limite: int) -> int:
    nb_charges = 0
    with get_connection() as conn:
        for data in _lire_films_legacy(chemin_sqlite, annee_min, annee_max, limite):
            try:
                with conn.cursor() as cur:
                    charger_film(cur, data)
                conn.commit()
                nb_charges += 1
            except Exception as exc:
                conn.rollback()
                print(f"Erreur sur {data['titre']!r}: {exc}")
    return nb_charges


def exporter_dump(sortie: Path) -> None:
    """Dump des données uniquement (`--data-only`) : docker-entrypoint-initdb.d applique déjà
    db/schema.sql avant ce fichier, un dump complet essaierait de recréer des tables existantes."""
    sortie.parent.mkdir(parents=True, exist_ok=True)
    commande = (
        f"docker compose exec -T db pg_dump -U {config.DB_USER} -d {config.DB_NAME} "
        f"--data-only --disable-triggers --no-owner --no-privileges | gzip > {sortie}"
    )
    subprocess.run(commande, shell=True, check=True, cwd=ROOT_DIR)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sqlite", type=Path, default=ROOT_DIR / "films2010s.sqlite")
    parser.add_argument("--annee-min", type=int, default=2015)
    parser.add_argument("--annee-max", type=int, default=2019)
    parser.add_argument("--limite", type=int, default=12000)
    parser.add_argument(
        "--sortie", type=Path, default=ROOT_DIR / "db" / "seed" / "sample_dump.sql.gz"
    )
    args = parser.parse_args()

    nb = charger_dans_postgres(args.sqlite, args.annee_min, args.annee_max, args.limite)
    print(f"{nb} films chargés dans PostgreSQL depuis {args.sqlite}.")

    exporter_dump(args.sortie)
    print(f"Dump écrit dans {args.sortie}")


if __name__ == "__main__":
    main()
