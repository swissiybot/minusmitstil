"""Bot – Makro-Pruefung in drei Stufen (Marcs Idee: Wahrscheinlichkeiten fuer Zinsen/Arbeitslosigkeit -> Marktreaktion -> Regel).

Alles Festgelegte (Daten, Wissen zum Zeitpunkt, Groessen, Modell, Lagen, Quoten-Stufen, Varianten) steht in
bot_makro_vorab.md und wurde vor dem ersten Ergebnis festgeschrieben. Dieses Programm setzt es um, ohne Stellschrauben.

  Stufe 1: Lassen sich Arbeitslosigkeit und Leitzins besser als die Grundquote vorhersagen? (fortlaufend, Brier)
  Stufe 2: Wie lief der S&P 500 nach festgelegten Lagen – und davor? (mit Block-Bootstrap und zwei Haelften)
  Stufe 3: Aktienquote aus fortlaufend gelernten Vorhersagen gegen „kaufen und halten“ und die 10-Monats-Trend-Regel.

Aufruf: python bot_makro.py      (schreibt makro.txt und makro.json in den Berichts-Ordner und bot_makro_ergebnis.txt ins Repo)
"""
import json
import math
import time
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

import bot

RIDGE = 1.0
ERSTES_JAHR = 1970
MIN_LERN = 120
BLOCK, ZIEHUNGEN = 24, 2000
HAELFTE = pd.Period("1990-01", "M")
KOSTEN = 0.001
KERN = ["f1", "f2", "f3", "f4", "f5"]
KERN_PLUS = KERN + ["f6", "f7"]
P = lambda s: pd.Period(s, "M")


# ================================================================= Daten
def _monat(reihe: str) -> pd.Series:
    s = bot.fred(reihe)
    s.index = pd.DatetimeIndex(s.index).to_period("M")
    return s


def makro(luecken_fuellen: bool = False) -> tuple[pd.DataFrame, dict]:
    """Erklaerende Groessen je Monat M, jeweils nur mit dem Wissen vom Monatsende M (Veroeffentlichungs-Verzug eingebaut).
    luecken_fuellen (nur fuer „gilt heute“ auf der Seite, NICHT in der Pruefung): Ein einzelner nie veroeffentlichter Monatswert
    (Oktober 2025: Arbeitslosenquote und Verbraucherpreise fehlen wegen der Behoerdenschliessung) wird mit dem Vormonatswert
    ueberbrueckt. Ohne das bleiben Sahm-Wert und Inflationsrate ueber ein Jahr lang leer – so hat die Pruefung gerechnet."""
    roh = {r: _monat(r) for r in ("UNRATE", "FEDFUNDS", "TB3MS", "GS10", "CPIAUCSL", "INDPRO", "BAA", "AAA", "USREC", "PAYEMS")}
    idx = pd.period_range("1919-01", roh["TB3MS"].index[-1] + 1, freq="M")
    r = {k: v.reindex(idx) for k, v in roh.items()}
    if luecken_fuellen:
        r = {k: (v.ffill(limit=1) if k != "USREC" else v) for k, v in r.items()}
    m = pd.DataFrame(index=idx)
    m["f1"] = r["GS10"] - r["TB3MS"]
    u3 = r["UNRATE"].rolling(3).mean()
    m["f2"] = (u3 - u3.shift(1).rolling(12).min()).shift(1)                      # Vormonatswert: in M veroeffentlicht
    m["f3"] = r["FEDFUNDS"] - r["FEDFUNDS"].shift(6)
    m["f4"] = ((r["CPIAUCSL"] / r["CPIAUCSL"].shift(12) - 1) * 100).shift(1)
    auf = r["BAA"] - r["AAA"]
    m["f5"] = auf - auf.shift(1).rolling(12).mean()
    m["f6"] = ((r["INDPRO"] / r["INDPRO"].shift(6) - 1) * 100).shift(1)
    ic = bot.fred("ICSA")
    m4 = ic.rolling(4).mean()
    tr = (m4 / m4.shift(26) - 1).dropna()
    tr.index = pd.DatetimeIndex(tr.index) + pd.Timedelta(days=5)                  # Donnerstag nach der Woche: veroeffentlicht
    m["f7"] = tr.groupby(tr.index.to_period("M")).last().reindex(idx).ffill(limit=1)
    m["gs10"], m["ff"], m["un"], m["usrec"] = r["GS10"], r["FEDFUNDS"], r["UNRATE"], r["USREC"]
    quellen = {k: {"von": str(v.dropna().index[0]), "bis": str(v.dropna().index[-1]), "letzter_wert": float(v.dropna().iloc[-1]), "frequenz": "monatlich"}
               for k, v in roh.items()}
    quellen["ICSA"] = {"von": ic.index[0].strftime("%Y-%m-%d"), "bis": ic.index[-1].strftime("%Y-%m-%d"), "letzter_wert": float(ic.iloc[-1]), "frequenz": "woechentlich"}
    return m, quellen


