"""Bot – Forschungsrunde 2: Haertetests fuer die Familien, die in der Pruefzeit ein Ziel erreicht haben.

Nur zur Einordnung, KEINE Neuauswahl: Die festgeschriebenen Einstellungen (bot_festgelegt.json) und das Ergebnis des
einen Prueflaufs (forschung.json) bleiben, wie sie sind. Was hier gerechnet wird, steht in bot_vorab.md, Abschnitt 6.
Zusaetzlich (nicht vorab genannt, rein beschreibend): bei Hebel-Familien „gleicher Hebel ohne Schalter“, bei der
Auswahl-Familie der Beitrag der einzelnen Werte.

Aufruf: python bot_haertetest.py
"""
import json
import time

import numpy as np
import pandas as pd

import bot
import bot_forschung as F

TEILE = {"2017–2019": ("2016-12-30", "2019-12-31"), "2020–2021": ("2019-12-31", "2021-12-31"), "2022": ("2021-12-31", "2022-12-30"),
         "2023–2026": ("2022-12-30", "2026-11-20")}
ZUFALL = 500


def teil(eq: pd.Series, von: str, bis: str) -> dict:
    s = eq[(eq.index >= von) & (eq.index <= bis)]
    return {"rendite": round(float(s.iloc[-1] / s.iloc[0] - 1) * 100, 1), "max_rueckgang": round(float((s / s.cummax() - 1).min()) * 100, 1)}


def unter_wasser(eq: pd.Series) -> dict:
    hoch = eq.cummax()
    unter = eq < hoch
    laengste, start, beste = 0, None, (None, None)
    for tag, u in unter.items():
        if u and start is None:
            start = tag
        if (not u) and start is not None:
            if (tag - start).days > laengste:
                laengste, beste = (tag - start).days, (start, tag)
            start = None
    if start is not None and (eq.index[-1] - start).days > laengste:
        laengste, beste = (eq.index[-1] - start).days, (start, None)
    mon = eq.resample("ME").last().pct_change().dropna()
    return {"laengste_zeit_unter_hoechststand_tage": int(laengste), "von": beste[0].strftime("%Y-%m-%d") if beste[0] is not None else None,
            "bis": beste[1].strftime("%Y-%m-%d") if beste[1] is not None else "noch nicht erholt",
            "schlechtester_monat": [mon.idxmin().strftime("%Y-%m"), round(float(mon.min()) * 100, 1)]}


def zufall_A(m, e: dict, start: str, wechsel: dict, rng) -> dict:
    """Zufalls-Depot: gleiche Tage, gleich viele Werte, gleiche Quote/Grenzen, je Entscheidung gleich viele Wechsel – aber zufaellige Werte."""
    return F.ziele_A(m, e, start, zufall=rng, wechsel=wechsel)


