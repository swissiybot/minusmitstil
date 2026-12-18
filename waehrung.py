"""Wechselkurse fuer die Seite (nur echte Kurse, nichts geschaetzt).

  eurusd.json  Dollar je Euro  – Umschalter „$ / €“ im Chart und Ø Jahresrendite in Euro
  gbpusd.json  Dollar je Pfund – Ø Jahresrendite in Euro fuer Werte, die in London in Pfund notieren (z. B. FTSE All-World)

Quellen:
  - FRED DEXUSEU bzw. DEXUSUK (US-Notenbank, H.10, taeglich; Euro seit 04.01.1999, Pfund seit 1971) – amtlicher Hauptteil.
  - Yahoo EURUSD=X bzw. GBPUSD=X fuer die letzten Tage, die FRED noch nicht veroeffentlicht hat (FRED hinkt etwa eine Woche hinterher).
Vor 1999 gab es keinen Euro – dort wird nicht umgerechnet (der Chart zeigt in Euro erst ab 1999).
Ergebnis je Datei: {quelle, stand, tag0, d: [Tage seit tag0], k: [Dollar je Euro bzw. je Pfund]}

Aufruf: python waehrung.py
"""
import datetime as dt
import json
import sys
import pandas as pd

import einstellungen as E
import umfeld

# (FRED-Reihe, Yahoo-Symbol, Datei, Kurzname, Beschreibung, Einheit, Plausibilitaetsgrenzen)
REIHEN = [
    ("DEXUSEU", "EURUSD=X", "eurusd.json", "EUR/USD", "Dollar je Euro", "$ je €", 0.5, 2.5),
    ("DEXUSUK", "GBPUSD=X", "gbpusd.json", "GBP/USD", "Dollar je Pfund", "$ je £", 0.9, 3.0),
]


def yahoo(symbol: str, ab: pd.Timestamp, lo: float, hi: float, name: str) -> pd.Series | None:
    try:
        import yfinance as yf
        d = yf.download(symbol, start=(ab - pd.Timedelta(days=10)).strftime("%Y-%m-%d"), interval="1d",
                        auto_adjust=True, progress=False)
        if d is None or d.empty:
            return None
        s = d["Close"]
        s = s.iloc[:, 0] if isinstance(s, pd.DataFrame) else s
        s.index = pd.to_datetime(s.index).tz_localize(None).normalize()
        s = s.dropna()
        return s[(s > lo) & (s < hi)]   # offensichtliche Fehlwerte weg
    except Exception as ex:
        print(f"{name}: Yahoo nicht ladbar ({ex.__class__.__name__}: {ex})", file=sys.stderr)
        return None


def reihe(fred: str, symbol: str, datei: str, name: str, text: str, einheit: str, lo: float, hi: float):
    umfeld.fred_laden(fred)
    f = umfeld.fred_reihe(fred)
    if f is None or len(f) < 1000:
        print(f"{name}: keine FRED-Reihe – nichts geschrieben", file=sys.stderr)
        return
    f = f[(f > lo) & (f < hi)]
    y = yahoo(symbol, f.index[-1], lo, hi, name)
    teile = [f]
    if y is not None and len(y):
        teile.append(y[y.index > f.index[-1]])
    s = pd.concat(teile).sort_index()
    s = s[~s.index.duplicated(keep="first")]
    tag0 = s.index[0]
    out = {"quelle": f"FRED {fred} (US-Notenbank, {text})" + (f", letzte Tage Yahoo {symbol}" if len(teile) > 1 and len(teile[1]) else ""),
           "stand": s.index[-1].strftime("%Y-%m-%d"), "tag0": tag0.strftime("%Y-%m-%d"),
           "d": [int((t - tag0).days) for t in s.index], "k": [round(float(v), 4) for v in s.values]}
    (E.WEB_DATEN / datei).write_text(json.dumps(out, separators=(",", ":")))
    print(f"{name}: {len(s)} Tage {tag0:%Y}–{s.index[-1]:%d.%m.%Y}, zuletzt {s.iloc[-1]:.4f} {einheit}")


def main():
    for r in REIHEN:   # jede Reihe fuer sich: faellt eine aus, bleibt die andere
        try:
            reihe(*r)
        except Exception as ex:
            print(f"{r[3]}: nicht geschrieben ({ex.__class__.__name__}: {ex})", file=sys.stderr)


if __name__ == "__main__":
    main()