def markt() -> dict:
    """S&P 500 taeglich mit Dividenden (vor 1988 Kursindex + Shiller-Dividende, danach ^SP500TR), Nasdaq informativ."""
    t = pq.read_table(bot.DATEN / "kurse.parquet", columns=["s", "datum", "Close"],
                      filters=[("s", "in", ["^GSPC", "^SP500TR", "^IXIC", "QQQ"])]).to_pandas()
    k = {s: g.set_index("datum")["Close"].astype(float).sort_index() for s, g in t.groupby("s", observed=True)}
    for s in k:
        k[s].index = pd.DatetimeIndex(k[s].index).as_unit("ns")
    g = k["^GSPC"]
    sh = pd.read_excel(bot.DATEN / "shiller" / "ie_data.xls", sheet_name="Data", header=None, skiprows=8)
    d = pd.to_numeric(sh[0], errors="coerce")
    sh = sh[d.notna()]
    d = d[d.notna()]
    jahr = np.floor(d).astype(int)
    div = pd.Series(pd.to_numeric(sh[2], errors="coerce").values,
                    index=pd.PeriodIndex([pd.Period(year=int(j), month=int(round((x - j) * 100)), freq="M") for x, j in zip(d, jahr)]))
    div = div[~div.index.duplicated(keep="last")].ffill()
    per = g.index.to_period("M")
    ende = g.groupby(per).last()
    tage = g.groupby(per).size()
    zuschlag = (div.reindex(ende.index).ffill() / 12 / ende.shift(1) / tage).reindex(per).values       # Dividende je Handelstag
    nachbau = (1 + g.pct_change().fillna(0.0) + np.nan_to_num(zuschlag)).cumprod()
    echt = k["^SP500TR"]
    start = echt.index[0]
    sp = pd.concat([nachbau[nachbau.index < start] * (echt.iloc[0] / nachbau[start]), echt])
    gem = nachbau[nachbau.index >= start]
    jahre = (gem.index[-1] - gem.index[0]).days / 365.25
    pa = lambda s: (s.iloc[-1] / s.iloc[0]) ** (1 / jahre) - 1
    nas = k["^IXIC"]
    q = k["QQQ"]
    nasdaq = pd.concat([nas[nas.index < q.index[0]] * (q.iloc[0] / nas[q.index[0]]), q])
    return {"sp": sp, "kurs": g, "nasdaq": nasdaq,
            "pruefung": {"nachbau_gegen_sp500tr_von": start.strftime("%Y-%m-%d"), "abweichung_pa_punkte": round((pa(gem) - pa(echt[echt.index >= start])) * 100, 2),
                         "echt_pa": round(pa(echt) * 100, 2), "dividende_shiller_bis": str(div.dropna().index[-1])}}


def monatswerte(tag: pd.Series) -> pd.DataFrame:
    """Je Monat: Schluss am Monatsende, Schluss am ersten Handelstag (Ausfuehrung), Renditen danach/davor, Rueckgang >= 20 %."""
    per = tag.index.to_period("M")
    df = pd.DataFrame({"ende": tag.groupby(per).last(), "ende_tag": pd.Series(tag.index, index=per).groupby(level=0).last(),
                       "erster_tag": pd.Series(tag.index, index=per).groupby(level=0).first()})
    df = df.reindex(pd.period_range(df.index[0], df.index[-1], freq="M"))
    for h in (3, 6, 12):
        df[f"r{h}"] = df["ende"].shift(-h) / df["ende"] - 1
    df["davor6"] = df["ende"] / df["ende"].shift(6) - 1
    werte, tage = tag.values, tag.index.values
    tief = np.full(len(df), np.nan)
    for i in range(len(df) - 12):
        a, b = np.searchsorted(tage, df["ende_tag"].values[i], side="right"), np.searchsorted(tage, df["ende_tag"].values[i + 12], side="right")
        if b > a:
            tief[i] = werte[a:b].min() / df["ende"].values[i] - 1
    df["tief12"] = tief
    df["r20"] = np.where(np.isnan(tief), np.nan, tief <= -0.20)
    df["hoeher12"] = np.where(df["r12"].isna(), np.nan, df["r12"] > 0)
    df["unter10"] = np.where(df["ende"].rolling(10).mean().isna(), np.nan, df["ende"] < df["ende"].rolling(10).mean())
    return df


