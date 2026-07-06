"""Configuration centralisée : lit .env (à la racine du repo) et expose des constantes typées."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parents[2]
load_dotenv(ROOT_DIR / ".env")

DB_HOST = os.getenv("IC05_DB_HOST", "localhost")
DB_PORT = int(os.getenv("POSTGRES_PORT", "5432"))
DB_NAME = os.getenv("POSTGRES_DB", "ic05")
DB_USER = os.getenv("POSTGRES_USER", "ic05")
DB_PASSWORD = os.getenv("POSTGRES_PASSWORD", "ic05")

SCRAPE_DELAY = float(os.getenv("IC05_SCRAPE_DELAY", "1.5"))

# Letterboxd sert une page d'erreur Cloudflare aux clients HTTP sans User-Agent de navigateur.
USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/125.0 Safari/537.36"
)

DATA_RAW_DIR = ROOT_DIR / "data" / "raw" / "films"
OUTPUT_FIGURES_DIR = ROOT_DIR / "output" / "figures"
OUTPUT_NETWORK_DIR = ROOT_DIR / "output" / "network"

DB_DSN = f"postgresql+psycopg2://{DB_USER}:{DB_PASSWORD}@{DB_HOST}:{DB_PORT}/{DB_NAME}"
