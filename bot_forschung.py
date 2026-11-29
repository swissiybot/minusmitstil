"""Bot – Forschungsrunde 2: Regel-Familien A bis F, Suche NUR in der Lernzeit, Pruefzeit je Familie genau einmal.

Alles Vorab-Festgelegte (Familien, Raster, Auswahlmass, Erfolgskriterien, Vorbelastung) steht in bot_vorab.md.
Dieses Programm setzt es um – ohne eigene Stellschrauben.

  python bot_forschung.py lernen       Suche in der Lernzeit. Liest die Daten mit bot.rohdaten(bis="2016-12-30"): spaetere
                                       Kurse sind in diesem Lauf nicht im Speicher. Schreibt bot_festgelegt.json (ins Repo)
                                       und die Lernzeit-Tabellen in den Berichts-Ordner.
  python bot_forschung.py pruefen      Pruefzeit: jede Familie EINMAL mit der Einstellung aus bot_festgelegt.json.
                                       Laeuft kein zweites Mal (forschung.json muss fehlen).
  python bot_forschung.py haertetest   Haertetests fuer die Familien, die ein Ziel erreicht haben (nach dem Prueflauf).
"""
import itertools
import json
import math
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

import einstellungen as E
import bot

LERN_ENDE = "2016-12-30"
PRUEF_START = "2016-12-30"
LERN_START = {"A": "2008-01-31", "E": "2008-01-31", "B": "2000-06-30", "C": "2000-06-30", "D": "2000-06-30", "F": "2000-06-30"}
MIN_DIFF = 0.01                     # Auftraege unter 1 Prozentpunkt des Depots werden nicht ausgefuehrt
GLEICHSTAND = 0.5                   # Prozentpunkte Rendite p.a.
HEBEL = {"QLD": "QQQ", "SSO": "SPY"}
TOEPFE = ["QQQ", "SPY", "EFA", "GLD", "TLT", "BTC-USD"]
E_ANTEIL_2X = 0.30
FESTGELEGT = Path(__file__).resolve().parent / "bot_festgelegt.json"
ZUSATZ_WERTE = {"QLD": {"name": "Nasdaq-100 2x (ProShares Ultra QQQ)", "branche": "Hebel 2x", "art": "etf", "etf": None},
                "SSO": {"name": "S&P 500 2x (ProShares Ultra S&P500)", "branche": "Hebel 2x", "art": "etf", "etf": None}}

UNTERFAMILIEN = {
    "A-ETF": ("A", {"universum": "etf+btc"}), "A-N100": ("A", {"universum": "n100pit"}), "A-beides": ("A", {"universum": "etf+btc+n100pit"}),
    "B-QQQ": ("B", {"index": "QQQ"}), "B-SPY": ("B", {"index": "SPY"}),
    "C-N100-voll": ("C", {"index": "QQQ", "hebel": "QLD", "anteil": 1.0}), "C-N100-halb": ("C", {"index": "QQQ", "hebel": "QLD", "anteil": 0.5}),
    "C-SP-voll": ("C", {"index": "SPY", "hebel": "SSO", "anteil": 1.0}), "C-SP-halb": ("C", {"index": "SPY", "hebel": "SSO", "anteil": 0.5}),
    "D": ("D", {}), "E": ("E", {}), "F": ("F", {}),
}
REGIME_BC = ["trend", "trend_breite", "trend_breite_kredit", "fuenf_ohne", "fuenf"]


def raster(familie: str) -> list[dict]:
    """Einstellungen in der vorab festgelegten Reihenfolge (einfach zuerst)."""
    if familie == "A":
        return [{"regime": r, "takt": t, "mass": ma, "n": n} for r, t, ma, n in
                itertools.product(["keins", "trend", "fuenf"], ["monat", "woche"], ["roh", "vol"], [5, 10, 20])]
    if familie in ("B", "C"):
        return [{"regime": r, "takt": t} for r, t in itertools.product(REGIME_BC, ["woche", "monat"])]
    if familie == "D":
        return [{"l": l, "k": k} for l, k in itertools.product([252, 126, 63], [1, 2, 3])]
    if familie == "F":
        return [{"filter": f, "w": w, "ziel": z} for f, w, z in itertools.product([False, True], [60, 20], [0.15, 0.20, 0.25])]
    return [{}]