# ================================================================= Modell (fortlaufend)
def logit(X: np.ndarray, y: np.ndarray):
    mu, sd = X.mean(axis=0), X.std(axis=0)
    sd[sd == 0] = 1.0
    A = np.c_[np.ones(len(X)), (X - mu) / sd]
    w = np.zeros(A.shape[1])
    straf = np.r_[0.0, np.full(A.shape[1] - 1, RIDGE)]
    for _ in range(100):
        p = 1 / (1 + np.exp(-np.clip(A @ w, -30, 30)))
        schritt = np.linalg.solve(A.T @ (A * (p * (1 - p))[:, None]) + np.diag(straf) + 1e-9 * np.eye(len(w)), A.T @ (p - y) + straf * w)
        w -= schritt
        if np.abs(schritt).max() < 1e-8:
            break
    return lambda Z: 1 / (1 + np.exp(-np.clip(np.c_[np.ones(len(Z)), (Z - mu) / sd] @ w, -30, 30)))


def fortlaufend(X: pd.DataFrame, y: pd.Series, bekannt_nach: int, erstes_jahr: int) -> pd.DataFrame:
    """Vorhersagen fuer jedes Kalenderjahr J aus einem Modell, das nur Monate kennt, deren Ergebnis bis Ende J-1 feststand.
    bekannt_nach = Monate, bis das Ergebnis eines Monats bekannt ist. Rueckgabe je Monat: p (Modell), g (Grundquote), y."""
    da = X.notna().all(axis=1)
    out = pd.DataFrame({"p": np.nan, "g": np.nan, "y": y.reindex(X.index)}, index=X.index)
    for jahr in range(erstes_jahr, X.index[-1].year + 1):
        lern = da & y.notna() & (X.index <= P(f"{jahr - 1}-12") - bekannt_nach)
        test = da & (X.index.year == jahr)
        if lern.sum() < MIN_LERN or not test.any():
            continue
        yl = y[lern].values.astype(float)
        out.loc[test, "g"] = yl.mean()
        out.loc[test, "p"] = yl.mean() if yl.min() == yl.max() else logit(X[lern].values.astype(float), yl)(X[test].values.astype(float))
    return out


def phasen(flag: pd.Series, luecke: int = 6) -> list[tuple]:
    """Zusammenhaengende Phasen (True), Luecken unter 'luecke' Monaten zusammengefasst."""
    f = flag.fillna(False).astype(bool).values
    idx = flag.index
    out, start, letzter = [], None, None
    for i, v in enumerate(f):
        if v:
            if start is None:
                start = i
            elif i - letzter > luecke:
                out.append((idx[start], idx[letzter]))
                start = i
            letzter = i
    if start is not None:
        out.append((idx[start], idx[letzter]))
    return out


def brier(v: pd.DataFrame, rng) -> dict:
    v = v.dropna()
    bm, bg = float(((v["p"] - v["y"]) ** 2).mean()), float(((v["g"] - v["y"]) ** 2).mean())
    jahre = v.index.year.values
    je = {j: np.flatnonzero(jahre == j) for j in np.unique(jahre)}
    liste = list(je.values())
    em, eg = ((v["p"] - v["y"]) ** 2).values, ((v["g"] - v["y"]) ** 2).values
    guete = []
    for _ in range(ZIEHUNGEN):
        z = np.concatenate([liste[k] for k in rng.integers(0, len(liste), len(liste))])
        guete.append(1 - em[z].sum() / eg[z].sum() if eg[z].sum() > 0 else np.nan)
    lo, hi = np.nanpercentile(guete, [5, 95])
    kal = []
    for a, b in ((0, .10), (.10, .25), (.25, .50), (.50, .75), (.75, 1.0001)):
        t = v[(v["p"] >= a) & (v["p"] < b)]
        kal.append({"klasse": f"{a:.0%}–{min(b, 1):.0%}", "monate": int(len(t)), "vorhergesagt": round(float(t["p"].mean()) * 100, 1) if len(t) else None,
                    "eingetreten": round(float(t["y"].mean()) * 100, 1) if len(t) else None})
    return {"von": str(v.index[0]), "bis": str(v.index[-1]), "monate": int(len(v)), "ereignis_anteil": round(float(v["y"].mean()) * 100, 1),
            "phasen": len(phasen(v["y"] == 1)), "brier_modell": round(bm, 4), "brier_grundquote": round(bg, 4), "guete": round(1 - bm / bg, 3),
            "guete_spanne_90": [round(float(lo), 3), round(float(hi), 3)], "besser_als_grundquote": bool(lo > 0), "kalibrierung": kal}


# ================================================================= Stufe 1
def ziele_stufe1(m: pd.DataFrame) -> dict:
    """Die fuenf Vorhersage-Ziele der Stufe 1: Name -> (Ereignis je Monat, Monate bis das Ergebnis bekannt ist)."""
    un, ff = m["un"], m["ff"]
    return {
        "A  Arbeitslosenquote +0,5 in 12 Monaten": ((un.shift(-11) - un.shift(1) >= 0.5).where(un.shift(-11).notna() & un.shift(1).notna()), 12),
        "B1 Leitzins in 6 Monaten 0,5 tiefer": ((ff.shift(-6) <= ff - 0.5).where(ff.shift(-6).notna() & ff.notna()), 6),
        "B2 Leitzins in 12 Monaten 0,5 tiefer": ((ff.shift(-12) <= ff - 0.5).where(ff.shift(-12).notna() & ff.notna()), 12),
        "B3 Leitzins in 6 Monaten 0,5 hoeher": ((ff.shift(-6) >= ff + 0.5).where(ff.shift(-6).notna() & ff.notna()), 6),
        "B4 Leitzins in 12 Monaten 0,5 hoeher": ((ff.shift(-12) >= ff + 0.5).where(ff.shift(-12).notna() & ff.notna()), 12),
    }


