"""Wechselkurse der Gruppe „Währungen“ (Wunsch Marc 22.12.2026) aus den Euro-Referenzkursen der Europäischen Zentralbank.

Quelle: https://www.ecb.europa.eu/stats/eurofxref/eurofxref-hist.zip – alle Bankarbeitstage seit dem 04.01.1999, amtlich und
frei nutzbar (Quelle nennen). Die Kurse von Yahoo taugen dafür nicht: am 22.12.2026 geprüft, dort stehen einzelne Fehlkurse
(z. B. Euro/Dollar am 08.12.2008 um 17 % daneben, Yen/Euro am 28.10.2016 um das 98-Fache). Nur der Dollar-Index (DXY)
kommt von Yahoo (DX-Y.NYB, seit 1971, ohne Auffälligkeit); ihn führt die EZB nicht.

Die EZB nennt einen Kurs je Tag (gegen 14:15 Uhr ermittelt), keine Tageshochs und -tiefs. Für die Kerzen gilt deshalb:
Eröffnung = Referenzkurs des Vortags, Schluss = Referenzkurs des Tages, Hoch und Tief = der größere bzw. kleinere davon.
Volumen gibt es nicht (0). Zinsen auf Guthaben in der Währung sind in keinem dieser Kurse enthalten.

Speicher: daten/fred/ezb_referenzkurse.csv. Absicht: Dieser Ordner wird online schon zwischengespeichert. Ein neuer Pfad in der
Liste des Zwischenspeichers würde ihn als Ganzes ungültig machen (alle Kurse müssten neu geladen werden).
Scheitert der Abruf, bleibt die vorhandene Datei; ohne Datei fehlen die Währungen, alles andere läuft weiter.
Aufruf: python devisen.py
"""
import io
import re
import sys
import time
import zipfile
import pandas as pd
import requests

import einstellungen as E

URL = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-hist.zip"
DATEI = E.DATEN / "fred" / "ezb_referenzkurse.csv"
_TABELLE: pd.DataFrame | None = None


def laden() -> bool:
    """Holt die ganze Tabelle neu (rund 600 KB). True, wenn eine neue Datei geschrieben wurde."""
    for versuch in range(3):
        try:
            a = requests.get(URL, timeout=60)
            a.raise_for_status()
            with zipfile.ZipFile(io.BytesIO(a.content)) as z:
                d = pd.read_csv(z.open(z.namelist()[0]), index_col=0, parse_dates=True, na_values=["N/A"])
            d = d.loc[:, [c for c in d.columns if re.fullmatch(r"[A-Z]{3}", str(c))]].apply(pd.to_numeric, errors="coerce").sort_index()
            alt = tabelle()
            if len(d) < 5000 or not set(brauche()) <= set(d.columns) or (alt is not None and d.index[-1] < alt.index[-1]):
                raise ValueError(f"unerwartetes Format oder verkürzt ({d.shape}, bis {d.index[-1].date()})")
            DATEI.parent.mkdir(parents=True, exist_ok=True)
            tmp = DATEI.with_suffix(".tmp"); d[brauche()].to_csv(tmp); tmp.replace(DATEI)
            global _TABELLE
            _TABELLE = None
            return True
        except Exception as ex:
            print(f"EZB-Referenzkurse: Versuch {versuch + 1} gescheitert ({ex.__class__.__name__}: {ex})", file=sys.stderr)
            time.sleep(4 * (versuch + 1))
    return False


def brauche() -> list[str]:
    return sorted({w["ezb"] for w in E.WAEHRUNGEN if w.get("ezb")})


def tabelle() -> pd.DataFrame | None:
    """Einheiten je Euro, täglich."""
    global _TABELLE
    if _TABELLE is None and DATEI.exists():
        _TABELLE = pd.read_csv(DATEI, index_col=0, parse_dates=True).sort_index()
    return _TABELLE


def reihe(wid: str) -> pd.DataFrame | None:
    """Tageskerzen (Open, High, Low, Close, Volume) einer Währung wie kurse.lade_lokal; None, wenn keine Daten da sind."""
    w = next((x for x in E.WAEHRUNGEN if x["id"] == wid), None)
    if w is None:
        return None
    if not w.get("ezb"):   # Dollar-Index: Yahoo
        from kurse import lade_lokal
        return lade_lokal(w["symbol"])
    t = tabelle()
    if t is None or w["ezb"] not in t:
        return None
    k = t[w["ezb"]].dropna()
    c = k if w.get("je_euro") else w.get("menge", 1) / k   # „Euro in Dollar“ direkt, sonst Preis der fremden Währung in Euro
    o = c.shift(1).fillna(c)
    d = pd.DataFrame({"Open": o, "High": pd.concat([o, c], axis=1).max(axis=1), "Low": pd.concat([o, c], axis=1).min(axis=1),
                      "Close": c, "Volume": 0.0}).astype("float64")
    d.index.name = "datum"
    return d


if __name__ == "__main__":
    neu = laden()
    t = tabelle()
    if t is None:
        raise SystemExit("EZB-Referenzkurse nicht ladbar und keine alte Datei da – Währungen fehlen in diesem Lauf")
    print(f"EZB-Referenzkurse: {'neu geladen' if neu else 'alte Datei behalten'}, {len(t)} Tage bis {t.index[-1].date()}, {len(t.columns)} Währungen")
