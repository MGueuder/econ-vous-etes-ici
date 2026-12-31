"""Met à jour data/accueil.json à partir d'Eurostat et de la BCE (bibliothèque standard seule)."""
import csv
import datetime
import io
import json
import pathlib
import urllib.parse
import urllib.request

API = "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/"
API_BCE = "https://data-api.ecb.europa.eu/service/data/"
# Code BCE -> code utilisé par la page.
ZONES_BCE = {"U2": "ZE", "DE": "DE", "FR": "FR", "IT": "IT", "ES": "ES"}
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


def pib_habitant(brut):
    """PIB réel par habitant : somme de 4 trimestres (euros de 2020) et variation sur un an."""
    absents = [g for g in ZONES if not any(v is not None for v in brut.get(g, {}).values())]
    if absents:
        raise ValueError(f"aucune donnée pour : {', '.join(absents)}")
    trimestres = sorted({t for s in brut.values() for t, v in s.items() if v is not None})
    cumuls = {}
    for code, zone in ZONES.items():
        v = [brut[code].get(t) for t in trimestres]
        cumuls[zone] = [
            None if None in v[i - 3 : i + 1] else round(sum(v[i - 3 : i + 1]))
            for i in range(3, len(v))
        ]
    glissement = {
        zone: [
            None if i < 4 or not c[i] or not c[i - 4] else round(100 * (c[i] / c[i - 4] - 1), 2)
            for i in range(len(c))
        ]
        for zone, c in cumuls.items()
    }
    return {"periodes": trimestres[3:], "valeurs": cumuls, "glissement": glissement}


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


def telecharger_bce(flux, cle):
    """Série BCE au format CSV ; « {zones} » dans la clé désigne les cinq zones."""
    url = f"{API_BCE}{flux}/{cle.format(zones='+'.join(ZONES_BCE))}?startPeriod=2005-01&format=csvdata"
    with urllib.request.urlopen(url, timeout=120) as reponse:
        return reponse.read().decode("utf-8-sig")


def lire_bce(texte):
    """Convertit le CSV de la BCE en {code zone: {période: valeur}}."""
    brut = {}
    for ligne in csv.DictReader(io.StringIO(texte)):
        if ligne["OBS_VALUE"] not in ("", "NaN"):
            brut.setdefault(ligne["REF_AREA"], {})[ligne["TIME_PERIOD"]] = float(ligne["OBS_VALUE"])
    return brut


def moyennes_mensuelles(brut, mois_courant):
    """Moyenne des valeurs quotidiennes, sans le mois en cours (incomplet)."""
    resultat = {}
    for zone, jours in brut.items():
        mois = {}
        for jour, valeur in jours.items():
            if jour[:7] < mois_courant:
                mois.setdefault(jour[:7], []).append(valeur)
        resultat[zone] = {m: round(sum(v) / len(v), 4) for m, v in mois.items()}
    return resultat


def serie_bce(brut):
    absents = [z for z in ZONES_BCE if not brut.get(z)]
    if absents:
        raise ValueError(f"aucune donnée pour : {', '.join(absents)}")
    periodes = sorted({t for s in brut.values() for t in s})
    return {
        "periodes": periodes,
        "valeurs": {zone: [brut[code].get(t) for t in periodes] for code, zone in ZONES_BCE.items()},
    }


# identifiant de la tuile : (flux BCE, clé de série)
SERIES_BCE = {
    "taux10": ("IRS", "M.{zones}.L.L40.CI.0000.EUR.N.Z"),
    "credit": ("BSI", "M.{zones}.N.A.A20T.A.I.U2.2240.Z01.A"),
    "ciss": ("CISS", "D.{zones}.Z0Z.4F.EC.SS_CIN.IDX"),
}


# identifiant de la tuile : (jeu Eurostat, filtres, mise en forme)
SERIES = {
    "pib": ("namq_10_gdp", dict(freq="Q", unit="CLV_PCH_SM", s_adj="SCA",
            na_item="B1GQ", sinceTimePeriod="2005-Q1"), serie),
    "pib_nominal": ("namq_10_gdp", dict(freq="Q", unit="CP_MEUR", s_adj="SCA",
                    na_item="B1GQ", sinceTimePeriod="2004-Q1"), pib_nominal),
    "pib_hab": ("namq_10_pc", dict(freq="Q", unit="CLV20_EUR_HAB", s_adj="NSA",
                na_item="B1GQ", sinceTimePeriod="2004-Q1"), pib_habitant),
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
    mois_courant = datetime.date.today().isoformat()[:7]
    for nom, (flux, cle) in SERIES_BCE.items():
        try:
            brut = lire_bce(telecharger_bce(flux, cle))
            if flux == "CISS":
                brut = moyennes_mensuelles(brut, mois_courant)
            tuiles[nom].update(serie_bce(brut))
        except Exception as erreur:
            raise SystemExit(f"Échec de la série « {nom} » (BCE {flux}) : {erreur}")
        print(nom, "->", tuiles[nom]["periodes"][-1])
    donnees["mis_a_jour"] = datetime.date.today().isoformat()
    FICHIER.write_text(json.dumps(donnees, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