def vorhersagen_kern(m: pd.DataFrame, nur=("A", "B2")) -> dict:
    """Fortlaufende Vorhersagen des Modells „Kern“ (ohne Guete-Rechnung) – fuer „gilt heute“ auf der Seite."""
    return {name[:2].strip(): fortlaufend(m[KERN], y.astype(float), k, ERSTES_JAHR)["p"] for name, (y, k) in ziele_stufe1(m).items() if name[:2].strip() in nur}


def stufe1(m: pd.DataFrame, rng) -> tuple[dict, dict, list[str]]:
    ziele = ziele_stufe1(m)
    erg, vorhersagen = {}, {}
    text = ["", "===== STUFE 1: Vorhersagen fuer Arbeitslosigkeit und Leitzins (fortlaufend, jedes Jahr nur aus frueheren Jahren gelernt) =====",
            f"{'Vorhersage':<42} {'Modell':<6} {'von':>7} {'Monate':>6} {'Ereig%':>6} {'Phasen':>6} {'Brier':>7} {'Grundq':>7} {'Guete':>7} {'90-%-Spanne':>16}  besser?"]
    for name, (y, k) in ziele.items():
        y = y.astype(float)
        for modell, spalten, start in (("Kern", KERN, ERSTES_JAHR), ("Kern+", KERN_PLUS, 1983)):
            v = fortlaufend(m[spalten], y, k, start)
            b = brier(v, rng)
            erg[f"{name} | {modell}"] = b
            if modell == "Kern":
                vorhersagen[name[:2].strip()] = v["p"]
            text.append(f"{name:<42} {modell:<6} {b['von']:>7} {b['monate']:6d} {b['ereignis_anteil']:6.1f} {b['phasen']:6d} {b['brier_modell']:7.4f} {b['brier_grundquote']:7.4f} "
                        f"{b['guete']:7.3f} {str(b['guete_spanne_90']):>16}  {'JA' if b['besser_als_grundquote'] else 'nein'}")
    text += ["", "Kalibrierung Modell „Kern“ (Klasse der Vorhersage: Monate, im Schnitt vorhergesagt %, tatsaechlich eingetreten %)"]
    for name in ziele:
        text.append(f"{name:<42} " + " | ".join(f"{c['klasse']}: {c['monate']}, {c['vorhergesagt']}, {c['eingetreten']}" for c in erg[f"{name} | Kern"]["kalibrierung"]))
    return erg, vorhersagen, text


# ================================================================= Stufe 2
def lage_auswertung(flag: pd.Series, mw: pd.DataFrame, rng) -> dict | None:
    d = pd.DataFrame({"f": flag.astype(float)}).join(mw[["r3", "r6", "r12", "davor6", "r20", "hoeher12"]], how="inner").dropna(subset=["f", "r12", "r20"])
    if d["f"].sum() < 6:
        return None
    L, f = d[d["f"] == 1], d["f"].values.astype(bool)
    r12 = d["r12"].values
    n = len(d)
    starts = rng.integers(0, n, (ZIEHUNGEN, math.ceil(n / BLOCK)))
    idx = ((starts[:, :, None] + np.arange(BLOCK)[None, None, :]) % n).reshape(ZIEHUNGEN, -1)[:, :n]
    fz, rz = f[idx], r12[idx]
    with np.errstate(invalid="ignore", divide="ignore"):
        diff = (rz * fz).sum(axis=1) / fz.sum(axis=1) - rz.mean(axis=1)
    lo, hi = np.nanpercentile(diff, [5, 95])
    ph = phasen(d["f"] == 1)
    erste = d.loc[[a for a, _ in ph]]
    stat = lambda x: {"monate": int(len(x)), "davor6": round(float(x["davor6"].mean()) * 100, 1), "r3": round(float(x["r3"].mean()) * 100, 1),
                      "r6": round(float(x["r6"].mean()) * 100, 1), "r12": round(float(x["r12"].mean()) * 100, 1), "r12_median": round(float(x["r12"].median()) * 100, 1),
                      "hoeher12": round(float(x["hoeher12"].mean()) * 100, 0), "rueckgang20": round(float(x["r20"].mean()) * 100, 0)}
    haelften = {}
    for name, teil in (("bis 1989", d[d.index < HAELFTE]), ("ab 1990", d[d.index >= HAELFTE])):
        t = teil[teil["f"] == 1]
        haelften[name] = {"monate": int(len(t)), "phasen": len(phasen(teil["f"] == 1)),
                          "unterschied_r12": round(float(t["r12"].mean() - teil["r12"].mean()) * 100, 1) if len(t) >= 6 else None}
    u = float(L["r12"].mean() - d["r12"].mean()) * 100
    h = [x["unterschied_r12"] for x in haelften.values()]
    gleich = all(x is not None for x in h) and (h[0] > 0) == (h[1] > 0)
    return {"von": str(d.index[0]), "bis": str(d.index[-1]), "phasen": len(ph), "lage": stat(L), "alle": stat(d),
            "unterschied_r12": round(u, 1), "spanne_90": [round(float(lo) * 100, 1), round(float(hi) * 100, 1)], "haelften": haelften,
            "verlaesslich": bool((lo > 0 or hi < 0) and gleich),
            "eintritt": {"phasen": int(len(erste)), "davor6": round(float(erste["davor6"].mean()) * 100, 1), "danach6": round(float(erste["r6"].mean()) * 100, 1),
                         "danach12": round(float(erste["r12"].mean()) * 100, 1), "hoeher12": round(float(erste["hoeher12"].mean()) * 100, 0)}}