# ================================================================= Daten
def daten(bis: str | None = None) -> dict:
    """Rohdaten fuer die Forschungsrunde: Kalender ab 03/1999, Breite ab 1998, QLD/SSO mit nachgebauter Vorgeschichte."""
    import hebel_nachbau
    roh = bot.rohdaten(kalender_ab="1999-03-10", breite_ab="1998-01-01", bis=bis, zusatz=ZUSATZ_WERTE)
    roh["nachbau"] = {}
    z = roh["fred"]["DFF"]
    for s, basis in HEBEL.items():
        echt, b = roh["kurse"][s], roh["kurse"][basis]
        n = hebel_nachbau.faktoren(b["Close"], z, E.NACHBAU[s]["kosten"])          # Formel und Kosten des Tools, unveraendert
        start = echt.index[0]
        vor = n[n.index < start] * (float(echt["Close"].iloc[0]) / float(n[start]))
        luecke = (b["Open"] / b["Close"].shift(1) - 1).reindex(vor.index)
        o = vor.shift(1) * (1 + 2 * luecke)
        o.iloc[0] = vor.iloc[0]
        block = pd.DataFrame({"Open": o, "High": np.maximum(o, vor), "Low": np.minimum(o, vor), "Close": vor, "Volume": 0.0})
        roh["kurse"][s] = pd.concat([block, echt])
        roh["nachbau"][s] = {"basis": basis, "kosten_prozent": E.NACHBAU[s]["kosten"], "nachbau_von": vor.index[0].strftime("%Y-%m-%d"),
                             "nachbau_bis": vor.index[-1].strftime("%Y-%m-%d"), "echt_ab": start.strftime("%Y-%m-%d"),
                             "pruefung_gegen_echt": hebel_nachbau.pruefen(n, echt["Close"])}
    return roh


# ================================================================= Regime-Varianten
def quote_variante(m: bot.Markt, regime: str, takt: str) -> np.ndarray:
    s = m.sig.fillna(0.0)
    if regime == "keins":
        return np.ones(len(m.kal))
    if regime == "trend":
        return 1.0 - s["a"].values
    if regime == "trend_breite":
        return (s["a"] + s["b"]).map({0.0: 1.0, 1.0: 0.5, 2.0: 0.0}).values
    if regime == "trend_breite_kredit":
        return (s["a"] + s["b"] + s["c"]).map({0.0: 1.0, 1.0: 0.70, 2.0: 0.35, 3.0: 0.0}).values
    if regime == "fuenf_ohne":
        return m.sig["q_regime"].values
    if regime == "fuenf":
        return m.quote(takt)
    raise ValueError(regime)


def _tage(m: bot.Markt, takt: str, start: str, ende: str | None) -> np.ndarray:
    i0 = int(m.kal.searchsorted(pd.Timestamp(start)))
    i1 = len(m.kal) - 1 if ende is None else int(m.kal.searchsorted(pd.Timestamp(ende), side="right")) - 1
    t = np.flatnonzero(m.tage(takt))
    return t[(t >= i0) & (t <= i1)]


# ================================================================= Ziel-Gewichte je Familie
def gewichte(namen: list[str], q: float, info: dict) -> dict:
    """Quote q gleichmaessig auf die Auswahl; was an 15 % (Einzelaktie, Bitcoin) oder 35 % (Branche) haengen bleibt, geht an die uebrigen."""
    w = {s: 0.0 for s in namen}
    bsum: dict[str, float] = {}
    frei = list(namen)
    for _ in range(25):
        rest = q - sum(w.values())
        if not frei or rest < 1e-9:
            break
        anteil = rest / len(frei)
        weiter = []
        for s in frei:
            b = info[s]["branche"]
            platz = min(anteil, (bot.MAX_EINZEL - w[s]) if info[s]["art"] != "etf" else 9.0, bot.MAX_BRANCHE - bsum.get(b, 0.0))
            platz = max(platz, 0.0)
            w[s] += platz
            bsum[b] = bsum.get(b, 0.0) + platz
            if platz >= anteil - 1e-12:
                weiter.append(s)
        frei = weiter
    return {s: x for s, x in w.items() if x > 1e-9}


