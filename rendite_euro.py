"""Ø Jahresrendite in Euro und nach Inflation fuer Werte, die weder in Dollar noch in Euro notieren.

Die Seite rechnet Dollar- und Euro-Werte selbst um (web/daten/eurusd.json, inflation.json). Fuer alle anderen
(Tokio, Hongkong, London, Sydney ...) fehlten beide Zeilen. Hier werden sie aus echten Daten gerechnet – nichts geschaetzt:

  Handelswaehrung  daten/handelswaehrung.json (Angabe „currency“ von Yahoo je Symbol, am 18.12.2026 fuer alle Werte abgefragt);
                   neue Symbole werden beim Lauf nachgefragt. Nicht nach Boerse geraten: in London notieren z. B. auch Dollar-Werte.
  Wechselkurse     Referenzkurse der Europaeischen Zentralbank (taeglich seit 1999, Einheiten je Euro).
                   Was die EZB nicht oder erst spaeter fuehrt (z. B. Saudi-Riyal, Taiwan-Dollar, Rupie vor 2008):
                   Yahoo-Kurs je Dollar mal EZB-Dollarkurs – nur wenn er dort, wo beide vorliegen, zur EZB passt.
  Teuerung         web/daten/inflation.json (Deutschland, HVPI) – dieselbe Reihe und dieselbe Rechnung wie auf der Seite.

Rechnung wie in der Seite (renditeEuroInit): Zeitraum = cagr_jahre bis zum Datum des Werts; jedes Stueck der Kursreihe
(segmente, z. B. FTSE All-World: bis 2012 US-ETF in Dollar, danach Pfund) wird mit dem Wechselkurs seiner Waehrung umgerechnet.
Kann ein Wert nicht sicher gerechnet werden (Waehrung unbekannt, Kurs fehlt), bleibt er weg.

Ergebnis: web/daten/rendite_euro.json  {stand, quelle, w: {id: [Rendite in Euro %, nach Inflation % oder null, Handelswaehrung]}}

Aufruf: python rendite_euro.py   (nach analyse.py, vor export.py)
"""
import concurrent.futures as cf
import datetime as dt
import io
import json
import re
import sys
import time
import zipfile

import pandas as pd
import requests

import einstellungen as E

ZIEL = E.WEB_DATEN / "rendite_euro.json"
TABELLE = E.DATEN / "handelswaehrung.json"
EZB = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-hist.zip"
EUR_BOERSEN = re.compile(r"\.(DE|F|AS|PA|MI|MC|BR|HE|LS|VI|IR)$", re.I)   # wie in der Seite
KLEIN = {"GBp": "GBP", "GBX": "GBP", "ILA": "ILS", "ZAc": "ZAR", "ZAC": "ZAR"}   # Notierung in Pence, Agorot, Cent: fuer Veraenderungen gleich
JAHR = 31557600   # Sekunden, wie in der Seite


def seite_kennt(w: dict) -> bool:
    """True, wenn die Seite den Wert schon selbst umrechnet (waehrungVon liefert USD oder EUR)."""
    if w.get("gruppe") == E.WAEHRUNG_GRUPPE:
        return True   # Währungen: Preis in Euro steht schon da; „Euro in Dollar“ und der Dollar-Index lassen sich nicht sinnvoll umrechnen
    s = str(w.get("symbol") or w["id"])
    if EUR_BOERSEN.search(s):
        return True
    if w.get("gruppe") == "Krypto":
        return s.endswith("-USD")
    if "." in s:
        return False
    return w.get("gruppe") in ("Nasdaq", "NYSE", "ETF", "Rohstoffe")


def yahoo_waehrung(symbole: list) -> dict:
    import yfinance as yf

    def hol(s):
        for v in range(3):
            try:
                c = yf.Ticker(s).fast_info.get("currency")
                if c:
                    return s, c
            except Exception:
                pass
            time.sleep(1 + v)
        return s, None
    with cf.ThreadPoolExecutor(6) as ex:
        return {s: c for s, c in ex.map(hol, symbole) if c}