def lagen_flaggen(m: pd.DataFrame, mw: pd.DataFrame, vs: dict) -> dict:
    """Die 15 Lagen der Stufe 2 je Monat (True/False, leer wo unbekannt) – jeweils mit dem Wissen vom Monatsende."""
    wo = lambda bed, da: bed.where(da)
    klassen = lambda p: {"niedrig (<15 %)": wo(p < 0.15, p.notna()), "mittel (15–40 %)": wo((p >= 0.15) & (p < 0.40), p.notna()), "hoch (>=40 %)": wo(p >= 0.40, p.notna())}
    lagen = {
        "L1 Zinskurve invertiert": wo(m["f1"] < 0, m["f1"].notna()),
        "L2 Sahm >= 0,5": wo(m["f2"] >= 0.5, m["f2"].notna()),
        "L3 Erstantraege +15 % in 26 Wochen": wo(m["f7"] >= 0.15, m["f7"].notna()),
        "L4 Leitzins +1 Punkt in 6 Monaten": wo(m["f3"] >= 1.0, m["f3"].notna()),
        "L5 Leitzins -1 Punkt in 6 Monaten": wo(m["f3"] <= -1.0, m["f3"].notna()),
        "L6 10-jaehrige +0,75 in 3 Monaten": wo(m["gs10"] - m["gs10"].shift(3) >= 0.75, m["gs10"].shift(3).notna() & m["gs10"].notna()),
        "L7 Kreditaufschlag ueber 12-M-Schnitt": wo(m["f5"] > 0, m["f5"].notna()),
        "L8 Inflation +1 Punkt gegen Vorjahr": wo(m["f4"] >= m["f4"].shift(12) + 1.0, m["f4"].shift(12).notna() & m["f4"].notna()),
        "L9 S&P 500 unter 10-Monats-Linie": mw["unter10"].astype(float).where(mw["unter10"].notna()) == 1,
    }
    lagen["L9 S&P 500 unter 10-Monats-Linie"] = lagen["L9 S&P 500 unter 10-Monats-Linie"].where(mw["unter10"].notna())
    for i, (n, s) in enumerate(klassen(vs["A"]).items()):
        lagen[f"L{10 + i} Vorhersage A {n}"] = s
    for i, (n, s) in enumerate(klassen(vs["B2"]).items()):
        lagen[f"L{13 + i} Vorhersage B2 {n}"] = s
    return lagen


