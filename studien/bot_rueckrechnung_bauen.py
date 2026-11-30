"""Erzeugt EINMAL die eingefrorene Rueckrechnung der drei Bot-Regeln fuer die Seite: studien/bot_rueckrechnung.json.

Gerechnet wird mit der Vorwaerts-Maschine (bot_depot.verlauf) im Rueckrechnungs-Modus (Mitglieder von damals, ohne die
Korrekturen des Vorwaerts-Betriebs) ueber die Pruefzeit 30.12.2016–20.11.2026 – und Tag fuer Tag gegen die Rechnung der
Forschungsrunde (bot_forschung.fahre) geprueft: Die Kurven muessen uebereinstimmen, sonst bricht das Programm ab.
Braucht die Zusatzdaten der Forschung (Kurse frueherer Mitglieder, Nasdaq-100-Historie); der taegliche Lauf braucht sie
NICHT – er kopiert nur die fertige Datei. Die Datei wird danach nicht mehr veraendert.

Aufruf (aus dem Hauptordner):  python studien/bot_rueckrechnung_bauen.py
"""
import json
import math
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import bot                      # noqa: E402
import bot_depot as D           # noqa: E402
import bot_forschung as F       # noqa: E402

ZIEL = Path(__file__).resolve().parent / "bot_rueckrechnung.json"
START = F.PRUEF_START
FAMILIE = {"staerkste5": "A-beides", "hebel": "C-N100-halb", "schutz": "B-QQQ"}
r2 = lambda x: None if x is None or not np.isfinite(x) else round(float(x), 2)

