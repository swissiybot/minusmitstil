"""Plausibilitaetspruefungen zur Bot-Rueckrechnung (bot.py). Jede Pruefung rechnet wirklich und druckt ihr Ergebnis.

  1. QQQ/SPY „kaufen und halten“ gegen eine unabhaengige Nachrechnung direkt aus der Kursdatei (anderer Rechenweg).
  2. Zukunftswissen: Kursdaten und Reihen nach dem Stichtag wegschneiden, alles neu rechnen, mit der vollen Rechnung
     vergleichen (Regime-Signale, Quote, Marktbreite, ATR, Linien, Ampel, Punktzahlen und Rangfolge muessen gleich sein).
  3. Kosten 0 gegen 0,10 %: Unterschied der Jahresrendite gegen die Erwartung aus dem Umschlag.
  4. Einzelne Geschaefte von Hand: Kauf zum naechsten Eroeffnungskurs, Stopp zum Stopp-Kurs bzw. Eroeffnungskurs.

Aufruf: python bot_pruefung.py
"""
import json
import sys
import time

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

import bot


def p1_vergleichswerte(m, aus):
    print("\n=== 1. QQQ/SPY gegen unabhaengige Nachrechnung ===")
    erg = []
    for zname, start in bot.ZEITRAEUME.items():
        for s in ("QQQ", "SPY"):
            k = bot.kennzahlen(bot.kontrolle_halten(m, [s], start), m)
            d = pq.read_table(bot.DATEN / "kurse.parquet", filters=[("s", "==", s)]).to_pandas().set_index("datum").sort_index()
            nach = d[d.index > pd.Timestamp(start)]
            vor = d[d.index <= pd.Timestamp(start)]
            kauf = float(nach["Open"].iloc[0])
            reihe = pd.concat([pd.Series([kauf], index=[vor.index[-1]]), nach["Close"].astype(float)])
            jahre = (reihe.index[-1] - reihe.index[0]).days / 365.25
            cagr = ((reihe.iloc[-1] / kauf) ** (1 / jahre) - 1) * 100
            dd = float((reihe / reihe.cummax() - 1).min()) * 100
            z = {"zeitraum": zname, "wert": s, "bot_py_rendite": k["rendite_pa"], "nachrechnung_rendite": round(cagr, 2),
                 "bot_py_rueckgang": k["max_rueckgang"], "nachrechnung_rueckgang": round(dd, 1),
                 "kauf_am": nach.index[0].strftime("%Y-%m-%d"), "kaufkurs": round(kauf, 4), "letzter_kurs": round(float(reihe.iloc[-1]), 4)}
            print(z)
            erg.append(z)
    aus["vergleichswerte"] = erg


