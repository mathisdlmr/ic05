"""Teste le parsing du scraper contre de vraies pages Letterboxd sauvegardées (tests/fixtures/),
sans requête réseau : la page principale, la sous-page /genres/ (thèmes) et l'endpoint de stats
/csi/.../stats/ d'un même film (Inception) capturées le même jour."""

from pathlib import Path
from unittest.mock import patch

import requests

from ic05.src.ic05.collecte.films import scraper_film

FIXTURES = Path(__file__).parent / "fixtures"

URL_FILM = "https://letterboxd.com/film/inception/"
URL_GENRES = "https://letterboxd.com/film/inception/genres/"
URL_STATS = "https://letterboxd.com/csi/film/inception/stats/"


class _FakeResponse:
    def __init__(self, text: str):
        self.text = text

    def raise_for_status(self) -> None:
        pass


def _fake_get(url, headers=None, timeout=None):
    fichiers = {
        URL_FILM: "inception_film.html",
        URL_GENRES: "inception_genres.html",
        URL_STATS: "inception_stats.html",
    }
    if url not in fichiers:
        raise AssertionError(f"URL inattendue dans le test : {url}")
    return _FakeResponse(FIXTURES.joinpath(fichiers[url]).read_text(encoding="utf-8"))


def test_scraper_film_inception():
    session = requests.Session()
    with patch.object(requests.Session, "get", side_effect=_fake_get):
        data = scraper_film(session, URL_FILM)

    assert data["titre"] == "Inception"
    assert data["annee"] == 2010
    assert set(data["pays"]) == {"UK", "USA"}
    assert data["pays_est_langue"] is False
    assert data["realisateur"] == {
        "nom_complet": "Christopher Nolan",
        "url": "https://letterboxd.com/director/christopher-nolan/",
    }
    assert set(data["genres"]) == {"Action", "Adventure", "Science Fiction"}
    assert "High speed and special ops" in data["themes"]
    assert data["note"] == 4.23
    assert data["nb_notes"] and data["nb_notes"] > 1_000_000
    assert data["vues"] and data["vues"] > 1_000_000
    assert data["likes"] and data["likes"] > 0
    assert data["fans_brut"] and "fans" in data["fans_brut"]
    assert len(data["acteurs"]) > 40
    assert {"nom_complet": "Leonardo DiCaprio", "url": "https://letterboxd.com/actor/leonardo-dicaprio/"} in data["acteurs"]