def stufe2(m: pd.DataFrame, mw: pd.DataFrame, vs: dict, rng) -> tuple[dict, list[str]]:
    lagen = lagen_flaggen(m, mw, vs)
    erg = {}
    kopf = (f"{'':<40} {'von':>7} {'Monate':>6} {'Phas.':>5} | {'6M davor':>8} {'+3M':>6} {'+6M':>6} {'+12M':>6} {'Median':>6} {'hoeher%':>7} {'-20%':>5} | "
            f"{'Untersch.':>9} {'90-%-Spanne':>15} {'bis1989':>8} {'ab1990':>7}  verlaesslich?")
    text = ["", "===== STUFE 2: S&P 500 (mit Dividenden) nach festgelegten Lagen – jeweils neben allen Monaten desselben Zeitraums =====",
            "Renditen in %, Mittel; „-20%“ = Anteil der Monate mit Rueckgang von mind. 20 % binnen 12 Monaten; Untersch. = 12-Monats-Rendite Lage minus alle Monate", kopf]
    ein = ["", "Eintritt in die Lage (erster Monat jeder Phase): Rendite 6 Monate DAVOR und 6/12 Monate DANACH (Mittel ueber die Phasen)",
           f"{'':<40} {'Phasen':>6} {'6M davor':>9} {'6M danach':>10} {'12M danach':>11} {'hoeher%':>8}"]
    for name, flag in lagen.items():
        a = lage_auswertung(flag, mw, rng)
        if a is None:
            text.append(f"{name:<40} zu wenige Monate")
            continue
        erg[name] = a
        z = lambda s: f"{s['davor6']:8.1f} {s['r3']:6.1f} {s['r6']:6.1f} {s['r12']:6.1f} {s['r12_median']:6.1f} {s['hoeher12']:7.0f} {s['rueckgang20']:5.0f}"
        hh = [("   –" if x["unterschied_r12"] is None else f"{x['unterschied_r12']:+.1f}") for x in a["haelften"].values()]
        text.append(f"{name:<40} {a['von']:>7} {a['lage']['monate']:6d} {a['phasen']:5d} | {z(a['lage'])} | {a['unterschied_r12']:+9.1f} {str(a['spanne_90']):>15} {hh[0]:>8} {hh[1]:>7}  "
                    f"{'JA' if a['verlaesslich'] else 'nein'}")
        text.append(f"{'   alle Monate im selben Zeitraum':<40} {'':>7} {a['alle']['monate']:6d} {'':>5} | {z(a['alle'])} |")
        e = a["eintritt"]
        ein.append(f"{name:<40} {e['phasen']:6d} {e['davor6']:9.1f} {e['danach6']:10.1f} {e['danach12']:11.1f} {e['hoeher12']:8.0f}")
    return erg, text + ein


# ================================================================= Stufe 3
def quote(pr: pd.Series, ph: pd.Series) -> pd.Series:
    q = pd.Series(0.5, index=pr.index)
    q[(pr < 0.20) & (ph >= 0.60)] = 1.0
    q[(pr >= 0.40) | (ph < 0.40)] = 0.0
    return q.where(pr.notna() & ph.notna())


def depot(q: pd.Series, tag: pd.Series, mw: pd.DataFrame, zins: pd.Series, kosten: float = KOSTEN) -> pd.DataFrame:
    """Quote q[M] (Entscheidung am Monatsende M) wird zum Schluss des ersten Handelstags von M+1 umgesetzt.
    Rueckgabe je Handelstag: Depotwert und Quote. Start = erste Ausfuehrung, Startwert 100."""
    q = q.dropna()
    ausf = {mw.loc[mon + 1, "erster_tag"]: ziel for mon, ziel in q.items() if (mon + 1) in mw.index and pd.notna(mw.loc[mon + 1, "erster_tag"])}
    tage = tag.index[tag.index >= min(ausf)]
    kurs = tag.reindex(tage).values
    z = (zins.shift(1).reindex(tage.to_period("M")).ffill().fillna(0.0).values) / 100
    aktie = bar = 0.0
    wert, anteil = np.empty(len(tage)), np.empty(len(tage))
    bar = 100.0
    for i, t in enumerate(tage):
        if i:
            aktie *= kurs[i] / kurs[i - 1]
            bar *= 1 + z[i] * (tage[i] - tage[i - 1]).days / 365
        if t in ausf:
            gesamt = aktie + bar
            um = ausf[t] * gesamt - aktie
            if um > 0:
                um = min(um, bar / (1 + kosten))                 # Kauf nur aus vorhandenem Cash (Kosten eingerechnet)
            kost = abs(um) * kosten
            aktie, bar = aktie + um, bar - um - kost
        wert[i], anteil[i] = aktie + bar, aktie / (aktie + bar)
    return pd.DataFrame({"wert": wert, "quote": anteil}, index=tage)


def kennzahl(d: pd.DataFrame, zins: pd.Series, von=None, bis=None) -> dict:
    a = max(int(d.index.searchsorted(von)) - 1, 0) if von is not None else 0     # Vortag als Ausgangswert
    d = d.iloc[a:]
    d = d[d.index <= (bis or d.index[-1])]
    w = d["wert"]
    jahre = (w.index[-1] - w.index[0]).days / 365.25
    mon = w.groupby(w.index.to_period("M")).last()
    r = mon.pct_change().dropna()
    ex = r - (zins.shift(1).reindex(r.index).ffill().fillna(0.0) / 1200)
    return {"von": w.index[0].strftime("%Y-%m-%d"), "bis": w.index[-1].strftime("%Y-%m-%d"),
            "rendite_pa": round(((w.iloc[-1] / w.iloc[0]) ** (1 / jahre) - 1) * 100, 2) if jahre > 0 else None,
            "gesamt": round(float(w.iloc[-1] / w.iloc[0] - 1) * 100, 1),
            "max_rueckgang": round(float((w / w.cummax() - 1).min()) * 100, 1),
            "sharpe": round(float(ex.mean() / ex.std() * math.sqrt(12)), 2) if len(ex) > 11 and ex.std() > 0 else None,
            "zeit_im_markt": round(float(d["quote"].mean()) * 100, 0)}