def ziele_A(m, e: dict, start: str, ende: str | None = None, zufall: np.random.Generator | None = None, wechsel: dict | None = None,
            universum: str | None = None) -> dict:
    """Beste N nach 12-1-Momentum mit Rang-Hysterese (halten bis Platz 2N). zufall/wechsel: nur fuer den Zufalls-Vergleich
    (gleich viele Wechsel je Entscheidung wie die Regel, aber zufaellige Werte)."""
    uni = universum or e["universum"]
    q = quote_variante(m, e["regime"], e["takt"])
    mom = m.MOM_ROH.values
    vol = m.VOL["monat"].values
    C = m._np["C"]
    n = e["n"]
    halten: list[str] = []
    out, anz_wechsel = {}, {}
    for i in _tage(m, e["takt"], start, ende):
        sym = m.mitglieder(uni, i)
        j = np.array([m.spalte[s] for s in sym], dtype=int)
        wert = mom[i, j] / vol[i, j] if e["mass"] == "vol" else mom[i, j]
        ok = np.isfinite(wert) & np.isfinite(C[i, j])
        sym, wert = [s for s, o in zip(sym, ok) if o], wert[ok]
        if zufall is None:
            folge = [sym[k] for k in np.argsort(-wert, kind="stable")]
            platz = {s: r for r, s in enumerate(folge)}
            vorher = set(halten)
            halten = [s for s in halten if s in platz and platz[s] < 2 * n]
            for s in folge:
                if len(halten) >= n:
                    break
                if s not in halten:
                    halten.append(s)
            anz_wechsel[i] = len(set(halten) - vorher)
        else:
            da = set(sym)
            halten = [s for s in halten if s in da]
            raus = max(0, wechsel.get(i, 0) - (n - len(halten)))
            if raus and halten:
                weg = set(zufall.choice(len(halten), size=min(raus, len(halten)), replace=False).tolist())
                halten = [s for k, s in enumerate(halten) if k not in weg]
            kandidaten = [s for s in sym if s not in halten]
            fehlt = min(n - len(halten), len(kandidaten))
            if fehlt > 0:
                halten += [kandidaten[k] for k in zufall.choice(len(kandidaten), size=fehlt, replace=False)]
        out[i] = gewichte(halten, float(q[i]), m.info)
    if zufall is None:
        out["_wechsel"] = anz_wechsel
    return out


def ziele_B(m, e: dict, start: str, ende: str | None = None) -> dict:
    q = quote_variante(m, e["regime"], e["takt"])
    return {i: ({e["index"]: float(q[i])} if q[i] > 0 else {}) for i in _tage(m, e["takt"], start, ende)}


def ziele_C(m, e: dict, start: str, ende: str | None = None) -> dict:
    q = quote_variante(m, e["regime"], e["takt"])
    out = {}
    for i in _tage(m, e["takt"], start, ende):
        if q[i] >= 0.99:
            out[i] = {e["hebel"]: e["anteil"], e["index"]: 1.0 - e["anteil"]} if e["anteil"] < 1 else {e["hebel"]: 1.0}
        elif q[i] >= 0.5:
            out[i] = {e["index"]: 1.0}
        else:
            out[i] = {}
    return out


def ziele_D(m, e: dict, start: str, ende: str | None = None, toepfe: list[str] | None = None, zufall: np.random.Generator | None = None) -> dict:
    cf = m.C.ffill(limit=5)
    r = (cf / cf.shift(e["l"]) - 1).values
    C = m._np["C"]
    out = {}
    for i in _tage(m, "monat", start, ende):
        da = [(r[i, m.spalte[s]], s) for s in (toepfe or TOEPFE) if s in m.spalte and np.isfinite(r[i, m.spalte[s]]) and np.isfinite(C[i, m.spalte[s]])]
        if zufall is None:
            da.sort(key=lambda x: -x[0])
            wahl = da[:e["k"]]
        else:
            wahl = [da[k] for k in zufall.choice(len(da), size=min(e["k"], len(da)), replace=False)] if da else []
        out[i] = {s: (min(1 / e["k"], bot.MAX_EINZEL) if m.info[s]["art"] == "krypto" else 1 / e["k"]) for rendite, s in wahl if rendite > 0}
    return out