EINSCHRAENKUNGEN = {
    "staerkste5": [
        ("Die Prüfzeit war nicht unberührt: Dass „nur Momentum“ 2015–2026 gut aussah, war vorher bekannt – diese Regel ist am stärksten vorbelastet.", "Vorab-Festlegung"),
        ("Bis Ende 2024 lag die Regel gleichauf mit QQQ ({a_bis_2024} % gegen {q_bis_2024} % pro Jahr); der Vorsprung entstand erst 2025/2026.", "Nachrechnung aus dieser Kurve; so auch die unabhängige Gegenprüfung (20,76 gegen 20,79 %)"),
        ("Der Gewinn hängt an wenigen Werten: Die drei besten (EWY, NVDA, TSLA) liefern 47,5 % des Gesamtgewinns, die besten zehn 88,6 %.", "Härtetest"),
        ("Ohne die drei größten Gewinner (EWY, NVDA, TSLA) bleiben 16,64 % pro Jahr – unter QQQ.", "unabhängige Gegenprüfung"),
        ("Der Vorsprung ist statistisch nicht von Zufall zu unterscheiden (t-Wert 0,73); besser als QQQ in 5 von 10 Jahren.", "unabhängige Gegenprüfung"),
        ("Im zweiten Quartal 2026 lag faktisch 70 % in einer Wette auf Speicherchips (35 % Südkorea-ETF EWY plus 35 % WDC/STX/MU); die Branchengrenze erkennt das nicht.", "unabhängige Gegenprüfung"),
        ("Anderer Wochentag der Entscheidung: 19,4 bis 24,6 % pro Jahr.", "unabhängige Gegenprüfung"),
        ("Steuern sind nicht gerechnet – bei rund 3,4-fachem Umschlag pro Jahr.", "unabhängige Gegenprüfung"),
        ("Es trägt nur die Fassung mit 5 Werten: Mit 10 Werten erreichen nur 3 von 12 Einstellungen das Nebenziel, mit 20 keine. Die mittlere Rendite aller 36 Nachbar-Einstellungen liegt mit 17,1 % unter QQQ.", "Härtetest"),
        ("Der größte Rückgang (−33,1 %) liegt nur knapp unter dem von QQQ (−35,1 %) und lief am Ende der Prüfzeit noch.", "Prüf-Lauf"),
        ("Nicht voll investiert: im Schnitt rund 21 % Cash, weil 5 Werte mit höchstens 15 % je Einzelaktie keine 100 % ergeben.", "Prüf-Lauf"),
        ("Das Aktien-Universum ist unvollständig: Frühere Nasdaq-100-Mitglieder ohne Kursreihe (übernommene Firmen) fehlen.", "Datenlage"),
        ("GOOG und GOOGL konnten in der Rückrechnung gleichzeitig im Depot liegen; vorwärts zählt nur eine Gattung.", "unabhängige Gegenprüfung"),
        ("Gegen 500 Zufalls-Depots (gleiche Tage, 5 Werte, gleich viele Wechsel) lag die Regel auf Platz 1; sie besteht auch mit 0,30 % Kosten und einem Tag Verzug.", "Härtetest"),
    ],
    "hebel": [
        ("Der Vorsprung kommt aus dem Hebel in einem Jahrzehnt, in dem QQQ 18,7 % pro Jahr machte. Dauerhaft halb QLD, halb QQQ ohne Schalter hätte 24,1 % gebracht – bei −50,9 % Rückgang. Der Schalter liefert den Schutz, nicht die Mehrrendite.", "Härtetest"),
        ("Seit 2023 weit hinter QQQ: +59,8 % gegen +133,4 %.", "Härtetest"),
        ("Hängt am Entscheidungstag: In 6 von 11 Varianten des Entscheidungstags durchgefallen; je nach Tag 17,7 bis 23,7 % pro Jahr, größter Rückgang −22,6 bis −40,9 %.", "unabhängige Gegenprüfung"),
        ("Eine einzige knappe Entscheidung (31.05.2019, S&P 500 nur 0,14 % über der Linie) macht 1,7 Punkte pro Jahr aus.", "unabhängige Gegenprüfung"),
        ("Bei jedem Start ab Ende 2018 gleichauf oder hinter QQQ.", "unabhängige Gegenprüfung"),
        ("Der Vorsprung ist statistisch nicht von Zufall zu unterscheiden (t-Wert 0,37).", "unabhängige Gegenprüfung"),
        ("Steuern sind nicht gerechnet.", "unabhängige Gegenprüfung"),
        ("Nur das reine Trend-Signal trägt: Von 10 Nachbar-Einstellungen schlagen nur die 2 mit dem reinen Trend-Signal QQQ.", "Härtetest"),
        ("Schlechtester Monat −17,5 % (November 2026, am Ende der Prüfzeit noch nicht abgeschlossen); die Regel prüft nur zum Monatsende.", "Härtetest"),
        ("QLD ist ein US-Produkt in Dollar und für Privatanleger in der EU meist nicht kaufbar; ein europäisches Gegenstück, Wechselkurs und Steuern sind nicht gerechnet.", "Datenlage"),
        ("Die Prüfzeit war nicht unberührt (QQQ lief bekanntermaßen stark); bei 12 Prüf-Läufen ist ein Zufallstreffer möglich.", "Vorab-Festlegung"),
    ],
    "schutz": [
        ("Hat die vorab gesetzten Ziele VERFEHLT: 15,85 % pro Jahr gegen 18,69 % von QQQ.", "Prüf-Lauf"),
        ("Dafür kleinerer Rückgang (−19,9 % gegen −35,1 %) und etwas höherer Sharpe (0,82 gegen 0,76). Es ist ein Schutz-Depot, kein Renditebringer.", "Prüf-Lauf"),
        ("Im Markt war es rund 81 % der Zeit; in starken Phasen nach einem Ausstieg läuft es hinterher (2023: +27,7 % gegen +54,9 %).", "Prüf-Lauf"),
        ("Die Regel prüft nur zum Monatsende: Einbrüche innerhalb eines Monats trägt sie voll mit.", "Regel"),
        ("Steuern sind nicht gerechnet.", "Datenlage"),
        ("Für diese Regel gab es keine eigene unabhängige Gegenprüfung.", "Datenlage"),
    ],
}


def kennzahlen(wert: pd.Series, zins: pd.Series) -> dict:
    jahre = (wert.index[-1] - wert.index[0]).days / 365.25
    r = wert.pct_change().dropna()
    ex = r - zins.reindex(r.index) / 100 / 252
    ab = math.sqrt(float((np.minimum(ex, 0) ** 2).mean()))
    return {"rendite_pa": r2(((wert.iloc[-1] / wert.iloc[0]) ** (1 / jahre) - 1) * 100), "max_rueckgang": round(float((wert / wert.cummax() - 1).min()) * 100, 1),
            "sharpe": r2(ex.mean() / ex.std() * math.sqrt(252)), "sortino": r2(ex.mean() / ab * math.sqrt(252)), "endwert": round(float(wert.iloc[-1]))}


