"""Scraping du détail d'un film Letterboxd.

Le scraper R d'origine (legacy/scrappers_R/scrapperFilms.R) pilotait un navigateur Selenium sur
*chaque* page de film pour lire les statistiques (vues/likes/fans), en plus de xpath fragiles pour
le reste. En inspectant le HTML actuel, il s'avère que :

* Le bloc `<script type="application/ld+json">` de la page contient déjà le titre, l'année, le
  réalisateur, les genres, le(s) pays d'origine, le casting complet et la note agrégée
  (`aggregateRating`) - un simple `requests.get` suffit, pas besoin de navigateur.
* Les vues et les likes sont exposés par un endpoint JSON/HTML statique
  (`/csi/film/<slug>/stats/`, le "CSI" que la page charge normalement en JS) avec le nombre exact
  dans l'attribut `aria-label`.
* Le nombre de fans n'est disponible qu'en format compact ("128K fans") dans la page principale,
  comme dans la version originale.
* Les thèmes (distincts des genres) ne sont eux disponibles que sur la sous-page
  `/film/<slug>/genres/`.

Résultat : la collecte du détail d'un film ne nécessite plus Selenium du tout, seulement 3 requêtes
HTTP simples (page principale, stats, genres/thèmes).
"""

from __future__ import annotations

import json
import logging
import re
import time
from typing import Any

import requests
from bs4 import BeautifulSoup

from ic05.src.ic05 import config
from ic05.src.ic05.db import get_connection

LOGGER = logging.getLogger(__name__)

HEADERS = {"User-Agent": config.USER_AGENT}
TIMEOUT = 20


def _get(session: requests.Session, url: str) -> BeautifulSoup:
    resp = session.get(url, headers=HEADERS, timeout=TIMEOUT)
    resp.raise_for_status()
    return BeautifulSoup(resp.text, "lxml")


def _slug(url: str) -> str:
    return url.rstrip("/").rsplit("/", 1)[-1]


def _parse_json_ld(soup: BeautifulSoup) -> dict[str, Any]:
    tag = soup.find("script", attrs={"type": "application/ld+json"})
    if tag is None or not tag.string:
        return {}
    raw = tag.string.strip()
    raw = re.sub(r"^/\*\s*<!\[CDATA\[\s*\*/", "", raw)
    raw = re.sub(r"/\*\s*\]\]>\s*\*/$", "", raw)
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        LOGGER.warning("JSON-LD illisible")
        return {}


def _parse_fans(soup: BeautifulSoup) -> str | None:
    lien = soup.select_one("a[href$='/fans/'].accessory")
    if lien is None:
        return None
    return lien.get_text(strip=True)  # ex: "128K fans"


def _parse_pays_fallback(soup: BeautifulSoup) -> tuple[list[str], bool]:
    """Repli utilisé quand le JSON-LD ne donne pas `countryOfOrigin` : on lit l'onglet
    "Details" (toujours présent dans le HTML, même si affiché en JS) et, à défaut de pays, on
    retombe sur la langue principale - même logique que le scraper R d'origine."""
    for h3 in soup.select("#tab-panel-details h3"):
        if h3.get_text(strip=True) == "Countries":
            noms = [a.get_text(strip=True) for a in h3.find_next_sibling("div").select("a")]
            if noms:
                return noms, False

    for h3 in soup.select("#tab-panel-details h3"):
        if h3.get_text(strip=True) == "Primary Language":
            noms = [a.get_text(strip=True) for a in h3.find_next_sibling("div").select("a")]
            if noms:
                return noms, True

    return [], False


def _parse_themes(session: requests.Session, url: str) -> list[str]:
    soup = _get(session, url.rstrip("/") + "/genres/")
    return [a.get_text(strip=True) for a in soup.select("a[href^='/films/theme/']")]