def p2_zukunftswissen(roh, m, aus):
    print("\n=== 2. Test auf Zukunftswissen (Daten nach dem Stichtag abgeschnitten) ===")
    faelle = [("woche", "2016-02-12"), ("woche", "2020-03-20"), ("woche", "2022-06-17"), ("woche", "2025-04-17"),
              ("monat", "2018-10-31"), ("monat", "2023-03-31"), ("monat", "2026-04-30")]
    erg = []
    for modus, tag in faelle:
        t0 = time.time()
        k = bot.Markt(roh, bis=tag)
        i = len(k.kal) - 1
        assert k.kal[i] == pd.Timestamp(tag) and m.kal[i] == k.kal[i] and m.tage(modus)[i], (modus, tag)
        abw = {}
        spaeter = [s for s in m.sym if s not in k.spalte]          # Werte, die es am Stichtag noch nicht gab
        assert m.C[spaeter].iloc[:i + 1].isna().all().all()
        for name in ("O", "H", "L", "C", "ATR", "S10", "S40", "AMP"):
            voll = getattr(m, name)[k.sym].values[:i + 1]
            abw[name] = float(np.nanmax(np.abs(getattr(k, name).values - voll)))
            assert (np.isnan(getattr(k, name).values) == np.isnan(voll)).all(), name
        abw["signale"] = float(np.nanmax(np.abs(k.sig.values - m.sig.values[:i + 1])))
        assert (k.sig.isna().values == m.sig.isna().values[:i + 1]).all()
        abw["breite"] = float(np.nanmax(np.abs(k.breite.values - m.breite.values[:i + 1])))
        qk, qm = k.quote(modus), m.quote(modus)[:i + 1]
        abw["quote"] = float(np.nanmax(np.abs(qk - qm)))
        assert (np.isnan(qk) == np.isnan(qm)).all()
        gleich_rang = True
        for uni in ("etf+btc", "n100", "etf+btc+n100pit"):
            a, b = k.tabelle(uni, modus, i), m.tabelle(uni, modus, i)
            gleich_rang &= list(a.index) == list(b.index)
            abw["punktzahl " + uni] = float(np.abs(a.values - b.reindex(a.index).values).max()) if list(a.index) == list(b.index) else float("nan")
        z = {"modus": modus, "stichtag": tag, "rangfolge_gleich": bool(gleich_rang), "groesste_abweichung": max(abw.values()),
             "werte_in_tabelle": int(len(b)), "sekunden": round(time.time() - t0)}
        print(z, {n: v for n, v in abw.items() if v > 0})
        erg.append(z | {"abweichungen": abw})
    aus["zukunftswissen"] = erg
    print("Ergebnis:", "ALLES IDENTISCH" if all(e["rangfolge_gleich"] and e["groesste_abweichung"] == 0 for e in erg) else "ABWEICHUNGEN – siehe oben")


def p3_kosten(m, aus):
    print("\n=== 3. Kosten 0 gegen 0,10 % ===")
    erg = []
    for uni, modus in (("n100", "woche"), ("etf+btc", "monat")):
        a = bot.kennzahlen(bot.simuliere(m, uni, modus, "2014-12-31"), m)
        b = bot.kennzahlen(bot.simuliere(m, uni, modus, "2014-12-31", kosten=0.0), m)
        z = {"universum": uni, "modus": modus, "rendite_mit": a["rendite_pa"], "rendite_ohne": b["rendite_pa"],
             "unterschied": round(b["rendite_pa"] - a["rendite_pa"], 2), "umschlag_pa": a["umschlag_pa"],
             "erwartet_etwa": round(a["umschlag_pa"] * 2 * bot.KOSTEN * 100, 2), "kosten_gesamt": a["kosten_gesamt"]}
        print(z)
        erg.append(z)
    aus["kosten"] = erg


