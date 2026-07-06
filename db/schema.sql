-- Schéma PostgreSQL du projet IC05.
-- Corrige plusieurs défauts du schéma SQLite original (legacy/bdd_original.sql) :
--   * contraintes UNIQUE sur les entités nommées -> plus besoin de dédoublonnage a posteriori
--     (voir legacy/sgbd_python/rangementBdd.py, qui n'existe plus)
--   * un seul champ `nom_complet` pour les personnes, plutôt qu'un split nom/prénom qui stockait
--     en fait le premier *mot* du nom comme "nom" (cassé pour "Robert Downey Jr." par ex.)
--   * pays modélisé en relation many-to-many `film_pays` (un film peut avoir plusieurs pays de
--     production, comme le donne l'API Letterboxd), avec traçabilité du cas "pays déduit de la
--     langue" faute de mieux
--   * table de staging liens_films pour découpler collecte et chargement

CREATE TABLE IF NOT EXISTS pays (
    id   SERIAL PRIMARY KEY,
    nom  VARCHAR(64) NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS realisateurs (
    id          SERIAL PRIMARY KEY,
    nom_complet VARCHAR(128) NOT NULL UNIQUE,
    page_url    TEXT
);

CREATE TABLE IF NOT EXISTS acteurs (
    id          SERIAL PRIMARY KEY,
    nom_complet VARCHAR(128) NOT NULL UNIQUE,
    page_url    TEXT
);

CREATE TABLE IF NOT EXISTS genres (
    id  SERIAL PRIMARY KEY,
    nom VARCHAR(64) NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS themes (
    id  SERIAL PRIMARY KEY,
    nom VARCHAR(128) NOT NULL UNIQUE
);

-- Letterboxd n'expose pas d'identifiant numérique de film dans le HTML public (contrairement à
-- ce que laissait supposer le schéma original, qui réutilisait en fait un simple compteur
-- d'insertion `LiensFilms.id`). On identifie donc chaque film par son `url` (slug), unique,
-- et `id` redevient un SERIAL classique. ON CONFLICT (url) rend le chargement idempotent.
CREATE TABLE IF NOT EXISTS films (
    id               SERIAL PRIMARY KEY,
    url              TEXT NOT NULL UNIQUE,
    titre            VARCHAR(256) NOT NULL,
    annee            SMALLINT,
    realisateur_id   INTEGER REFERENCES realisateurs(id),
    note             NUMERIC(3, 2),
    nb_notes         INTEGER,
    vues             BIGINT,
    fans             INTEGER,
    likes            INTEGER,
    scrape_ts        TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS film_genres (
    film_id  INTEGER REFERENCES films(id) ON DELETE CASCADE,
    genre_id INTEGER REFERENCES genres(id) ON DELETE CASCADE,
    PRIMARY KEY (film_id, genre_id)
);

CREATE TABLE IF NOT EXISTS film_themes (
    film_id  INTEGER REFERENCES films(id) ON DELETE CASCADE,
    theme_id INTEGER REFERENCES themes(id) ON DELETE CASCADE,
    PRIMARY KEY (film_id, theme_id)
);

-- Un film peut avoir plusieurs pays de production (ex: Inception -> UK + USA).
-- est_langue = TRUE quand aucun pays n'était renseigné et qu'on est retombé sur la langue
-- principale du film comme approximation (limite déjà documentée dans le rapport original).
CREATE TABLE IF NOT EXISTS film_pays (
    film_id    INTEGER REFERENCES films(id) ON DELETE CASCADE,
    pays_id    INTEGER REFERENCES pays(id) ON DELETE CASCADE,
    est_langue BOOLEAN NOT NULL DEFAULT FALSE,
    PRIMARY KEY (film_id, pays_id)
);

CREATE TABLE IF NOT EXISTS jouer (
    film_id   INTEGER REFERENCES films(id) ON DELETE CASCADE,
    acteur_id INTEGER REFERENCES acteurs(id) ON DELETE CASCADE,
    PRIMARY KEY (film_id, acteur_id)
);

-- Staging : liens collectés par la phase "collecte", avant le scraping détaillé de chaque film.
CREATE TABLE IF NOT EXISTS liens_films (
    id        SERIAL PRIMARY KEY,
    decennie  VARCHAR(8) NOT NULL,
    url       TEXT NOT NULL UNIQUE,
    statut    VARCHAR(16) NOT NULL DEFAULT 'a_traiter'
              CHECK (statut IN ('a_traiter', 'ok', 'erreur'))
);

CREATE INDEX IF NOT EXISTS idx_films_annee ON films(annee);
CREATE INDEX IF NOT EXISTS idx_films_realisateur ON films(realisateur_id);
CREATE INDEX IF NOT EXISTS idx_film_pays_pays ON film_pays(pays_id);
CREATE INDEX IF NOT EXISTS idx_jouer_acteur ON jouer(acteur_id);
CREATE INDEX IF NOT EXISTS idx_film_genres_genre ON film_genres(genre_id);
CREATE INDEX IF NOT EXISTS idx_film_themes_theme ON film_themes(theme_id);
CREATE INDEX IF NOT EXISTS idx_liens_films_statut ON liens_films(statut);

-- ---------------------------------------------------------------------------
-- Vues : reprise des vues historiques (legacy/sgbd_python/views.txt) + nouvelles
-- ---------------------------------------------------------------------------

CREATE OR REPLACE VIEW v_themes_plus_communs AS
SELECT t.nom AS theme, COUNT(ft.film_id) AS nb_films
FROM themes t
JOIN film_themes ft ON ft.theme_id = t.id
GROUP BY t.nom
ORDER BY nb_films DESC;

CREATE OR REPLACE VIEW v_genres_meilleure_note AS
SELECT g.nom AS genre, AVG(f.note) AS note_moyenne, COUNT(*) AS nb_films
FROM genres g
JOIN film_genres fg ON fg.genre_id = g.id
JOIN films f ON f.id = fg.film_id
WHERE f.note IS NOT NULL
GROUP BY g.nom
ORDER BY note_moyenne DESC;

CREATE OR REPLACE VIEW v_proportion_genres_par_annee AS
SELECT
    f.annee,
    g.nom AS genre,
    COUNT(*)::NUMERIC * 100.0 / SUM(COUNT(*)) OVER (PARTITION BY f.annee) AS proportion
FROM films f
JOIN film_genres fg ON fg.film_id = f.id
JOIN genres g ON g.id = fg.genre_id
WHERE f.annee IS NOT NULL
GROUP BY f.annee, g.nom
ORDER BY f.annee, proportion DESC;

CREATE OR REPLACE VIEW v_realisateurs_prolifiques AS
SELECT r.id, r.nom_complet AS realisateur, COUNT(f.id) AS nb_films,
       AVG(f.note) AS note_moyenne
FROM realisateurs r
JOIN films f ON f.realisateur_id = r.id
GROUP BY r.id
ORDER BY nb_films DESC;

CREATE OR REPLACE VIEW v_notes_par_pays AS
SELECT p.nom AS pays, AVG(f.note) AS note_moyenne, AVG(f.vues) AS vues_moyennes,
       COUNT(*) AS nb_films
FROM films f
JOIN film_pays fp ON fp.film_id = f.id
JOIN pays p ON p.id = fp.pays_id
WHERE f.note IS NOT NULL
GROUP BY p.nom
ORDER BY note_moyenne DESC;

CREATE OR REPLACE VIEW v_note_moyenne_acteur AS
SELECT a.id, a.nom_complet AS acteur,
       AVG(f.note) AS note_moyenne, AVG(f.vues) AS vues_moyennes, COUNT(f.id) AS nb_films
FROM acteurs a
JOIN jouer j ON j.acteur_id = a.id
JOIN films f ON f.id = j.film_id
WHERE f.note IS NOT NULL
GROUP BY a.id
HAVING COUNT(f.id) > 5
ORDER BY note_moyenne DESC;

-- Nouvelles vues, absentes du projet original -------------------------------

-- Évolution temporelle : volume, note, vues et engagement (nb de votants) par année.
CREATE OR REPLACE VIEW v_evolution_temporelle AS
SELECT annee,
       COUNT(*) AS nb_films,
       AVG(note) AS note_moyenne,
       AVG(vues) AS vues_moyennes,
       AVG(nb_notes) AS engagement_moyen
FROM films
WHERE annee IS NOT NULL
GROUP BY annee
ORDER BY annee;

-- Ratio fans/likes rapporté aux vues : repère les "films cultes" (peu vus mais très appréciés
-- de ceux qui les ont vus) par opposition aux blockbusters (beaucoup vus, ratio plus faible).
CREATE OR REPLACE VIEW v_ratio_fandom AS
SELECT id, titre, annee, vues, fans, likes,
       CASE WHEN vues > 0 THEN fans::NUMERIC / vues ELSE NULL END AS ratio_fans_vues,
       CASE WHEN vues > 0 THEN likes::NUMERIC / vues ELSE NULL END AS ratio_likes_vues
FROM films
WHERE vues IS NOT NULL AND vues > 0;

-- Table croisée genre x pays (support de la heatmap interactive de analyse/stats_genres.py).
CREATE OR REPLACE VIEW v_genre_pays AS
SELECT p.nom AS pays, g.nom AS genre, COUNT(*) AS nb_films, AVG(f.note) AS note_moyenne
FROM films f
JOIN film_pays fp ON fp.film_id = f.id
JOIN pays p ON p.id = fp.pays_id
JOIN film_genres fg ON fg.film_id = f.id
JOIN genres g ON g.id = fg.genre_id
WHERE f.note IS NOT NULL
GROUP BY p.nom, g.nom;