def _parse_stats(session: requests.Session, slug: str) -> dict[str, int | None]:
    resp = session.get(
        f"https://letterboxd.com/csi/film/{slug}/stats/", headers=HEADERS, timeout=TIMEOUT
    )
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "lxml")

    def _nombre(selector: str) -> int | None:
        el = soup.select_one(selector)
        if el is None or not el.get("aria-label"):
            return None
        match = re.search(r"([\d,]+)", el["aria-label"])
        return int(match.group(1).replace(",", "")) if match else None

    return {
        "vues": _nombre(".production-statistic.-watches"),
        "likes": _nombre(".production-statistic.-likes"),
    }


def scraper_film(session: requests.Session, url: str) -> dict[str, Any]:
    """Récupère toutes les informations disponibles pour un film et les renvoie sous forme de
    dict JSON-sérialisable brut (pas encore nettoyé/normalisé, voir `ic05.nettoyage`)."""
    soup = _get(session, url)
    data_ld = _parse_json_ld(soup)
    slug = _slug(url)

    pays = [c["name"] for c in data_ld.get("countryOfOrigin", []) if c.get("name")]
    pays_est_langue = False
    if not pays:
        pays, pays_est_langue = _parse_pays_fallback(soup)

    directeurs = data_ld.get("director") or []
    realisateur = directeurs[0] if directeurs else None

    annee = None
    date_creation = data_ld.get("dateCreated")
    if date_creation:
        annee = int(str(date_creation)[:4])

    rating = data_ld.get("aggregateRating") or {}

    return {
        "url": url,
        "titre": data_ld.get("name") or "",
        "annee": annee,
        "pays": pays,
        "pays_est_langue": pays_est_langue,
        "realisateur": (
            {"nom_complet": realisateur["name"], "url": realisateur.get("sameAs")}
            if realisateur
            else None
        ),
        "genres": data_ld.get("genre") or [],
        "themes": _parse_themes(session, url),
        "acteurs": [
            {"nom_complet": a["name"], "url": a.get("sameAs")}
            for a in (data_ld.get("actor") or [])
            if a.get("name")
        ],
        "note": rating.get("ratingValue"),
        "nb_notes": rating.get("ratingCount"),
        "fans_brut": _parse_fans(soup),  # format compact ("128K fans"), converti en nettoyage
        **_parse_stats(session, slug),
    }


def _ecrire_json(data: dict[str, Any]) -> None:
    config.DATA_RAW_DIR.mkdir(parents=True, exist_ok=True)
    chemin = config.DATA_RAW_DIR / f"{_slug(data['url'])}.json"
    chemin.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def collecter_films(limite: int | None = None) -> tuple[int, int]:
    """Scrape le détail de tous les films en attente dans `liens_films` (statut 'a_traiter').

    Idempotent et reprenable : chaque film scrappé avec succès passe au statut 'ok' et n'est
    plus repris ; en cas d'erreur il passe à 'erreur' et pourra être ré-essayé manuellement en
    remettant son statut à 'a_traiter'. Retourne (nb_ok, nb_erreurs).
    """
    query = "SELECT id, url FROM liens_films WHERE statut = 'a_traiter' ORDER BY id"
    params: tuple = ()
    if limite is not None:
        query += " LIMIT %s"
        params = (limite,)

    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(query, params)
        rows = cur.fetchall()

    session = requests.Session()
    ok = erreurs = 0
    for lien_id, url in rows:
        try:
            data = scraper_film(session, url)
            _ecrire_json(data)
            statut = "ok"
            ok += 1
        except Exception:
            LOGGER.exception("Échec du scraping de %s", url)
            statut = "erreur"
            erreurs += 1

        with get_connection() as conn, conn.cursor() as cur:
            cur.execute("UPDATE liens_films SET statut = %s WHERE id = %s", (statut, lien_id))

        time.sleep(config.SCRAPE_DELAY)

    LOGGER.info("Collecte terminée : %d films OK, %d erreurs", ok, erreurs)
    return ok, erreurs