def ziele_E(m, e: dict, start: str, ende: str | None = None, **kw) -> dict:
    a = ziele_A(m, e["a"], start, ende, **kw)
    gut = m.quote(e["a"]["takt"])
    out = {}
    for i, w in a.items():
        if i == "_wechsel":
            out[i] = w
        elif gut[i] >= 0.99:
            out[i] = {s: x * (1 - E_ANTEIL_2X) for s, x in w.items()} | {"QLD": E_ANTEIL_2X}
        else:
            out[i] = w
    return out


def ziele_F(m, e: dict, start: str, ende: str | None = None) -> dict:
    ret = m.C["QQQ"].pct_change(fill_method=None)
    s = (ret.rolling(e["w"]).std() * math.sqrt(252)).values
    a = m.sig["a"].fillna(0.0).values
    out = {}
    for i in _tage(m, "woche", start, ende):
        x = 0.0 if (e["filter"] and a[i] == 1) or not np.isfinite(s[i]) or s[i] <= 0 else min(2.0, e["ziel"] / s[i])
        out[i] = ({"QQQ": x} if x <= 1 else {"QLD": x - 1, "QQQ": 2 - x}) if x > 0 else {}
    return out


ZIELE = {"A": ziele_A, "B": ziele_B, "C": ziele_C, "D": ziele_D, "E": ziele_E, "F": ziele_F}


def ziele(m, name: str, einst: dict, start: str, ende: str | None = None, **kw) -> dict:
    familie, fest = UNTERFAMILIEN[name]
    return ZIELE[familie](m, fest | einst, start, ende, **kw)


# ================================================================= Ausfuehrung
def fahre(m: bot.Markt, z: dict, start: str, ende: str | None = None, kosten: float = bot.KOSTEN, verzug: int = 0) -> dict:
    """Ziel-Gewichte z = {Tagesnummer: {Kuerzel: Anteil}} ausfuehren: zum Eroeffnungskurs des naechsten Handelstags
    (verzug=1: einen Handelstag spaeter), Kosten je Kauf/Verkauf, Cash mit Geldmarktzins."""
    kal, O, CF, col = m.kal, m._np["O"], m._np["CF"], m.spalte
    i0 = int(kal.searchsorted(pd.Timestamp(start)))
    i1 = len(kal) - 1 if ende is None else int(kal.searchsorted(pd.Timestamp(ende), side="right")) - 1
    tagnr = kal.values.astype("datetime64[D]").astype(int)
    bar, q = bot.START_KAPITAL, {}
    eq, inv = np.full(len(kal), np.nan), np.zeros(len(kal))
    st = {"kosten": 0.0, "umsatz": 0.0, "kaeufe": 0, "verkaeufe": 0}
    fluss: dict[str, float] = {}                                   # je Wert: Verkaufserloese minus Kaufbetraege (nach Kosten)
    offen = {}
    for i in range(i0, i1 + 1):
        if i > i0:
            bar += bar * m.zins[i - 1] / 100 * (tagnr[i] - tagnr[i - 1]) / 365
        if i in offen:
            ziel = offen.pop(i)
            kurs = {s: O[i, col[s]] for s in set(q) | set(ziel)}
            handelbar = sorted(s for s, k in kurs.items() if np.isfinite(k))
            wert = bar + sum(menge * (kurs[s] if np.isfinite(kurs[s]) else CF[i - 1, col[s]]) for s, menge in q.items())
            auftraege = []
            for s in handelbar:
                soll, ist = ziel.get(s, 0.0), q.get(s, 0.0) * kurs[s] / wert
                if abs(soll - ist) < MIN_DIFF and not (soll == 0.0 and ist > 0.0):
                    continue
                auftraege.append((s, (soll - ist) * wert / kurs[s]))
            for kauf in (False, True):
                for s, menge in auftraege:
                    if (menge > 0) != kauf:
                        continue
                    if kauf:
                        menge = min(menge, max(bar, 0.0) / (kurs[s] * (1 + kosten)))
                    else:
                        menge = -min(-menge, q.get(s, 0.0))
                    if menge == 0:
                        continue
                    bar -= menge * kurs[s] + abs(menge) * kurs[s] * kosten
                    fluss[s] = fluss.get(s, 0.0) - menge * kurs[s] - abs(menge) * kurs[s] * kosten
                    st["kosten"] += abs(menge) * kurs[s] * kosten; st["umsatz"] += abs(menge) * kurs[s]
                    st["kaeufe" if kauf else "verkaeufe"] += 1
                    q[s] = q.get(s, 0.0) + menge
                    if q[s] <= 1e-12:
                        del q[s]
        investiert = sum(menge * CF[i, col[s]] for s, menge in q.items())
        eq[i] = bar + investiert
        inv[i] = investiert / eq[i]
        if i in z and i < i1:
            offen[i + 1 + verzug] = z[i]
    beitrag = {s: f + q.get(s, 0.0) * CF[i1, col[s]] for s, f in fluss.items()}       # Gewinn/Verlust je Wert in Geld
    return {"eq": pd.Series(eq[i0:i1 + 1], index=kal[i0:i1 + 1]), "inv": pd.Series(inv[i0:i1 + 1], index=kal[i0:i1 + 1]),
            "trades": [], "offen": [], "st": st, "gruende": {}, "log": [], "beitrag": beitrag}


