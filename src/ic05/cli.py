"""Interface en ligne de commande du pipeline : `ic05 <sous-commande>` (voir aussi le Makefile,
qui expose les mêmes étapes via `make scrape-liens`, `make nettoyer`, `make analyser`, etc.)."""

from __future__ import annotations

import argparse
import json
import logging

from ic05.src.ic05.analyse import reseau, stats_genres, stats_notoriete, stats_pays

LOGGER = logging.getLogger("ic05")


def _cmd_collecte_liens(args: argparse.Namespace) -> None:
    from ic05.src.ic05.collecte.links import collecter_liens

    total = collecter_liens(
        args.decennie,
        page_debut=args.page_debut,
        page_fin=args.page_fin,
        headless=not args.no_headless,
    )
    print(f"{total} nouveaux liens insérés pour la décennie {args.decennie}.")


def _cmd_collecte_films(args: argparse.Namespace) -> None:
    from ic05.src.ic05.collecte.films import collecter_films

    ok, erreurs = collecter_films(limite=args.limite)
    print(f"{ok} films collectés, {erreurs} erreurs.")


def _cmd_nettoyer(args: argparse.Namespace) -> None:
    from ic05.src.ic05.nettoyage.load import charger_repertoire

    nb = charger_repertoire()
    print(f"{nb} films chargés dans PostgreSQL.")


def _cmd_analyser(args: argparse.Namespace) -> None:
    from ic05.src.ic05 import config
    from ic05.src.ic05.analyse import stats_temporel

    modules = {
        "temporel": stats_temporel,
        "notoriete": stats_notoriete,
        "pays": stats_pays,
        "genres": stats_genres,
        "reseau": reseau,
    }

    resultats = {}
    for nom, module in modules.items():
        print(f"--- Analyse : {nom} ---")
        resultats[nom] = module.executer()

    chemin = config.OUTPUT_FIGURES_DIR.parent / "resultats.json"
    chemin.write_text(
        json.dumps(resultats, indent=2, ensure_ascii=False, default=str), encoding="utf-8"
    )
    print(f"\nFigures et graphes dans {config.OUTPUT_FIGURES_DIR.parent}")
    print(f"Résultats chiffrés complets dans {chemin}")


def main() -> None:
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )

    parser = argparse.ArgumentParser(
        prog="ic05", description="Pipeline collecte / nettoyage / analyse Letterboxd (UV IC05)"
    )
    sous_commandes = parser.add_subparsers(dest="commande", required=True)

    p_liens = sous_commandes.add_parser(
        "collecte-liens", help="Collecte les liens de films d'une décennie du catalogue"
    )
    p_liens.add_argument("--decennie", required=True, choices=["2000s", "2010s", "2020s"])
    p_liens.add_argument("--page-debut", type=int, default=1)
    p_liens.add_argument("--page-fin", type=int, default=None)
    p_liens.add_argument(
        "--no-headless", action="store_true", help="Affiche le navigateur (utile pour déboguer)"
    )
    p_liens.set_defaults(func=_cmd_collecte_liens)

    p_films = sous_commandes.add_parser(
        "collecte-films", help="Scrape le détail des films en attente (statut 'a_traiter')"
    )
    p_films.add_argument("--limite", type=int, default=None, help="Nombre maximum de films à traiter")
    p_films.set_defaults(func=_cmd_collecte_films)

    p_nettoyer = sous_commandes.add_parser(
        "nettoyer", help="Charge les fichiers JSON bruts (data/raw/films/) dans PostgreSQL"
    )
    p_nettoyer.set_defaults(func=_cmd_nettoyer)

    p_analyser = sous_commandes.add_parser(
        "analyser", help="Lance toutes les analyses statistiques et réseau"
    )
    p_analyser.set_defaults(func=_cmd_analyser)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