TEILE = [("1970er", "1970-01-01", "1979-12-31"), ("1980er", "1980-01-01", "1989-12-31"), ("1990er", "1990-01-01", "1999-12-31"),
         ("2000er", "2000-01-01", "2009-12-31"), ("2010er", "2010-01-01", "2019-12-31"), ("2020–2026", "2020-01-01", "2026-12-31"),
         ("2000–2002", "2000-01-01", "2002-12-31"), ("2007–2009", "2007-01-01", "2009-12-31"), ("2020", "2020-01-01", "2020-12-31"), ("2022", "2022-01-01", "2022-12-31")]


def stufe3(m: pd.DataFrame, mk: dict, mw: pd.DataFrame, vs: dict, rng) -> tuple[dict, list[str]]:
    zins = _monat("TB3MS")
    ph1, pr1 = fortlaufend(m[KERN], mw["hoeher12"].reindex(m.index), 12, ERSTES_JAHR), fortlaufend(m[KERN], mw["r20"].reindex(m.index), 12, ERSTES_JAHR)
    X2 = pd.DataFrame({"A": vs["A"], "B2": vs["B2"], "B4": vs["B4"]})
    ph2, pr2 = fortlaufend(X2, mw["hoeher12"].reindex(m.index), 12, 1986), fortlaufend(X2, mw["r20"].reindex(m.index), 12, 1986)
    q1, q2 = quote(pr1["p"], ph1["p"]), quote(pr2["p"], ph2["p"])
    unter = mw["unter10"].reindex(m.index)
    q3 = pd.Series(np.where((unter == 1) & (q1 < 1), 0.0, 1.0), index=m.index).where(q1.notna() & unter.notna())
    trend = pd.Series(np.where(unter == 1, 0.0, 1.0), index=m.index).where(unter.notna())
    halten = pd.Series(1.0, index=m.index)
    erg = {"vorhersage_guete": {"V1 pH (hoeher in 12 M)": brier(ph1, rng), "V1 pR (Rueckgang 20 %)": brier(pr1, rng),
                                "V2 pH (hoeher in 12 M)": brier(ph2, rng), "V2 pR (Rueckgang 20 %)": brier(pr2, rng)}}
    text = ["", "===== STUFE 3: Aktienquote aus den fortlaufenden Vorhersagen – gegen kaufen und halten und die 10-Monats-Trend-Regel =====",
            "Guete der Markt-Vorhersagen (wie Stufe 1):",
            f"{'':<28} {'von':>7} {'Monate':>6} {'Ereig%':>6} {'Phasen':>6} {'Brier':>7} {'Grundq':>7} {'Guete':>7} {'90-%-Spanne':>16}  besser?"]
    for n, b in erg["vorhersage_guete"].items():
        text.append(f"{n:<28} {b['von']:>7} {b['monate']:6d} {b['ereignis_anteil']:6.1f} {b['phasen']:6d} {b['brier_modell']:7.4f} {b['brier_grundquote']:7.4f} {b['guete']:7.3f} "
                    f"{str(b['guete_spanne_90']):>16}  {'JA' if b['besser_als_grundquote'] else 'nein'}")
    kopf = f"{'':<34} {'% p.a.':>7} {'maxRü':>7} {'Sharpe':>7} {'im Markt%':>9}"
    for markt_name, tag, mwx in (("S&P 500 mit Dividenden", mk["sp"], mw), ("NASDAQ (informativ: Composite ohne Dividenden, ab 03/1999 QQQ)", mk["nasdaq"], monatswerte(mk["nasdaq"]))):
        if tag is not mk["sp"]:
            ux = mwx["unter10"].reindex(m.index)
            q3x = pd.Series(np.where((ux == 1) & (q1 < 1), 0.0, 1.0), index=m.index).where(q1.notna() & ux.notna())
            trendx = pd.Series(np.where(ux == 1, 0.0, 1.0), index=m.index).where(ux.notna())
        else:
            q3x, trendx = q3, trend
        for fenster, start, regeln in (("ab 1970", q1.dropna().index[0], {"V1 Makro direkt": q1, "V3 Makro-bestaetigter Trend": q3x}),
                                       ("ab 1986", q2.dropna().index[0], {"V2 zweistufig": q2, "V1 Makro direkt": q1, "V3 Makro-bestaetigter Trend": q3x})):
            start = max(start, mwx.index[11])
            laeufe = {"kaufen und halten": depot(halten[halten.index >= start], tag, mwx, zins, kosten=0.0), "Trend-Regel 10 Monate": depot(trendx[trendx.index >= start], tag, mwx, zins)}
            laeufe |= {n: depot(q[q.index >= start], tag, mwx, zins) for n, q in regeln.items()}
            block = {n: kennzahl(d, zins) for n, d in laeufe.items()}
            text += ["", f"--- {markt_name}, Fenster {fenster}: erste Ausfuehrung {block['kaufen und halten']['von']}, Ende {block['kaufen und halten']['bis']}", kopf]
            text += [f"{n:<34} {k['rendite_pa']:7.2f} {k['max_rueckgang']:7.1f} {k['sharpe']:7.2f} {k['zeit_im_markt']:9.0f}" for n, k in block.items()]
            teile = {}
            if tag is mk["sp"]:
                text.append("Teilzeitraeume: Rendite % p.a. bzw. bei einzelnen Jahren Gesamtrendite (groesster Rueckgang %)")
                text.append(f"{'':<12}" + "".join(f"{n[:26]:>28}" for n in laeufe))
                for name, a, b in TEILE:
                    if pd.Timestamp(b) < laeufe["kaufen und halten"].index[0]:
                        continue
                    zeile = {}
                    for n, d in laeufe.items():
                        k = kennzahl(d, zins, pd.Timestamp(a), pd.Timestamp(b))
                        zeile[n] = {"rendite": k["gesamt"] if name in ("2020", "2022") else k["rendite_pa"], "max_rueckgang": k["max_rueckgang"], "zeit_im_markt": k["zeit_im_markt"]}
                    teile[name] = zeile
                    text.append(f"{name:<12}" + "".join("{:>28}".format("{:.1f} ({:.1f})".format(v["rendite"], v["max_rueckgang"])) for v in zeile.values()))
            erg[f"{markt_name} | {fenster}"] = {"gesamt": block, "teile": teile}
    anteile = lambda q: {str(k): round(float(v) * 100, 0) for k, v in q.dropna().value_counts(normalize=True).sort_index().items()}
    erg["quoten_anteil_monate"] = {"V1": anteile(q1), "V2": anteile(q2), "V3": anteile(q3), "Trend": anteile(trend[trend.index >= q1.dropna().index[0]])}
    text += ["", f"Anteil der Monate je Quote (0 / 50 / 100 %): V1 {erg['quoten_anteil_monate']['V1']}, V2 {erg['quoten_anteil_monate']['V2']}, "
                 f"V3 {erg['quoten_anteil_monate']['V3']}, Trend {erg['quoten_anteil_monate']['Trend']}"]
    raus = phasen(q1 < 1)
    text.append("V1 – Phasen mit Quote unter 100 %: " + ", ".join(f"{a}–{b}" for a, b in raus))
    erg["v1_phasen_unter_100"] = [[str(a), str(b)] for a, b in raus]
    return erg, text