def messen(m, name: str, einst: dict, start: str, ende: str | None = None, **kw) -> dict:
    z = ziele(m, name, einst, start, ende)
    return bot.kennzahlen(fahre(m, z, start, ende, **kw), m)


def halten(m, s: str, start: str, ende: str | None = None) -> dict:
    """Vergleich: einen Wert kaufen und halten, ohne Kosten."""
    i0 = int(m.kal.searchsorted(pd.Timestamp(start)))
    return bot.kennzahlen(fahre(m, {i0: {s: 1.0}}, start, ende, kosten=0.0), m)


# ================================================================= Lernzeit
def waehle(liste: list[tuple[dict, dict]], grenze: float) -> tuple[int, str]:
    """Auswahlmass: hoechste Rendite unter den Einstellungen mit Rueckgang nicht groesser als der Vergleich; Gleichstand
    (bis 0,5 Punkte unter der besten) -> die im Raster fruehere. Keine zulaessig -> kleinster Rueckgang."""
    zul = [k for k, (_, kz) in enumerate(liste) if kz["max_rueckgang"] >= grenze]
    if not zul:
        return max(range(len(liste)), key=lambda k: liste[k][1]["max_rueckgang"]), "keine Einstellung zulaessig: kleinster Rueckgang"
    beste = max(liste[k][1]["rendite_pa"] for k in zul)
    k = next(k for k in zul if liste[k][1]["rendite_pa"] >= beste - GLEICHSTAND)
    return k, f"{len(zul)} von {len(liste)} zulaessig, beste Rendite {beste:.2f} %"


KURZ = lambda kz: {k: kz[k] for k in ("rendite_pa", "max_rueckgang", "sharpe", "sortino", "auftraege", "umschlag_pa", "aktienquote_mittel", "kosten_prozent_start")}
KOPF = f"{'':<46} {'% p.a.':>7} {'maxRü':>7} {'Sharpe':>7} {'Sortino':>7} {'Auftr.':>7} {'Umschl':>7} {'Quote%':>7} {'Kost%':>7}"


def zeile(name: str, kz: dict) -> str:
    f = lambda x, n=2: "     – " if x is None else f"{x:7.{n}f}"
    return (f"{name[:46]:<46} {f(kz['rendite_pa'])} {f(kz['max_rueckgang'], 1)} {f(kz['sharpe'])} {f(kz['sortino'])} {kz['auftraege']:7d} "
            f"{f(kz['umschlag_pa'])} {f(kz['aktienquote_mittel'], 1)} {f(kz['kosten_prozent_start'], 1)}")


