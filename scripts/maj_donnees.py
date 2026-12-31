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


def main():
    donnees = json.loads(FICHIER.read_text(encoding="utf-8"))
    brut = lire(telecharger(
        "namq_10_gdp", freq="Q", unit="CP_MEUR", s_adj="SCA",
        na_item="B1GQ", sinceTimePeriod="2004-Q1",
    ))
    indicateur = next(i for i in donnees["indicateurs"] if i["id"] == "pib_nominal")
    indicateur.update(pib_nominal(brut))
    donnees["mis_a_jour"] = datetime.date.today().isoformat()
    FICHIER.write_text(json.dumps(donnees, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