def p4_von_hand(m, aus):
    print("\n=== 4. Einzelne Geschaefte von Hand ===")
    erg = bot.simuliere(m, "n100", "woche", "2014-12-31", protokoll=True)
    log = pd.DataFrame(erg["log"], columns=["tag", "s", "art", "grund", "kurs", "menge"])
    roh = {}
    faelle, fehler = [], 0

    def kerzen(s):
        if s not in roh:
            roh[s] = pq.read_table(bot.DATEN / "kurse.parquet", filters=[("s", "==", s)]).to_pandas().set_index("datum").sort_index().astype({"Open": float, "High": float, "Low": float, "Close": float})
        return roh[s]

    # (a) alle Kaeufe: Kurs = Eroeffnungskurs des Tages nach einem Wochenschluss
    for z in log[log["art"] == "Kauf"].itertuples():
        d = kerzen(z.s)
        tag = pd.Timestamp(z.tag)
        vortag = m.kal[m.kal.searchsorted(tag) - 1]
        ok = abs(d.loc[tag, "Open"] - z.kurs) < 1e-3 and m.ist_we[m.kal.searchsorted(vortag)]
        fehler += not ok
    print(f"(a) {int((log['art'] == 'Kauf').sum())} Kaeufe geprueft: Kaufkurs = Eroeffnung am Handelstag nach einem Wochenschluss – Abweichungen: {fehler}")
    # (b) alle Stopps: Tagestief <= Stopp; Kurs = Stopp oder (bei Luecke) Eroeffnung, nie besser
    stopps = log[log["grund"] == "Stopp"]
    luecken = f2 = 0
    for z in stopps.itertuples():
        d = kerzen(z.s).loc[pd.Timestamp(z.tag)]
        if abs(z.kurs - d["Open"]) < 1e-3:
            luecken += 1
        ok = d["Low"] <= z.kurs + 1e-3 and z.kurs <= d["Open"] + 1e-3 and z.kurs <= d["High"] + 1e-3
        f2 += not ok
    print(f"(b) {len(stopps)} Stopps geprueft: Kurs liegt zwischen Tagestief und Eroeffnung – Abweichungen: {f2}; davon mit Kursluecke zum Eroeffnungskurs: {luecken}")
    # (c) drei Geschaefte ausfuehrlich
    for grund in ("Stopp", "Teilverkauf +2R", "Zeit-Stopp"):
        z = log[log["grund"] == grund].iloc[len(log[log["grund"] == grund]) // 2]
        kauf = log[(log["s"] == z.s) & (log["art"] == "Kauf") & (log["tag"] <= z.tag)].iloc[-1]
        d = kerzen(z.s)
        i_sig = m.kal.searchsorted(pd.Timestamp(kauf.tag)) - 1
        t = m.tabelle("n100", "woche", i_sig)
        j = m.spalte[z.s]
        c, a, s10, s40 = (m._np[f][i_sig, j] for f in ("C", "ATR", "S10", "S40"))
        fall = {"wert": z.s, "signal_am": m.kal[i_sig].strftime("%Y-%m-%d"), "rang": int(t.loc[z.s, "rang"]), "punktzahl": round(float(t.loc[z.s, "score"]), 1),
                "schluss_am_signaltag": round(c, 4), "wochen_atr": round(a, 4), "schnitt_10w": round(s10, 4), "linie_40w": round(s40, 4),
                "abstand_in_atr": round((c - s10) / a, 2), "kauf_am": kauf.tag, "kaufkurs": kauf.kurs,
                "eroeffnung_laut_kursdatei": round(float(d.loc[pd.Timestamp(kauf.tag), "Open"]), 4),
                "anfangsstopp_kauf_minus_3atr": round(kauf.kurs - 3 * a, 4), "ziel_kauf_plus_6atr": round(kauf.kurs + 6 * a, 4),
                "verkauf": grund, "verkauf_am": z.tag, "verkaufskurs": z.kurs,
                "kerze_verkaufstag": {k: round(float(v), 4) for k, v in d.loc[pd.Timestamp(z.tag), ["Open", "High", "Low", "Close"]].items()},
                "ergebnis_prozent_ohne_kosten": round((z.kurs / kauf.kurs - 1) * 100, 2)}
        print(json.dumps(fall, ensure_ascii=False, default=lambda x: x.item()))
        faelle.append(fall)
    aus["von_hand"] = {"kaeufe_geprueft": int((log["art"] == "Kauf").sum()), "kauf_abweichungen": int(fehler), "stopps_geprueft": int(len(stopps)),
                       "stopp_abweichungen": int(f2), "stopps_mit_luecke": int(luecken), "faelle": faelle}


def main():
    t0 = time.time()
    roh = bot.rohdaten()
    m = bot.Markt(roh)
    aus = {}
    if "nur2" not in sys.argv:
        p1_vergleichswerte(m, aus)
        p3_kosten(m, aus)
        p4_von_hand(m, aus)
    p2_zukunftswissen(roh, m, aus)
    bot.BERICHT.mkdir(parents=True, exist_ok=True)
    (bot.BERICHT / ("pruefung2.json" if "nur2" in sys.argv else "pruefung.json")).write_text(json.dumps(aus, ensure_ascii=False, indent=1, default=lambda x: x.item()))
    print(f"\nPruefungen fertig in {time.time() - t0:.0f} s")


if __name__ == "__main__":
    main()
