"""Fonctions de nettoyage pures (sans effet de bord), testées unitairement dans
`tests/test_transform.py`. Séparées du chargement en base (`nettoyage.load`) pour rester
facilement testables hors base de données.
"""

from __future__ import annotations

import re

_COMPTEUR_RE = re.compile(r"([\d.,]+)\s*([kKmM]?)")


def parser_compteur(texte: str | None) -> int | None:
    """Convertit un compteur Letterboxd en entier.

    Gère les formats compacts ("4.3k" -> 4300, "1.2M" -> 1200000, "128K fans" -> 128000) ainsi
    que les nombres complets avec séparateurs de milliers ("6,088,091" -> 6088091). Remplace
    `convertK()` du scraper R d'origine, en le rendant testable et en gérant aussi les milliers
    séparés par des virgules.
    """
    if not texte:
        return None

    match = _COMPTEUR_RE.search(texte)
    if not match:
        return None

    nombre = float(match.group(1).replace(",", ""))
    suffixe = match.group(2).lower()
    if suffixe == "k":
        nombre *= 1_000
    elif suffixe == "m":
        nombre *= 1_000_000

    return int(round(nombre))


def normaliser_nom(nom: str | None) -> str | None:
    """Nettoie un nom de pays/genre/thème/personne : espaces superflus uniquement.

    Contrairement au scraper R d'origine, on ne découpe plus les noms de personnes en
    nom/prénom (voir db/schema.sql) : un nom complet est gardé tel quel, ce qui évite de
    mal ordonner les noms composés ou les particules ("Robert Downey Jr.", "Guillermo del Toro").
    """
    if nom is None:
        return None
    nettoye = re.sub(r"\s+", " ", nom).strip()
    return nettoye or None