def main():
    t0 = time.time()
    fest = json.loads(F.FESTGELEGT.read_text())["festgelegt"]
    roh = F.daten()
    m = bot.Markt(roh)
    info = {s: {"name": v["name"], "branche": v["branche"], "art": v["art"]} for s, v in roh["info"].items()}
    k = D.Kurse(info, [s for s in info if s in m.spalte])
    assert list(k.kal) == list(m.kal)
    damals = lambda i: m.mitglieder("etf+btc+n100pit", i)
    zins = pd.Series(k.zins, index=k.kal)
    out = {"eingefroren": True, "erstellt": time.strftime("%Y-%m-%d"), "zeitraum": {"von": START, "bis": k.tag(len(k.kal) - 1)}, "startkapital": D.STARTKAPITAL,
           "hinweis": "Rückrechnung der Prüfzeit (ein Lauf mit vorher festgeschriebener Einstellung). Vergangenheit, kein Versprechen: keine Regel ist als Gewinn-Maschine belegt.",
           "ausfuehrung": "Entscheidung zum Wochen- bzw. Monatsschluss, Umsetzung zur nächsten Eröffnung, 0,10 % Kosten je Kauf und Verkauf, Cash mit Geldmarktzins",
           "vergleich": {}, "regeln": {}}
    we = np.flatnonzero(k.ist_we)
    s_i = k.index_von(START)
    stuetz = [i for i in we if i >= s_i]
    if stuetz[-1] != len(k.kal) - 1:
        stuetz.append(len(k.kal) - 1)
    for regel, name in FAMILIE.items():
        e = fest[name]["einstellung"]
        tage = D.verlauf(k, regel, START, folge=damals, korrekturen=False)
        wert = pd.Series([d["wert"] for d in tage], index=k.kal[s_i:])
        alt = F.fahre(m, F.ziele(m, name, e, START), START)
        abw = float((wert / alt["eq"] - 1).abs().max())
        kz_alt = bot.kennzahlen(alt, m)
        print(f"{regel}: groesste Abweichung der Vorwaerts-Maschine von der Forschungs-Rechnung {abw:.2e}; Rendite {kz_alt['rendite_pa']} %, Rueckgang {kz_alt['max_rueckgang']} %")
        assert abw < 1e-9, (regel, abw)
        kz = kennzahlen(wert, zins)
        assert kz["rendite_pa"] == round(kz_alt["rendite_pa"], 2) and kz["max_rueckgang"] == kz_alt["max_rueckgang"], (kz, kz_alt)
        trades = [t for d in tage for t in d["abgeschlossen"]]
        auftr = [{"t": d["tag"], "art": a["art"], "kuerzel": a["kuerzel"], "kurs": float(f"{a['kurs']:.5g}"), "betrag": round(a["betrag"]), "grund": a["grund"]} for d in tage for a in d["auftraege"]]
        gew, verl = sum(t["ergebnis"] for t in trades if t["ergebnis"] > 0), -sum(t["ergebnis"] for t in trades if t["ergebnis"] < 0)
        quote = pd.Series([1 - d["bar"] / d["wert"] for d in tage], index=wert.index)
        kz |= {"auftraege": len(auftr), "abgeschlossene_trades": len(trades), "trefferquote": r2(sum(t["ergebnis"] > 0 for t in trades) / len(trades) * 100) if trades else None,
               "profit_faktor": r2(gew / verl) if verl > 0 else None, "aktienquote_mittel": round(float(quote.mean()) * 100, 1),
               "kosten_prozent_start": round(sum(a["kosten"] for d in tage for a in d["auftraege"]) / D.STARTKAPITAL * 100, 1),
               "offene_positionen_am_ende": len(tage[-1]["positionen"]),
               "trades_hinweis": "Trefferquote und Profit-Faktor zählen nur abgeschlossene Positionen (Kauf bis Komplettverkauf); die am Ende offenen fehlen. "
                                 "Bei wenigen Fällen sagt die Zahl wenig."}
        mon = wert.groupby(wert.index.to_period("M")).last()
        mr = (mon.pct_change() * 100).dropna()
        monate = {}
        for p, v in mr.items():
            monate.setdefault(str(p.year), [None] * 12)[p.month - 1] = round(float(v), 1)
        jahr = wert.groupby(wert.index.year).last()
        jahre = {str(j): round(float(jahr[j] / (jahr[j - 1] if j - 1 in jahr.index else wert.iloc[0]) - 1) * 100, 1) for j in jahr.index if j > wert.index[0].year}
        takt = D.REGELN[regel]["takt"]
        if takt == "woche":
            pkt = wert[k.ist_we[s_i:]]
        else:
            pkt = wert[k.ist_me[s_i:]]
        phasen, an, seit = [], False, None
        if regel != "staerkste5":
            for d in tage:
                jetzt = d["wert"] - d["bar"] > 1
                if jetzt and not an:
                    seit = d["tag"]
                if an and not jetzt:
                    phasen.append([seit, d["tag"]])
                an = jetzt
            if an:
                phasen.append([seit, None])
        out["regeln"][regel] = {
            "name": D.REGELN[regel]["name"], "familie": name, "kurz": D.REGELN[regel]["kurz"], "takt": takt, "einstellung": e,
            "urteil": {"staerkste5": "Hauptziel erreicht – nicht belastbar", "hebel": "Hauptziel erreicht – nicht belastbar", "schutz": "Ziele verfehlt"}[regel],
            "kennzahlen": kz,
            "stuetzpunkte": {"t": [k.tag(i) for i in stuetz], "depot": [round(tage[i - s_i]["wert"]) for i in stuetz], "qqq": [round(tage[i - s_i]["qqq"]) for i in stuetz],
                             "spy": [round(tage[i - s_i]["spy"]) for i in stuetz], "cash_quote": [round(tage[i - s_i]["bar"] / tage[i - s_i]["wert"] * 100, 1) for i in stuetz],
                             "positionen": [[[p["kuerzel"], round(p["wert"] / tage[i - s_i]["wert"] * 100, 1)] for p in tage[i - s_i]["positionen"]] for i in stuetz]},
            "investiert_phasen": phasen, "auftraege": auftr, "monatsrenditen": monate, "jahre": jahre,
            "renditen_takt": [round(float(x), 2) for x in (pkt.pct_change().dropna() * 100)],
        }
        out["regeln"][regel]["_wert"] = wert
    qqq = pd.Series([d["qqq"] for d in tage], index=k.kal[s_i:])
    spy = pd.Series([d["spy"] for d in tage], index=k.kal[s_i:])
    for n, s in (("qqq", qqq), ("spy", spy)):
        jahr = s.groupby(s.index.year).last()
        out["vergleich"][n] = {"name": "QQQ kaufen und halten" if n == "qqq" else "SPY kaufen und halten", "kennzahlen": kennzahlen(s, zins),
                               "jahre": {str(j): round(float(jahr[j] / (jahr[j - 1] if j - 1 in jahr.index else s.iloc[0]) - 1) * 100, 1) for j in jahr.index if j > s.index[0].year}}
    pa = lambda s, bis: round(((s[:bis].iloc[-1] / s.iloc[0]) ** (365.25 / (s[:bis].index[-1] - s.index[0]).days) - 1) * 100, 1)
    werte = {"a_bis_2024": str(pa(out["regeln"]["staerkste5"]["_wert"], "2024-12-31")).replace(".", ","), "q_bis_2024": str(pa(qqq, "2024-12-31")).replace(".", ",")}
    for regel in FAMILIE:
        out["regeln"][regel].pop("_wert")
        out["regeln"][regel]["einschraenkungen"] = [{"text": t.format(**werte), "quelle": q} for t, q in EINSCHRAENKUNGEN[regel]]
    text = json.dumps(out, ensure_ascii=False, separators=(",", ":"))
    ZIEL.write_text(text, encoding="utf-8")
    print(f"{ZIEL.name}: {len(text) / 1000:.0f} kB, bis Ende 2024: Regel {werte['a_bis_2024']} % gegen QQQ {werte['q_bis_2024']} % pro Jahr, {time.time() - t0:.0f} s")


if __name__ == "__main__":
    main()
