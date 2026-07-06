"""Collecte des liens de films par décennie depuis le catalogue Letterboxd.

Contrairement aux pages de film (voir `collecte.films`), la grille de posters du catalogue
(`/films/decade/<decennie>/...`) est peuplée côté client par un composant React : un simple GET
HTTP renvoie une page vide de tout lien `/film/...`. Cette étape a donc encore besoin d'un
navigateur piloté par Selenium, comme le faisait le scraper R d'origine
(legacy/scrappers_R/scraperLienFilms.R) - mais en naviguant directement par numéro de page dans
l'URL plutôt qu'en cliquant sur le bouton "Next", ce qui simplifie beaucoup la boucle.
"""

from __future__ import annotations

import logging
import time

from selenium import webdriver
from selenium.common.exceptions import TimeoutException
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

from ic05.src.ic05 import config
from ic05.src.ic05.db import get_connection

LOGGER = logging.getLogger(__name__)

CATALOG_URL = "https://letterboxd.com/films/decade/{decennie}/by/release-earliest/page/{page}/"
POSTER_SELECTOR = "[data-item-link^='/film/']"


def _build_driver(headless: bool = True) -> webdriver.Chrome:
    options = Options()
    if headless:
        options.add_argument("--headless=new")
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")
    options.add_argument("--window-size=1280,2000")
    return webdriver.Chrome(options=options)


def _liens_page(driver: webdriver.Chrome, decennie: str, page: int) -> list[str]:
    driver.get(CATALOG_URL.format(decennie=decennie, page=page))
    try:
        WebDriverWait(driver, 15).until(
            EC.presence_of_element_located((By.CSS_SELECTOR, POSTER_SELECTOR))
        )
    except TimeoutException:
        return []

    elements = driver.find_elements(By.CSS_SELECTOR, POSTER_SELECTOR)
    liens = {el.get_attribute("data-item-link") for el in elements}
    return sorted(lien for lien in liens if lien)


def collecter_liens(
    decennie: str,
    page_debut: int = 1,
    page_fin: int | None = None,
    headless: bool = True,
) -> int:
    """Insère dans `liens_films` les URLs de films d'une décennie (idempotent).

    Retourne le nombre de nouveaux liens effectivement insérés (les doublons, déjà connus
    d'un run précédent, sont ignorés grâce à la contrainte UNIQUE(url)).
    """
    driver = _build_driver(headless=headless)
    total_inseres = 0
    try:
        page = page_debut
        while page_fin is None or page <= page_fin:
            liens = _liens_page(driver, decennie, page)
            if not liens:
                LOGGER.info("Page %s vide : fin du catalogue pour %s", page, decennie)
                break

            with get_connection() as conn, conn.cursor() as cur:
                for lien in liens:
                    url = f"https://letterboxd.com{lien}"
                    cur.execute(
                        "INSERT INTO liens_films (decennie, url) VALUES (%s, %s) "
                        "ON CONFLICT (url) DO NOTHING",
                        (decennie, url),
                    )
                    total_inseres += cur.rowcount

            LOGGER.info("%s page %s : %d films trouvés", decennie, page, len(liens))
            page += 1
            time.sleep(config.SCRAPE_DELAY)
    finally:
        driver.quit()

    return total_inseres
