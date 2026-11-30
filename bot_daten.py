"""Zusatzdaten fuer den Bot (Musterdepot): alles, was die Rueckrechnung braucht und der Tageslauf noch nicht laedt.

Schreibt NUR in den Zusatz-Ordner (Umgebungsvariable BOT_ZUSATZ, sonst daten/bot) – nie in die Kursdatei, nie ins Tagebuch.

  1. FRED ohne Schluessel (wie umfeld.fred_laden): UNRATE, ICSA, PAYEMS, BAMLH0A0HYM2, DGS10 -> <Zusatz>/fred/<Reihe>.csv
     Achtung: FRED liefert den Hochzins-Aufschlag BAMLH0A0HYM2 nur noch fuer die letzten drei Jahre (Lizenz ICE).
  2. Kurse, die in der Kursdatei fehlen (Themen-/Anleihen-ETFs der Werteliste, frueher im Nasdaq-100 gefuehrte Aktien, die
     heute woanders gehandelt werden) -> <Zusatz>/kurse_zusatz.parquet, gleiche Art wie kurse.py (Yahoo, auto_adjust = um
     Splits und Dividenden bereinigt).
  3. Nasdaq-100-Mitgliedschaft zum jeweiligen Zeitpunkt: Wikipedia „Historical components of the Nasdaq-100“ (Tabelle
     id="changes", ab Februar 2007), von der heutigen Liste aus rueckwaerts angewendet -> <Zusatz>/nasdaq100_historie.csv

Aufruf:  python bot_daten.py            (alles)
         python bot_daten.py historie   (nur Punkt 3)
"""
import io
import json
import os
import re
import sys
import time
from pathlib import Path

import pandas as pd
import requests

import einstellungen as E

DATEN = Path(os.environ.get("BOT_DATEN", E.DATEN))
ZUSATZ = Path(os.environ.get("BOT_ZUSATZ", E.DATEN / "bot"))
FRED_REIHEN = ["UNRATE", "ICSA", "PAYEMS", "BAMLH0A0HYM2", "DGS10"]
WIKI = "https://en.wikipedia.org/w/api.php"
KOPF = {"User-Agent": "minusmitstil-dashboard/1.0 (Hobbyprojekt)"}

# Kuerzel in der Wikipedia-Tabelle -> Kuerzel der Kursreihe (dieselbe Firma, spaeter umbenannt). None = bewusst keine Kurse:
# das Kuerzel gehoert heute einer ANDEREN Firma (Monster Worldwide flog 2008 raus; MNST ist heute Monster Beverage).
# Alles, was hier nicht steht und keine Kurse hat, bleibt ohne Kurse (uebernommene/gestrichene Firmen) – nichts geraten.
ALIAS_EINTRITT = {"KFT": "MDLZ", "PCLN": "BKNG", "NWSA": "FOXA"}       # unter altem Kuerzel aufgenommen, heute Mitglied
ALIAS_KURS = {"HANS": "MNST", "FI": "FISV", "NLOK": "GEN", "MYL": "VTRS", "RIMM": "BB", "MICC": "TIGO", "UAUA": "UAL", "VIP": "VEON"}
ANDERE_FIRMA = {("MNST", "Monster Worldwide")}
# Frueher im Index, heute an der NYSE oder umbenannt: Yahoo hat die Kurse noch (geprueft 29.11.2026). Uebernommene Firmen
# (ATVI, XLNX, CELG, CERN, CTXS, MXIM, ALXN, SGEN, SPLK, ...) liefert Yahoo nicht mehr.
NACHLADEN_AKTIEN = ["AZN", "KHC", "ORCL", "TEVA", "INFY", "EXPD", "GRMN", "NCLH", "UAL", "QGEN", "PRGO", "BB"]


