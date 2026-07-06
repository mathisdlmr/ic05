from ic05.src.ic05.nettoyage.transform import normaliser_nom, parser_compteur


def test_parser_compteur_compact_k():
    assert parser_compteur("4.3k") == 4300


def test_parser_compteur_compact_m():
    assert parser_compteur("1.2M") == 1_200_000


def test_parser_compteur_avec_texte():
    assert parser_compteur("128K fans") == 128_000


def test_parser_compteur_milliers_avec_virgules():
    assert parser_compteur("6,088,091") == 6_088_091


def test_parser_compteur_entier_simple():
    assert parser_compteur("42") == 42


def test_parser_compteur_absent():
    assert parser_compteur(None) is None
    assert parser_compteur("") is None
    assert parser_compteur("aucune donnée") is None


def test_normaliser_nom_espaces_superflus():
    assert normaliser_nom("  Robert   Downey Jr.  ") == "Robert Downey Jr."


def test_normaliser_nom_vide_ou_none():
    assert normaliser_nom("   ") is None
    assert normaliser_nom(None) is None