def waehrungen(symbole: set) -> dict:
    t = json.loads(TABELLE.read_text())["w"] if TABELLE.exists() else {}
    fehlt = sorted(s for s in symbole if s not in t)
    if fehlt:
        neu = yahoo_waehrung(fehlt[:400])
        print(f"Handelswaehrung: {len(fehlt)} Symbole nicht in der Tabelle, {len(neu)} bei Yahoo nachgefragt")
        t = {**t, **neu}
    return t


def ezb() -> pd.DataFrame:
    """Einheiten je Euro, taeglich; Spalten = Waehrungen."""
    for versuch in range(3):
        try:
            a = requests.get(EZB, timeout=90)
            a.raise_for_status()
            with zipfile.ZipFile(io.BytesIO(a.content)) as z:
                df = pd.read_csv(z.open(z.namelist()[0]), index_col=0, parse_dates=True, na_values=["N/A"])
            df = df.loc[:, [c for c in df.columns if re.fullmatch(r"[A-Z]{3}", str(c))]].apply(pd.to_numeric, errors="coerce").sort_index()
            if len(df) < 5000 or "USD" not in df:
                raise ValueError(f"unerwartetes Format ({df.shape})")
            return df
        except Exception as ex:
            print(f"EZB-Referenzkurse: Versuch {versuch + 1} gescheitert ({ex.__class__.__name__}: {ex})", file=sys.stderr)
            time.sleep(5 * (versuch + 1))
    raise SystemExit("EZB-Referenzkurse nicht ladbar – nichts geschrieben")


def yahoo_je_dollar(codes: list) -> dict:
    """Einheiten je Dollar (Yahoo XXX=X), taeglich."""
    import yfinance as yf
    aus = {}
    for c in codes:
        try:
            d = yf.download(f"{c}=X", start="1999-01-01", interval="1d", auto_adjust=True, progress=False)
            if d is None or d.empty:
                continue
            s = d["Close"]
            s = s.iloc[:, 0] if isinstance(s, pd.DataFrame) else s
            s.index = pd.to_datetime(s.index).tz_localize(None).normalize()
            s = s.dropna()
            aus[c] = s[s > 0]
        except Exception as ex:
            print(f"{c}: Yahoo-Wechselkurs nicht ladbar ({ex.__class__.__name__}: {ex})", file=sys.stderr)
    return aus


def kurse(codes: set, t_frueh: pd.Timestamp) -> dict:
    """Je Waehrung eine Reihe „Einheiten je Euro“: EZB, davor bzw. ersatzweise Yahoo (je Dollar mal EZB-Dollarkurs), wenn plausibel."""
    e = ezb()
    usd = e["USD"].dropna()
    aus, luecke = {"EUR": None}, []
    for c in sorted(codes - {"EUR"}):
        s = e[c].dropna() if c in e else pd.Series(dtype=float)
        if len(s) and s.index[0] <= t_frueh:
            aus[c] = s
        else:
            luecke.append(c)
    for c, y in yahoo_je_dollar(luecke).items():
        je_euro = (y * usd.reindex(y.index, method="ffill")).dropna()
        s = e[c].dropna() if c in e else pd.Series(dtype=float)
        if len(s):   # dort, wo beide vorliegen, muss Yahoo zur EZB passen
            beide = pd.concat([s, je_euro.reindex(s.index, method="ffill")], axis=1).dropna()
            ab = (beide.iloc[:, 1] / beide.iloc[:, 0] - 1).abs()
            if len(beide) < 250 or ab.median() > 0.005 or ab.quantile(0.99) > 0.05:
                print(f"{c}: Yahoo-Kurs passt nicht zur EZB (mittlere Abweichung {ab.median():.2%}) – nur EZB ab {s.index[0]:%d.%m.%Y}", file=sys.stderr)
                aus[c] = s
                continue
            je_euro = pd.concat([je_euro[je_euro.index < s.index[0]], s])
        elif c == "SAR":   # fest an den Dollar gebunden (3,75) – grobe Fehlwerte von Yahoo aussortieren
            je_euro = (y[(y > 3.6) & (y < 3.9)] * usd.reindex(y.index, method="ffill")).dropna()
        if len(je_euro):
            aus[c] = je_euro
            print(f"{c}: Wechselkurs von Yahoo ergaenzt ab {je_euro.index[0]:%d.%m.%Y}" + (f", EZB ab {s.index[0]:%d.%m.%Y}" if len(s) else " (EZB fuehrt die Waehrung nicht)"))
    return aus