def fred_laden():
    ziel = ZUSATZ / "fred"
    ziel.mkdir(parents=True, exist_ok=True)
    for reihe in FRED_REIHEN:
        try:
            a = requests.get(f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={reihe}", timeout=60)
            a.raise_for_status()
            df = pd.read_csv(io.BytesIO(a.content))
            if df.shape[1] != 2 or len(df) < 100:
                raise ValueError(f"unerwartetes Format ({df.shape})")
            (ziel / f"{reihe}.csv").write_bytes(a.content)
            print(f"FRED {reihe}: {len(df)} Zeilen, {df.iloc[0, 0]} bis {df.iloc[-1, 0]}")
        except Exception as ex:
            print(f"FRED {reihe} nicht ladbar: {ex.__class__.__name__}: {ex}", file=sys.stderr)
        time.sleep(1)


def kurse_nachladen():
    import pyarrow.parquet as pq
    import yfinance as yf
    da = set(pq.read_table(DATEN / "kurse.parquet", columns=["s"]).to_pandas()["s"].unique())
    stand = pq.read_table(DATEN / "kurse.parquet", columns=["s", "datum"], filters=[("s", "==", "SPY")]).to_pandas()["datum"].max()
    liste = [e["etf"] for e in E.THEMEN_ETFS if e["etf"] not in da] + [s for s in NACHLADEN_AKTIEN if s not in da]
    teile, fehlt = [], []
    for i in range(0, len(liste), 35):
        stapel = liste[i:i + 35]
        df = yf.download(stapel, period="max", interval="1d", auto_adjust=True, group_by="ticker", threads=True, progress=False)
        for s in stapel:
            try:
                x = df[s].dropna(subset=["Close"])
            except KeyError:
                x = pd.DataFrame()
            if len(x) < 250:
                fehlt.append(s)
                continue
            x = x[["Open", "High", "Low", "Close", "Volume"]].astype("float32").copy()
            x.index = pd.to_datetime(x.index).tz_localize(None).normalize()
            x.index.name = "datum"
            x = x[x.index <= stand].reset_index()     # gleicher Datenstand wie die Kursdatei
            x.insert(0, "s", s)
            teile.append(x)
        time.sleep(E.PAUSE_SEKUNDEN)
    if teile:
        ZUSATZ.mkdir(parents=True, exist_ok=True)
        pd.concat(teile, ignore_index=True).to_parquet(ZUSATZ / "kurse_zusatz.parquet", compression="zstd")
    print(f"Kurse nachgeladen: {len(teile)} von {len(liste)}" + (f", ohne Daten: {', '.join(fehlt)}" if fehlt else ""))


def _sauber(z: str) -> str:
    z = re.sub(r"<ref[^>]*/>|<ref[^>]*>.*?</ref>", "", z, flags=re.S)
    z = re.sub(r"\[\[(?:[^\]|]*\|)?([^\]]+)\]\]", r"\1", z)
    z = re.sub(r"\{\{[^}]*\}\}", "", z)
    return " ".join(z.split())


def historie_bauen(wikitext: str | None = None) -> pd.DataFrame:
    """Zeitraeume der Mitgliedschaft: s (Kuerzel damals), name, von, bis, kurs (Kuerzel der Kursreihe oder leer)."""
    if wikitext is None:
        p = {"action": "parse", "page": "Historical_components_of_the_Nasdaq-100", "prop": "wikitext", "format": "json",
             "formatversion": "2", "redirects": "1"}
        wikitext = requests.get(WIKI, params=p, headers=KOPF, timeout=60).json()["parse"]["wikitext"]
    k = wikitext.find('id="changes"')
    if k < 0:
        raise RuntimeError("Tabelle changes nicht gefunden")
    tab = wikitext[k:wikitext.find("\n|}", k)]
    aend = []
    for zeile in [z for z in re.split(r"\n\|-[^\n]*", tab)[2:] if z.strip()]:
        c = [_sauber(x) for x in re.split(r"\n\|", "\n" + zeile.strip())[1:]]
        if len(c) != 6:
            raise RuntimeError(f"unerwartete Tabellenzeile: {c[:3]}")
        aend.append({"datum": pd.to_datetime(c[0]).strftime("%Y-%m-%d"), "zu": c[1].replace(".", "-"), "zu_name": c[2],
                     "ab": c[3].replace(".", "-"), "ab_name": c[4]})
    if len(aend) < 200:
        raise RuntimeError(f"nur {len(aend)} Aenderungen gefunden")
    heute = json.loads((DATEN / "nasdaq100.json").read_text())
    stand = heute["stand"]
    offen = {m["symbol"]: ["2099-12-31", m["name"]] for m in heute["mitglieder"]}      # Kuerzel -> [bis, Name]
    zeilen, unklar = [], []
    for z in sorted(aend, key=lambda a: a["datum"], reverse=True):                     # sorted ist stabil: Reihenfolge am selben Tag bleibt
        if z["datum"] > stand:
            continue                                                                   # Aenderung nach dem Stand der heutigen Liste
        if z["zu"]:
            s = ALIAS_EINTRITT.get(z["zu"], z["zu"])
            if s in offen:
                bis, _ = offen.pop(s)
                zeilen.append((s, z["zu_name"], z["datum"], bis))
            else:
                unklar.append(f"{z['datum']} Aufnahme {z['zu']} passt nicht zur Liste")
        if z["ab"]:
            s = ALIAS_EINTRITT.get(z["ab"], z["ab"])
            if s in offen:
                unklar.append(f"{z['datum']} Streichung {z['ab']} ist schon Mitglied")
            offen[s] = [z["datum"], z["ab_name"]]
    for s, (bis, name) in offen.items():
        zeilen.append((s, name, "1985-01-31", bis))        # vor der ersten Aenderung der Tabelle (02/2007): Beginn unbekannt
    df = pd.DataFrame(zeilen, columns=["s", "name", "von", "bis"]).sort_values(["von", "s"]).reset_index(drop=True)
    df["kurs"] = [("" if (s, n) in ANDERE_FIRMA else ALIAS_KURS.get(s, s)) for s, n in zip(df["s"], df["name"])]
    for u in unklar:
        print("Historie unklar:", u, file=sys.stderr)
    return df


def historie_schreiben():
    df = historie_bauen()
    ZUSATZ.mkdir(parents=True, exist_ok=True)
    df.to_csv(ZUSATZ / "nasdaq100_historie.csv", index=False)
    print(f"Nasdaq-100-Historie: {len(df)} Zeitraeume, {df['s'].nunique()} Kuerzel, frueheste Aenderung {df.loc[df['von'] > '1990', 'von'].min()}")


if __name__ == "__main__":
    if sys.argv[1:] == ["historie"]:
        historie_schreiben()
    else:
        fred_laden()
        kurse_nachladen()
        historie_schreiben()
