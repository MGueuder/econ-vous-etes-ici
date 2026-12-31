"""Met à jour data/accueil.json à partir d'Eurostat (bibliothèque standard seule)."""
import datetime
import json
import pathlib
import urllib.parse
import urllib.request

API = "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/"
FICHIER = pathlib.Path(__file__).resolve().parent.parent / "data" / "accueil.json"
# Code Eurostat -> code utilisé par la page (zone euro à 21).
ZONES = {"EA21": "ZE", "DE": "DE", "FR": "FR", "IT": "IT", "ES": "ES"}


def telecharger(jeu, **filtres):
    params = [("format", "JSON"), *filtres.items()] + [("geo", g) for g in ZONES]
    url = API + jeu + "?" + urllib.parse.urlencode(params)
    with urllib.request.urlopen(url, timeout=60) as reponse:
        return json.load(reponse)


def lire(jsonstat):
    """Convertit une réponse JSON-stat en {code pays: {période: valeur}}."""
    ids, tailles = jsonstat["id"], jsonstat["size"]
    for nom, taille in zip(ids, tailles):
        if nom not in ("geo", "time") and taille != 1:
            raise ValueError(f"dimension « {nom} » non filtrée")
    geo = jsonstat["dimension"]["geo"]["category"]["index"]
    temps = jsonstat["dimension"]["time"]["category"]["index"]
    # Indice à plat : les dimensions de taille 1 ne comptent pas.
    pas = {n: 1 for n in ids}
    for i in range(len(ids) - 2, -1, -1):
        pas[ids[i]] = pas[ids[i + 1]] * tailles[i + 1]
    valeurs = jsonstat["value"]
    return {
        g: {t: valeurs.get(str(i * pas["geo"] + j * pas["time"])) for t, j in temps.items()}
        for g, i in geo.items()
    }


def pib_nominal(brut):
    """Cumul sur 4 trimestres (milliards d'euros) et glissement annuel du trimestre."""
    absents = [g for g in ZONES if not any(v is not None for v in brut.get(g, {}).values())]
    if absents:
        raise ValueError(f"aucune donnée pour : {', '.join(absents)}")
    trimestres = sorted({t for serie in brut.values() for t in serie})
    periodes = trimestres[3:]
    valeurs, glissement = {}, {}
    for code, zone in ZONES.items():
        v = [brut[code].get(t) for t in trimestres]
        valeurs[zone] = [
            None if None in v[i - 3 : i + 1] else round(sum(v[i - 3 : i + 1]) / 1000, 1)
            for i in range(3, len(v))
        ]
        glissement[zone] = [
            None if i < 4 or not v[i] or not v[i - 4] else round(100 * (v[i] / v[i - 4] - 1), 2)
            for i in range(3, len(v))
        ]
    return {"periodes": periodes, "valeurs": valeurs, "glissement": glissement}


def serie(brut):
    """Met en forme une série telle que publiée (toutes les zones sur les mêmes périodes)."""
    absents = [g for g in ZONES if not any(v is not None for v in brut.get(g, {}).values())]
    if absents:
        raise ValueError(f"aucune donnée pour : {', '.join(absents)}")
    periodes = sorted({t for s in brut.values() for t, v in s.items() if v is not None})
    return {
        "periodes": periodes,
        "valeurs": {zone: [brut[code].get(t) for t in periodes] for code, zone in ZONES.items()},
    }


# identifiant de la tuile : (jeu Eurostat, filtres, mise en forme)
SERIES = {
    "pib": ("namq_10_gdp", dict(freq="Q", unit="CLV_PCH_SM", s_adj="SCA",
            na_item="B1GQ", sinceTimePeriod="2005-Q1"), serie),
    "pib_nominal": ("namq_10_gdp", dict(freq="Q", unit="CP_MEUR", s_adj="SCA",
                    na_item="B1GQ", sinceTimePeriod="2004-Q1"), pib_nominal),
    "ipch": ("prc_hicp_minr", dict(freq="M", unit="RCH_A", coicop18="TOTAL",
             sinceTimePeriod="2005-01"), serie),
    "esi": ("ei_bssi_m_r2", dict(freq="M", indic="BS-ESI-I", s_adj="SA",
            sinceTimePeriod="2005-01"), serie),
    "dette": ("gov_10q_ggdebt", dict(freq="Q", unit="PC_GDP", sector="S13",
              na_item="GD", sinceTimePeriod="2005-Q1"), serie),
    "chomage": ("une_rt_m", dict(freq="M", unit="PC_ACT", s_adj="SA", age="TOTAL",
                sex="T", sinceTimePeriod="2005-01"), serie),
}


def main():
    donnees = json.loads(FICHIER.read_text(encoding="utf-8"))
    tuiles = {i["id"]: i for i in donnees["indicateurs"]}
    for nom, (jeu, filtres, mettre_en_forme) in SERIES.items():
        try:
            tuiles[nom].update(mettre_en_forme(lire(telecharger(jeu, **filtres))))
        except Exception as erreur:
            # Rien n'est écrit si une série échoue : le site garde ses dernières données.
            raise SystemExit(f"Échec de la série « {nom} » ({jeu}) : {erreur}")
        print(nom, "->", tuiles[nom]["periodes"][-1])
    donnees["mis_a_jour"] = datetime.date.today().isoformat()
    FICHIER.write_text(json.dumps(donnees, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