def je_euro(fx: dict, c: str, t: pd.Timestamp):
    if c == "EUR":
        return 1.0
    s = fx.get(c)
    t = (t + pd.Timedelta(hours=12)).floor("D")   # letzter bekannter Kurs bis zum Tag (die Seite rechnet mit einem halben Tag Spiel)
    if s is None or not len(s) or t < s.index[0]:
        return None
    v = s.asof(t)
    return float(v) if v and v == v else None


def hvpi(m: list, t: pd.Timestamp):
    """Indexstand des Monats von t bzw. letzter bekannter Monat davor (wie inflWert in der Seite)."""
    mon = t.strftime("%Y-%m")
    if not m or mon < m[0][0]:
        return None
    for k, v in reversed(m):
        if k <= mon:
            return v
    return None


def main():
    rl = json.loads((E.WEB_DATEN / "rangliste.json").read_text())["werte"]
    werte = [w for w in rl if w.get("cagr20") is not None and w.get("cagr_jahre") and w.get("datum") and not seite_kennt(w)]
    seg = {w["id"]: (w.get("segmente") or [{"ab": "1900-01-01", "symbol": w["symbol"]}]) for w in werte}
    tab = waehrungen({s["symbol"] for x in seg.values() for s in x})
    wg = lambda sym: KLEIN.get(tab.get(sym), tab.get(sym))
    t_frueh = min(pd.Timestamp(w["datum"]) - pd.Timedelta(seconds=w["cagr_jahre"] * JAHR) for w in werte)
    fx = kurse({wg(s["symbol"]) for x in seg.values() for s in x if wg(s["symbol"])}, t_frueh)
    try:
        infl = json.loads((E.WEB_DATEN / "inflation.json").read_text())["reihen"]["de"]["m"]
    except Exception:
        infl = []
        print("Teuerung nicht lesbar – nur die Rendite in Euro", file=sys.stderr)
    aus, ohne = {}, {}
    for w in werte:
        J = w["cagr_jahre"]
        t1 = pd.Timestamp(w["datum"])
        t0 = t1 - pd.Timedelta(seconds=J * JAHR)
        stuecke = [(pd.Timestamp(s["ab"]), wg(s["symbol"])) for s in seg[w["id"]]]
        if any(c is None for _, c in stuecke):
            ohne[w["id"]] = "Handelswährung unbekannt"
            continue
        f = 1.0
        for i, (ab, c) in enumerate(stuecke):
            a = max(ab, t0)
            b = min(stuecke[i + 1][0], t1) if i + 1 < len(stuecke) else t1
            if b <= a:
                continue
            k0, k1 = je_euro(fx, c, a), je_euro(fx, c, b)
            if not k0 or not k1:
                f = None
                break
            f *= k0 / k1   # Einheiten je Euro: faellt die Zahl, ist die Waehrung gegenueber dem Euro gestiegen
        if f is None:
            ohne[w["id"]] = f"kein Wechselkurs {c}"
            continue
        eur = ((1 + w["cagr20"] / 100) * f ** (1 / J) - 1) * 100
        i0, i1 = hvpi(infl, t0), hvpi(infl, t1)
        real = ((1 + eur / 100) / (i1 / i0) ** (1 / J) - 1) * 100 if i0 and i1 else None
        aus[w["id"]] = [round(eur, 2), None if real is None else round(real, 2), stuecke[-1][1]]
    if not aus:
        raise SystemExit("Rendite in Euro: kein Wert gerechnet – nichts geschrieben")
    ZIEL.write_text(json.dumps({"stand": dt.date.today().isoformat(),
                                "quelle": "Handelswährung laut Yahoo; Wechselkurse: Referenzkurse der Europäischen Zentralbank, ersatzweise Yahoo; Teuerung: HVPI Deutschland",
                                "w": aus}, separators=(",", ":"), ensure_ascii=False))
    gruende = pd.Series(list(ohne.values())).value_counts().to_dict() if ohne else {}
    print(f"Rendite in Euro: {len(aus)} von {len(werte)} Werten gerechnet, ohne: {gruende}")


if __name__ == "__main__":
    main()