def selbsttest(roh, m) -> dict:
    """Vor der Suche, nur mit Lernzeit-Daten: (1) Ausfuehrung gegen bot.kontrolle_halten, (2) Zukunftswissen."""
    out = {}
    a, b = halten(m, "QQQ", "2000-06-30"), bot.kennzahlen(bot.kontrolle_halten(m, ["QQQ"], "2000-06-30"), m)
    out["ausfuehrung_gegen_schritt1"] = {"neu": [a["rendite_pa"], a["max_rueckgang"]], "schritt1": [b["rendite_pa"], b["max_rueckgang"]]}
    assert a["rendite_pa"] == b["rendite_pa"] and a["max_rueckgang"] == b["max_rueckgang"], out
    faelle = []
    proben = [(n, raster(UNTERFAMILIEN[n][0])[k]) for n in ("A-beides", "A-ETF", "B-QQQ", "C-N100-halb", "D", "F") for k in (0, -1)]
    for tag in ("2011-08-05", "2014-10-31", "2016-02-12"):
        k = bot.Markt(roh, bis=tag)
        k.ist_me[-1] = m.ist_me[len(k.kal) - 1]                      # Kalender ist bekannt: ob der Stichtag ein Monatsende ist
        gleich = True
        for name, einst in proben:
            start = LERN_START[UNTERFAMILIEN[name][0]]
            x, y = ziele(k, name, einst, start), ziele(m, name, einst, start, tag)
            x.pop("_wechsel", None); y.pop("_wechsel", None)
            gleich &= (x == y)
        faelle.append({"stichtag": tag, "ziel_gewichte_gleich": bool(gleich)})
        assert gleich, tag
    out["zukunftswissen"] = faelle
    return out


def lernen():
    t0 = time.time()
    if FESTGELEGT.exists():
        raise SystemExit("bot_festgelegt.json gibt es schon – die Lernzeit wird nicht ein zweites Mal durchsucht.")
    roh = daten(bis=LERN_ENDE)
    m = bot.Markt(roh)
    assert m.kal[-1] <= pd.Timestamp(LERN_ENDE) and max(d.index[-1] for d in roh["kurse"].values()) <= pd.Timestamp(LERN_ENDE)
    test = selbsttest(roh, m)
    J = lambda x: json.dumps(x, ensure_ascii=False, default=lambda v: v.item())
    text = [f"LERNZEIT – Daten bis {m.kal[-1].strftime('%Y-%m-%d')} (spaetere Kurse nicht geladen)", f"Selbsttest: {J(test)}", f"Nachbau: {J(roh['nachbau'])}"]
    fest, alle, vergleich = {}, {}, {}
    for start in sorted(set(LERN_START.values())):
        vergleich[start] = {s: halten(m, s, start) for s in ("QQQ", "SPY")}
    versuche = 0
    for name, (familie, _) in UNTERFAMILIEN.items():
        start = LERN_START[familie]
        grenze = vergleich[start]["QQQ"]["max_rueckgang"]
        if familie == "E":
            beste_a = max((n for n in fest if n.startswith("A-")), key=lambda n: (fest[n]["lernzeit"]["max_rueckgang"] >= grenze, fest[n]["lernzeit"]["rendite_pa"]))
            liste = [({"a": UNTERFAMILIEN[beste_a][1] | fest[beste_a]["einstellung"], "aus": beste_a}, None)]
        else:
            liste = [(e, None) for e in raster(familie)]
        liste = [(e, messen(m, name, e, start)) for e, _ in liste]
        versuche += len(liste)
        k, grund = waehle(liste, grenze)
        fest[name] = {"familie": familie, "einstellung": liste[k][0], "lernzeit_von": start, "lernzeit_bis": m.kal[-1].strftime("%Y-%m-%d"),
                      "auswahl": grund, "lernzeit": KURZ(liste[k][1]), "qqq_lernzeit": KURZ(vergleich[start]["QQQ"]), "spy_lernzeit": KURZ(vergleich[start]["SPY"])}
        alle[name] = [{"einstellung": e, **KURZ(kz), "gewaehlt": i == k} for i, (e, kz) in enumerate(liste)]
        text += ["", f"=== {name}: Lernzeit {start} bis {m.kal[-1].strftime('%Y-%m-%d')} – {grund}", KOPF,
                 zeile("QQQ kaufen und halten", vergleich[start]["QQQ"]), zeile("SPY kaufen und halten", vergleich[start]["SPY"])]
        text += [zeile(("-> " if i == k else "   ") + json.dumps(e, ensure_ascii=False, separators=(",", ":")).replace('"', ""), kz) for i, (e, kz) in enumerate(liste)]
    text += ["", f"Einstellungen insgesamt durchprobiert: {versuche}", f"Laufzeit {time.time() - t0:.0f} s"]
    aus = {"erstellt": time.strftime("%Y-%m-%d %H:%M:%S"), "daten_bis": m.kal[-1].strftime("%Y-%m-%d"), "versuche": versuche, "festgelegt": fest}
    FESTGELEGT.write_text(json.dumps(aus, ensure_ascii=False, indent=1, default=lambda x: x.item()))
    bot.BERICHT.mkdir(parents=True, exist_ok=True)
    (bot.BERICHT / "forschung_lernzeit.json").write_text(json.dumps({"selbsttest": test, "nachbau": roh["nachbau"], "raster": alle} | aus,
                                                                     ensure_ascii=False, indent=1, default=lambda x: x.item()))
    (bot.BERICHT / "forschung_lernzeit.txt").write_text("\n".join(text) + "\n")
    print("\n".join(text))