def main():
    t0 = time.time()
    erg = json.loads((bot.BERICHT / "forschung.json").read_text())
    fest = json.loads(F.FESTGELEGT.read_text())["festgelegt"]
    m = bot.Markt(F.daten())
    start = F.PRUEF_START
    qqq_lauf = F.fahre(m, {int(m.kal.searchsorted(pd.Timestamp(start))): {"QQQ": 1.0}}, start, kosten=0.0)
    qqq = bot.kennzahlen(qqq_lauf, m)
    aus, text = {}, [f"HAERTETESTS – Pruefzeit {start} bis {m.kal[-1].strftime('%Y-%m-%d')}; QQQ: {qqq['rendite_pa']:.2f} % p.a., {qqq['max_rueckgang']:.1f} %, Sharpe {qqq['sharpe']:.2f}"]
    heute = bot.kennzahlen(bot.kontrolle_halten(m, m.roh["n100"], start, kosten=bot.KOSTEN), m)
    damals = bot.kennzahlen(bot.kontrolle_gleich(m, "n100pit", start), m)
    aus["verzerrung"] = {"heutige_mitglieder_halten": F.KURZ(heute), "mitglieder_damals_gleichgewichtet": F.KURZ(damals), "qqq": F.KURZ(qqq),
                         "abstand_heutige_minus_qqq": round(heute["rendite_pa"] - qqq["rendite_pa"], 2),
                         "abstand_damals_minus_qqq": round(damals["rendite_pa"] - qqq["rendite_pa"], 2)}
    for name, f in erg["familien"].items():
        if f["urteil"] == "verfehlt":
            continue
        familie, festteil = F.UNTERFAMILIEN[name]
        e = f["einstellung"]
        z = F.ziele(m, name, e, start)
        lauf = F.fahre(m, z, start)
        kz = bot.kennzahlen(lauf, m)
        assert kz["rendite_pa"] == f["pruefzeit"]["rendite_pa"] and kz["max_rueckgang"] == f["pruefzeit"]["max_rueckgang"], name
        h = {"urteil": f["urteil"], "einstellung": e, "pruefzeit": F.KURZ(kz)}
        text += ["", f"########## {name} – {f['urteil']} – {json.dumps(e, ensure_ascii=False)}", F.KOPF, F.zeile("QQQ kaufen und halten", qqq), F.zeile(name + " (Prueflauf)", kz)]
        # (a) Nachbarn: das ganze Raster der Unterfamilie in der Pruefzeit
        nachbarn = [(x, F.messen(m, name, x, start)) for x in F.raster(familie)]
        urteile = [F.ziel_urteil(k, qqq) for _, k in nachbarn]
        rend = sorted((k["rendite_pa"] for _, k in nachbarn), reverse=True)
        h["a_nachbarn"] = {"anzahl": len(nachbarn), "hauptziel": urteile.count("HAUPTZIEL erreicht"), "nebenziel": urteile.count("Nebenziel erreicht"),
                           "rendite_ueber_qqq": sum(k["rendite_pa"] > qqq["rendite_pa"] for _, k in nachbarn),
                           "rang_der_gewaehlten_nach_rendite": rend.index(kz["rendite_pa"]) + 1,
                           "rendite_spanne": [rend[-1], float(np.median(rend)), rend[0]],
                           "alle": [{"einstellung": x, **F.KURZ(k), "urteil": u} for (x, k), u in zip(nachbarn, urteile)]}
        text += ["(a) Nachbar-Einstellungen in der Pruefzeit (ganzes Raster):"] + [
            F.zeile(("-> " if x == {k2: v for k2, v in e.items() if k2 in x} else "   ") + json.dumps(x, ensure_ascii=False, separators=(",", ":")).replace('"', ""), k) + "  " + u
            for (x, k), u in zip(nachbarn, urteile)]
        text.append(f"    {urteile.count('HAUPTZIEL erreicht')} von {len(nachbarn)} erreichen das Hauptziel, {urteile.count('Nebenziel erreicht')} das Nebenziel; "
                    f"Rendite ueber QQQ: {h['a_nachbarn']['rendite_ueber_qqq']}; Rendite kleinste/mittlere/groesste: {rend[-1]:.2f} / {np.median(rend):.2f} / {rend[0]:.2f}; "
                    f"gewaehlte Einstellung auf Rang {h['a_nachbarn']['rang_der_gewaehlten_nach_rendite']}")
        # (b) Zufalls-Vergleich
        if familie == "A":
            voll = festteil | e
            rng = np.random.default_rng(20261129)
            zr, zd = [], []
            for _ in range(ZUFALL):
                k = bot.kennzahlen(F.fahre(m, zufall_A(m, voll, start, z["_wechsel"], rng), start), m)
                zr.append(k["rendite_pa"]); zd.append(k["max_rueckgang"])
            zr, zd = np.array(zr), np.array(zd)
            h["b_zufall"] = {"depots": ZUFALL, "rang_der_regel": int((zr > kz["rendite_pa"]).sum()) + 1,
                             "zufall_rendite_p5_median_p95_max": [round(float(x), 2) for x in (*np.percentile(zr, [5, 50, 95]), zr.max())],
                             "zufall_rueckgang_median": round(float(np.median(zd)), 1), "anteil_zufall_ueber_qqq": round(float((zr > qqq["rendite_pa"]).mean()) * 100, 1),
                             "anteil_zufall_mit_hauptziel": round(float(((zr > qqq["rendite_pa"]) & (zd >= qqq["max_rueckgang"])).mean()) * 100, 1)}
            b = h["b_zufall"]
            text.append(f"(b) {ZUFALL} Zufalls-Depots (gleiche Tage, 5 Werte, gleiche Grenzen, gleich viele Wechsel): Regel auf Rang {b['rang_der_regel']} von {ZUFALL + 1}; "
                        f"Zufall Rendite 5 %/Mitte/95 %/hoechste: {b['zufall_rendite_p5_median_p95_max']}; {b['anteil_zufall_ueber_qqq']} % der Zufalls-Depots ueber QQQ, "
                        f"{b['anteil_zufall_mit_hauptziel']} % erreichen das Hauptziel; mittlerer Rueckgang Zufall {b['zufall_rueckgang_median']} %")
        else:
            anteil = festteil["anteil"]
            i0 = int(m.kal.searchsorted(pd.Timestamp(start)))
            fest_mix = {i: ({festteil["hebel"]: anteil, festteil["index"]: 1 - anteil} if anteil < 1 else {festteil["hebel"]: 1.0}) for i in np.flatnonzero(m.ist_me) if i >= i0}
            k = bot.kennzahlen(F.fahre(m, fest_mix, start), m)
            h["b_gleicher_hebel_ohne_schalter"] = F.KURZ(k)
            text += ["(b) Zufalls-Vergleich entfaellt (nur ein Wert). Stattdessen: gleicher Hebel OHNE Schalter (dauerhaft gehalten, monatlich nachgestellt):",
                     F.zeile("    dauerhaft " + (f"{anteil:.0%} {festteil['hebel']} + {1 - anteil:.0%} {festteil['index']}" if anteil < 1 else f"100 % {festteil['hebel']}"), k)]
        # (c) Kosten 0,30 %, (d) einen Handelstag spaeter
        kc = bot.kennzahlen(F.fahre(m, z, start, kosten=0.003), m)
        kd = bot.kennzahlen(F.fahre(m, z, start, verzug=1), m)
        h["c_kosten_030"], h["d_einen_tag_spaeter"] = F.KURZ(kc) | {"urteil": F.ziel_urteil(kc, qqq)}, F.KURZ(kd) | {"urteil": F.ziel_urteil(kd, qqq)}
        text += [F.zeile("(c) Kosten 0,30 % je Kauf/Verkauf", kc) + "  " + F.ziel_urteil(kc, qqq), F.zeile("(d) Ausfuehrung einen Handelstag spaeter", kd) + "  " + F.ziel_urteil(kd, qqq)]
        # (e) Teilzeitraeume
        h["e_teilzeitraeume"] = {n: {"regel": teil(lauf["eq"], a, b), "qqq": teil(qqq_lauf["eq"], a, b)} for n, (a, b) in TEILE.items()}
        text.append("(e) Teilzeitraeume, Gesamtrendite % (groesster Rueckgang %): " + " | ".join(
            f"{n}: Regel {v['regel']['rendite']} ({v['regel']['max_rueckgang']}), QQQ {v['qqq']['rendite']} ({v['qqq']['max_rueckgang']})" for n, v in h["e_teilzeitraeume"].items()))
        text.append("    Jahre Regel: " + json.dumps(kz["jahre_einzeln"]) + "   QQQ: " + json.dumps(qqq["jahre_einzeln"]))
        # (f) ohne Bitcoin, (g) heutige Mitglieder
        if familie == "A":
            ko = bot.kennzahlen(F.fahre(m, F.ziele_A(m, festteil | e, start, universum=(festteil | e)["universum"].replace("+btc", "")), start), m)
            kh = bot.kennzahlen(F.fahre(m, F.ziele_A(m, festteil | e, start, universum=(festteil | e)["universum"].replace("n100pit", "n100")), start), m)
            h["f_ohne_bitcoin"], h["g_heutige_mitglieder"] = F.KURZ(ko) | {"urteil": F.ziel_urteil(ko, qqq)}, F.KURZ(kh)
            text += [F.zeile("(f) ohne Bitcoin", ko) + "  " + F.ziel_urteil(ko, qqq), F.zeile("(g) mit HEUTIGEN Mitgliedern (verzerrt)", kh),
                     F.zeile("    Kontrolle: heutige Mitglieder halten", heute) + f"  Abstand zu QQQ {aus['verzerrung']['abstand_heutige_minus_qqq']:+.2f} Punkte",
                     F.zeile("    Kontrolle: Mitglieder damals, gleichgew.", damals) + f"  Abstand zu QQQ {aus['verzerrung']['abstand_damals_minus_qqq']:+.2f} Punkte"]
            gewinn = sum(lauf["beitrag"].values())
            top = sorted(lauf["beitrag"].items(), key=lambda x: -x[1])
            wochen = {}
            for i, w in z.items():
                if i != "_wechsel":
                    for s in w:
                        wochen[s] = wochen.get(s, 0) + 1
            h["beitrag"] = {"gewinn_gesamt": round(gewinn), "werte_gehandelt": len(top), "werte_mit_verlust": sum(v < 0 for _, v in top),
                            "top10": [[s, round(v / gewinn * 100, 1), wochen.get(s, 0)] for s, v in top[:10]],
                            "schlechteste5": [[s, round(v / gewinn * 100, 1), wochen.get(s, 0)] for s, v in top[-5:]],
                            "anteil_top3": round(sum(v for _, v in top[:3]) / gewinn * 100, 1), "anteil_top10": round(sum(v for _, v in top[:10]) / gewinn * 100, 1)}
            text += [f"    Beitrag je Wert (Anteil am Gesamtgewinn %, Wochen im Depot): beste 10 {h['beitrag']['top10']}",
                     f"    schlechteste 5 {h['beitrag']['schlechteste5']}; {len(top)} Werte gehandelt, {h['beitrag']['werte_mit_verlust']} mit Verlust; "
                     f"beste 3 = {h['beitrag']['anteil_top3']} %, beste 10 = {h['beitrag']['anteil_top10']} % des Gewinns"]
        else:
            text.append("(f) Bitcoin und (g) Mitglieder: entfallen (nur Index-Produkte).")
            # (h) Hebel
            lern = F.fahre(m, F.ziele(m, name, e, F.LERN_START[familie], F.LERN_ENDE), F.LERN_START[familie], F.LERN_ENDE)
            ql = F.fahre(m, {int(m.kal.searchsorted(pd.Timestamp(F.LERN_START[familie]))): {"QQQ": 1.0}}, F.LERN_START[familie], F.LERN_ENDE, kosten=0.0)
            jl, jq = bot._jahre(lern["eq"]), bot._jahre(ql["eq"])
            h["h_hebel"] = {"pruefzeit": unter_wasser(lauf["eq"]), "qqq_pruefzeit": unter_wasser(qqq_lauf["eq"]),
                            "lernzeit_jahre_regel": {j: jl[j] for j in ("2000", "2001", "2002", "2008")}, "lernzeit_jahre_qqq": {j: jq[j] for j in ("2000", "2001", "2002", "2008")},
                            "lernzeit_rueckgang_2000_2002": teil(lern["eq"], "2000-06-30", "2002-12-31"), "lernzeit_rueckgang_2008": teil(lern["eq"], "2007-12-31", "2008-12-31"),
                            "jahr_2020": teil(lauf["eq"], "2019-12-31", "2020-12-31"), "jahr_2022": teil(lauf["eq"], "2021-12-31", "2022-12-30"),
                            "qqq_2020": teil(qqq_lauf["eq"], "2019-12-31", "2020-12-31"), "qqq_2022": teil(qqq_lauf["eq"], "2021-12-31", "2022-12-30")}
            x = h["h_hebel"]
            text += [f"(h) Hebel: schlechtester Monat {x['pruefzeit']['schlechtester_monat']} (QQQ {x['qqq_pruefzeit']['schlechtester_monat']}); laengste Zeit unter dem Hoechststand "
                     f"{x['pruefzeit']['laengste_zeit_unter_hoechststand_tage']} Tage ({x['pruefzeit']['von']} bis {x['pruefzeit']['bis']}; QQQ {x['qqq_pruefzeit']['laengste_zeit_unter_hoechststand_tage']} Tage)",
                     f"    2000 (ab 30.06.), 2001, 2002 mit NACHBAU; 2008 mit echten Kursen (das 2x-Produkt gibt es seit 21.06.2006): Regel {x['lernzeit_jahre_regel']}, QQQ {x['lernzeit_jahre_qqq']}",
                     f"    06/2000–2002 gesamt {x['lernzeit_rueckgang_2000_2002']}, 2008 {x['lernzeit_rueckgang_2008']}; 2020 (echt) {x['jahr_2020']} gegen QQQ {x['qqq_2020']}; 2022 (echt) {x['jahr_2022']} gegen QQQ {x['qqq_2022']}"]
        aus[name] = h
    text += ["", f"Laufzeit {time.time() - t0:.0f} s"]
    (bot.BERICHT / "forschung_haertetest.json").write_text(json.dumps(aus, ensure_ascii=False, indent=1, default=lambda x: x.item()))
    (bot.BERICHT / "forschung_haertetest.txt").write_text("\n".join(text) + "\n")
    print("\n".join(text))


if __name__ == "__main__":
    main()