def main():
    t0 = time.time()
    rng = np.random.default_rng(20261129)
    m, quellen = makro()
    mk = markt()
    mw = monatswerte(mk["sp"])
    m = m.reindex(pd.period_range("1919-01", mw.index[-1], freq="M"))
    text = ["MAKRO-PRUEFUNG IN DREI STUFEN (alles vorab festgelegt in bot_makro_vorab.md)", "",
            "Datenquellen: " + "; ".join(f"{k} {v['von']} bis {v['bis']} ({v['frequenz']}, letzter Wert {v['letzter_wert']})" for k, v in quellen.items()),
            f"S&P 500: ^GSPC taeglich {mk['kurs'].index[0].strftime('%Y-%m-%d')} bis {mk['kurs'].index[-1].strftime('%Y-%m-%d')}; mit Dividenden ab 1988 ^SP500TR, davor Kursindex + Shiller-Dividende "
            f"(Nachbau gegen ^SP500TR ab {mk['pruefung']['nachbau_gegen_sp500tr_von']}: {mk['pruefung']['abweichung_pa_punkte']:+.2f} Punkte pro Jahr bei {mk['pruefung']['echt_pa']} % p.a.)",
            f"Rezessionen laut USREC seit 1970 (nur zur Beschreibung): {len(phasen(m['usrec'][m.index >= P('1970-01')] == 1, 1))}"]
    e1, vs, t1 = stufe1(m, rng)
    e2, t2 = stufe2(m, mw, vs, rng)
    e3, t3 = stufe3(m, mk, mw, vs, rng)
    text += t1 + t2 + t3 + ["", f"Laufzeit {time.time() - t0:.0f} s"]
    aus = {"erstellt": time.strftime("%Y-%m-%d %H:%M:%S"), "quellen": quellen, "sp500": mk["pruefung"], "stufe1": e1, "stufe2": e2, "stufe3": e3}
    bot.BERICHT.mkdir(parents=True, exist_ok=True)
    (bot.BERICHT / "makro.json").write_text(json.dumps(aus, ensure_ascii=False, indent=1, default=lambda x: x.item() if hasattr(x, "item") else str(x)))
    (bot.BERICHT / "makro.txt").write_text("\n".join(text) + "\n")
    (Path(__file__).resolve().parent / "bot_makro_ergebnis.txt").write_text("\n".join(text) + "\n")
    print("\n".join(text))


if __name__ == "__main__":
    main()