# ================================================================= Pruefzeit (genau einmal)
def ziel_urteil(kz: dict, qqq: dict) -> str:
    if kz["rendite_pa"] > qqq["rendite_pa"] and kz["max_rueckgang"] >= qqq["max_rueckgang"]:
        return "HAUPTZIEL erreicht"
    if kz["sharpe"] is not None and kz["sharpe"] > qqq["sharpe"] and kz["rendite_pa"] >= qqq["rendite_pa"] - 2:
        return "Nebenziel erreicht"
    return "verfehlt"


def pruefen():
    t0 = time.time()
    ziel_datei = bot.BERICHT / "forschung.json"
    if ziel_datei.exists():
        raise SystemExit("forschung.json gibt es schon – die Pruefzeit wird nur EINMAL gerechnet.")
    fest = json.loads(FESTGELEGT.read_text())
    roh = daten()
    m = bot.Markt(roh)
    vergleich = {s: halten(m, s, PRUEF_START) for s in ("QQQ", "SPY")}
    text = [f"PRUEFZEIT – Start {PRUEF_START}, Ende {m.kal[-1].strftime('%Y-%m-%d')} (jede Familie ein Lauf mit der vorab festgelegten Einstellung)", KOPF,
            zeile("QQQ kaufen und halten", vergleich["QQQ"]), zeile("SPY kaufen und halten", vergleich["SPY"])]
    erg = {}
    for name, f in fest["festgelegt"].items():
        kz = messen(m, name, f["einstellung"], PRUEF_START)
        urteil = ziel_urteil(kz, vergleich["QQQ"])
        erg[name] = {"einstellung": f["einstellung"], "urteil": urteil, "pruefzeit": kz, "lernzeit": f["lernzeit"], "qqq_lernzeit": f["qqq_lernzeit"]}
        text.append(zeile(name, kz) + "  " + urteil)
    text += ["", "LERNZEIT (zum Vergleich, gewaehlte Einstellung; A und E ab 2008-01-31, sonst ab 2000-06-30)", KOPF]
    for name, f in fest["festgelegt"].items():
        text.append(zeile(name, f["lernzeit"]) + f"  QQQ {f['qqq_lernzeit']['rendite_pa']:.2f} % / {f['qqq_lernzeit']['max_rueckgang']:.1f} %")
    text += ["", "Festgeschriebene Einstellungen"] + [f"{n}: {json.dumps(f['einstellung'], ensure_ascii=False)}" for n, f in fest["festgelegt"].items()]
    text += ["", f"Nachbau der 2x-Produkte: {json.dumps(roh['nachbau'], ensure_ascii=False)}", f"Laufzeit {time.time() - t0:.0f} s"]
    aus = {"erstellt": time.strftime("%Y-%m-%d %H:%M:%S"), "pruefzeit": [PRUEF_START, m.kal[-1].strftime("%Y-%m-%d")],
           "versuche_lernzeit": fest["versuche"], "vergleich": vergleich, "familien": erg, "nachbau": roh["nachbau"]}
    ziel_datei.write_text(json.dumps(aus, ensure_ascii=False, indent=1, default=lambda x: x.item()))
    (bot.BERICHT / "forschung.txt").write_text("\n".join(text) + "\n")
    print("\n".join(text))


if __name__ == "__main__":
    if sys.argv[1:] == ["lernen"]:
        lernen()
    elif sys.argv[1:] == ["pruefen"]:
        pruefen()
    elif sys.argv[1:] == ["haertetest"]:
        import bot_haertetest
        bot_haertetest.main()
    else:
        print(__doc__)
