"""Bot – Dateien fuer die Seite (nur Daten, keine Oberflaeche). Der genaue Aufbau jeder Datei steht in BOT_DATEN.md.

  bot_signale.json        Stand heute: Trend-Schalter, Radar aller Werte der Regel „Staerkste 5“, geplante Auftraege
  bot_depot.json          die drei Papier-Depots seit dem Start (aus dem Tagebuch daten/bot_tagebuch/)
  bot_rueckrechnung.json  eingefrorene Rueckrechnung der Pruefzeit – unveraendert kopiert aus studien/
  bot_makro.json          Makro-Reihen und die 15 Lagen der Makro-Pruefung mit „gilt heute“

schreiben() schreibt zuerst das Tagebuch fort (bot_depot.fortschreiben) und baut dann die Dateien. Keine Datei enthaelt
erfundene Werte: Was fehlt (z. B. Ampel eines Werts, FRED-Reihe), bleibt leer.

Aufruf:  python bot_export.py <Ordner> [--start JJJJ-MM-TT] [--bis JJJJ-MM-TT] [--probe]
"""
import datetime as dt
import json
import os
import shutil
import sys
from pathlib import Path

import numpy as np
import pandas as pd

import einstellungen as E
import bot
import bot_depot as D

HIER = Path(__file__).resolve().parent
RANGLISTE = Path(os.environ.get("BOT_RANGLISTE", E.WEB_DATEN / "rangliste.json"))
EINGEFROREN = {"bot_rueckrechnung.json": HIER / "studien" / "bot_rueckrechnung.json"}
LAGEN_DATEI = HIER / "studien" / "bot_makro_lagen.json"
DATEIEN = ("bot_signale.json", "bot_depot.json", "bot_rueckrechnung.json", "bot_makro.json")
KLUMPEN_AB, KLUMPEN_ETF_ANTEIL = 3, 50.0
ART_TEXT = {"etf": "ETF", "krypto": "Krypto", "aktie": "Aktie"}
HINWEIS = ("Papier-Depot: ein Modell ohne echtes Geld. Die Regeln sind eingefroren und laufen mit echten neuen Kursen mit. "
           "Die Rückrechnung hat keine Regel als verlässlich besser als QQQ belegt – das hier ist ein Test, keine Empfehlung.")
REIHEN = [  # Schluessel, Name, Einheit, Quelle, Takt
    ("UNRATE", "Arbeitslosenquote (USA)", "%", "FRED UNRATE", "monat"),
    ("ICSA", "Erstanträge auf Arbeitslosenhilfe (USA, pro Woche)", "Anträge", "FRED ICSA", "woche"),
    ("PAYEMS", "Beschäftigte außerhalb der Landwirtschaft (USA)", "Tausend", "FRED PAYEMS", "monat"),
    ("T10Y2Y", "Zinskurve: 10 Jahre minus 2 Jahre", "Punkte", "FRED T10Y2Y", "tag"),
    ("BAMLH0A0HYM2", "Aufschlag für Hochzinsanleihen", "Punkte", "FRED BAMLH0A0HYM2 (nur die letzten drei Jahre verfügbar)", "tag"),
    ("DGS10", "10-jährige US-Rendite", "%", "FRED DGS10", "tag"),
    ("VIX", "VIX (erwartete Schwankung des S&P 500)", "Punkte", "Yahoo ^VIX (Cboe)", "tag"),
]
r2 = lambda x, n=2: None if x is None or not np.isfinite(x) else round(float(x), n) + 0.0      # + 0.0: aus -0.0 wird 0.0


def _json(pfad: Path, obj: dict) -> int:
    text = json.dumps(obj, ensure_ascii=False, separators=(",", ":"), default=lambda x: x.item() if hasattr(x, "item") else str(x))
    tmp = pfad.with_suffix(".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(pfad)
    return len(text.encode("utf-8"))


# ================================================================= Klumpen-Warnung
def klumpen(symbole: list[str], info: dict) -> dict | None:
    """Warnhinweis, wenn mindestens 3 Positionen derselben Branche angehoeren. Sicher ableitbar ist das nur fuer Aktien (Branche der
    Nasdaq-100-Liste) und fuer ETFs, deren groesste Branche laut ETF-Inhaltsdaten mindestens 50 % ausmacht. Alles andere zaehlt nicht mit."""
    try:
        etf = json.loads((bot.DATEN / "etf_daten.json").read_text())
    except Exception:
        etf = {}
    zu, offen = {}, []
    for s in symbole:
        i = info.get(s, {})
        if i.get("art") == "aktie" and i.get("branche") and not i["branche"].startswith("ohne Angabe"):
            zu.setdefault(i["branche"], []).append({"kuerzel": s, "grundlage": "Branche laut Nasdaq-100-Liste"})
        elif i.get("art") == "etf" and (etf.get(s) or {}).get("branchen") and etf[s]["branchen"][0][1] >= KLUMPEN_ETF_ANTEIL:
            b, anteil = etf[s]["branchen"][0]
            top = ", ".join(f"{n} {a:.0f} %".replace(".", ",") for n, a in (etf[s].get("top") or [])[:2])
            zu.setdefault(b, []).append({"kuerzel": s, "grundlage": f"ETF zu {anteil:.0f} % {b}" + (f" (größte Werte: {top})" if top else "")})
        else:
            offen.append(s)
    treffer = {b: w for b, w in zu.items() if len(w) >= KLUMPEN_AB}
    if not treffer:
        return None
    b, w = max(treffer.items(), key=lambda x: len(x[1]))
    return {"branche": b, "anzahl": len(w), "von": len(symbole), "werte": w, "nicht_einordenbar": offen,
            "text": f"Klumpen: {len(w)} von {len(symbole)} Positionen gehören zur Branche {b} ({', '.join(x['kuerzel'] for x in w)}). "
                    "Die Regel begrenzt das nicht – ETFs werden nicht durchleuchtet."}


# ================================================================= bot_signale.json
def _entscheidung(k: D.Kurse, regel: str, i: int) -> dict:
    """Ist der Stichtag ein regulaerer Entscheidungstag? Sicher, wenn ein spaeterer Handelstag schon in der Kursdatei steht;
    sonst nach dem Kalender geschaetzt (ein Boersenfeiertag kann das verschieben)."""
    woche = D.REGELN[regel]["takt"] == "woche"
    tag = k.kal[i]
    schluss = lambda d: ((d + pd.offsets.BDay(1)).to_period("W-FRI") != d.to_period("W-FRI")) if woche else ((d + pd.offsets.BDay(1)).month != d.month)
    sicher = i < len(k.kal) - 1
    heute = bool((k.ist_we if woche else k.ist_me)[i]) if sicher else bool(schluss(tag))
    d = tag + pd.offsets.BDay(1)                     # naechster Wochen- bzw. Monatsschluss nach dem Stichtag (nach Kalender)
    for _ in range(40):
        if schluss(d):
            break
        d = d + pd.offsets.BDay(1)
    return {"heute": heute, "sicher": sicher, "anlass": (("Wochenschluss" if woche else "Monatsschluss") + ("" if sicher else " (nach Kalender geschätzt)")) if heute else None,
            "naechste": d.strftime("%Y-%m-%d"), "naechste_geschaetzt": True}


def _schalter_verlauf(k: D.Kurse, i: int) -> dict:
    """Stand des Trend-Schalters am letzten regulaeren Monatsschluss (danach richtet sich das Depot bis zum naechsten) und seit wann
    er an den Monatsschluessen so steht (erster Monatsschluss der laufenden Folge)."""
    tage = [int(j) for j in np.flatnonzero(k.ist_me[:i + 1])]
    if not tage:
        return {"letzter_entscheidungstag": None, "wirksam_an": None, "wirksam_seit": None}
    an = k.schalter(tage[-1])["an"]
    seit = tage[-1]
    for j in reversed(tage[:-1]):
        if k.schalter(j)["an"] != an:
            break
        seit = j
    return {"letzter_entscheidungstag": k.tag(tage[-1]), "wirksam_an": an, "wirksam_seit": k.tag(seit)}


def _wochenreihe(k: D.Kurse, i: int, name: str, wochen: int = 104) -> dict:
    """Wochenschlusskurse und 40-Wochen-Linie genau wie in der Regel (bereinigte Schlusskurse, nur abgeschlossene Wochen);
    liegt der Stichtag mitten in der Woche, kommt er als letzter Punkt dazu (Tageskurs gegen die Linie der letzten vollen Woche)."""
    s, l = k.wochen_schluss[name], k.wochen_linie[name]
    s, l = s[s.index <= k.kal[i]].iloc[-wochen:], l[l.index <= k.kal[i]].iloc[-wochen:]
    t, kurs, linie = [d.strftime("%Y-%m-%d") for d in s.index], [r2(v) for v in s.values], [r2(v) for v in l.values]
    mitten = not len(s) or s.index[-1] != k.kal[i]
    if mitten:
        t.append(k.tag(i)); kurs.append(r2(k.CF[i, k.spalte[name]])); linie.append(r2(k.S40[i, 0 if name == "QQQ" else 1]))
    return {"t": t, "kurs": kurs, "linie_40_wochen": linie, "letzter_punkt_mitten_in_der_woche": bool(mitten)}


def _plan(regel: str, depot: dict, k: D.Kurse, i: int, folge: list[str], start: bool = False) -> tuple[list[dict], dict]:
    z = D.uebernahme(regel, k, i, folge) if start else D.ziel(regel, k, i, depot["auswahl"], folge)
    ist = {p["kuerzel"]: p["wert"] / depot["wert"] for p in depot["positionen"]}
    plan = []
    for s in sorted(set(ist) | set(z["gewichte"])):
        soll, w = z["gewichte"].get(s, 0.0), ist.get(s, 0.0)
        if abs(soll - w) < D.MIN_DIFF and not (soll == 0.0 and w > 0.0):
            continue
        kauf = soll > w
        grund = (z["rein"].get(s, "Gewicht angepasst") if s not in ist else "Gewicht angepasst") if kauf else (z["raus"].get(s, "Gewicht angepasst") if soll == 0.0 else "Gewicht angepasst")
        plan.append({"art": "Kauf" if kauf else "Verkauf", "kuerzel": s, "name": k.info.get(s, {}).get("name", s), "ist_anteil": r2(w * 100, 1), "ziel_anteil": r2(soll * 100, 1),
                     "betrag": round(abs(soll - w) * depot["wert"]), "grund": grund})
    return sorted(plan, key=lambda a: (a["art"] == "Kauf", a["kuerzel"])), z


def _letzter_kurs(k: D.Kurse, i: int, s: str) -> dict:
    """Letzter Schlusskurs bis zum Stichtag mit seinem Datum (leer, wenn es keine Kursreihe gibt)."""
    if s not in k.spalte:
        return {"kurs": None, "kurs_datum": None}
    j = i - int(k.fehlt[i, k.spalte[s]])
    c = k.C[j, k.spalte[s]] if j >= 0 else np.nan
    return {"kurs": float(f"{c:.6g}"), "kurs_datum": k.tag(j)} if np.isfinite(c) else {"kurs": None, "kurs_datum": None}


def signale(k: D.Kurse, folge: list[str], gesperrt: list[dict], stand: dict, probe: bool = False) -> dict:
    i, start_i = k.index_von(stand["tag"]), k.index_von(stand["start"])
    try:
        ampel = {w["symbol"]: w.get("score") for w in json.loads(RANGLISTE.read_text())["werte"]}
    except Exception:
        ampel = {}
    sch = k.schalter(i)
    out = {"stand": stand["tag"], "erstellt": dt.datetime.now().isoformat(timespec="minutes"), "probe": probe, "hinweis": HINWEIS,
           "ausfuehrung": "Geplante Aufträge werden zum Eröffnungskurs des nächsten Handelstags umgesetzt (0,10 % Kosten je Kauf und Verkauf).",
           "schalter": {"an": sch["an"], "regel": "an, wenn QQQ UND SPY über ihrer 40-Wochen-Linie schließen",
                        "qqq": {"kurs": r2(k.CF[i, k.spalte["QQQ"]]), "linie_40_wochen": r2(k.S40[i, 0]), "abstand_prozent": r2(sch["abstand_qqq"], 1)},
                        "spy": {"kurs": r2(k.CF[i, k.spalte["SPY"]]), "linie_40_wochen": r2(k.S40[i, 1]), "abstand_prozent": r2(sch["abstand_spy"], 1)}},
           "regeln": {}}
    for regel, meta in D.REGELN.items():
        depot = stand["regeln"][regel]
        ent = _entscheidung(k, regel, i)
        start = i == start_i                         # Starttag: zur naechsten Eroeffnung wird der Stand des letzten regulaeren Entscheidungstags uebernommen
        plan, z = _plan(regel, depot, k, i, folge, start) if (start or ent["heute"]) else ([], None)
        ent |= {"start_uebernahme": start, "uebernahme_vom": k.tag(z["tag_i"]) if start else None,
                "uebernahme_vorlaeufig": bool(start and not ent["sicher"]),
                "ausfuehrung_am": (k.kal[i] + pd.offsets.BDay(1)).strftime("%Y-%m-%d") if plan else None, "ausfuehrung_geschaetzt": True if plan else None}
        eintrag = {"name": meta["name"], "kurz": meta["kurz"], "takt": meta["takt"], "entscheidung": ent, "geplante_auftraege": plan,
                   "marktlage": ({"schalter_an": sch["an"], "abstand_qqq_prozent": r2(sch["abstand_qqq"], 1), "abstand_spy_prozent": r2(sch["abstand_spy"], 1),
                                  "text": ("Schalter an: QQQ und SPY über der 40-Wochen-Linie" if sch["an"] else "Schalter aus: QQQ oder SPY unter der 40-Wochen-Linie")}
                                 | _schalter_verlauf(k, i)
                                 if regel != "staerkste5" else {"schalter_an": None, "text": "Diese Regel nutzt keinen Markt-Schalter; sie hält immer die 5 Stärksten."})}
        if regel == "staerkste5":
            ziel_werte = z["auswahl"] if z else [p["kuerzel"] for p in depot["positionen"]]
            eintrag["klumpen_warnung"] = klumpen([p["kuerzel"] for p in depot["positionen"]], k.info)
            eintrag["klumpen_warnung_nach_plan"] = klumpen(ziel_werte, k.info) if z else None
        out["regeln"][regel] = eintrag
    # Radar der Regel „Staerkste 5“
    depot = stand["regeln"]["staerkste5"]
    gehalten = {p["kuerzel"]: p for p in depot["positionen"]}
    rang = k.rangliste(i, folge)
    platz = {s: r + 1 for r, (s, _) in enumerate(rang)}
    wuerde = D.uebernahme("staerkste5", k, i, folge) if i == start_i else D.ziel("staerkste5", k, i, depot["auswahl"], folge)
    n, radar = len(rang), []
    zaehler = {"universum": len(folge) + len(gesperrt), "mit_kursgeschichte": 0, "rang_berechnet": n, "top5": min(5, n), "im_depot": len(gehalten)}
    for s in folge:
        inf = k.info.get(s, {})
        e = {"kuerzel": s, "name": inf.get("name", s), "art": ART_TEXT.get(inf.get("art"), ""), "ampel": r2(ampel.get(s), 1) if ampel.get(s) is not None else None,
             "momentum": None, "rang": None, "status": "gesperrt", "grund": None, "warum": ""} | _letzter_kurs(k, i, s)
        if s not in k.spalte:
            e["grund"] = "keine Kursreihe vorhanden"
        elif s in k.naht_offen:
            e["grund"] = "Kursreihe mit ungeklärtem Sprung (Split?) – wird neu geladen"
            if s in gehalten:
                e["status"], e["warum"] = "im Depot", "Im Depot, aber gesperrt: Die Kursreihe hat einen ungeklärten Sprung. Bis sie neu geladen ist, wird weder verkauft noch nachgekauft."
        elif not np.isfinite(k.MASS[i, k.spalte[s]]):
            e["grund"] = "zu kurze Kursgeschichte (gut ein Jahr nötig)"
        else:
            zaehler["mit_kursgeschichte"] += 1
            e["momentum"] = r2(k.MASS[i, k.spalte[s]], 3)
            if s not in platz:
                e["grund"] = "kein Kurs am Stichtag"
            else:
                p = platz[s]
                e["rang"], e["grund"] = p, None
                if s in gehalten:
                    e["status"] = "im Depot"
                    e["warum"] = (f"Im Depot seit {gehalten[s]['einstieg_tag']}, Platz {p} von {n}. Bleibt, solange unter den besten 10." if p <= 10
                                  else f"Im Depot, aber nur noch Platz {p} von {n}: wird bei der nächsten Wochen-Entscheidung verkauft.")
                elif p <= 5:
                    e["status"] = "Kandidat"
                    e["warum"] = (f"Platz {p} von {n}: wird bei der nächsten Wochen-Entscheidung gekauft." if s in wuerde["rein"]
                                  else f"Platz {p} von {n}, aber kein Platz frei: Die gehaltenen Werte bleiben bis Platz 10.")
                else:
                    e["status"] = "beobachten"
                    e["warum"] = f"Platz {p} von {n}. Gekauft wird erst unter den besten 5."
        if e["status"] == "gesperrt":
            e["warum"] = f"Nimmt nicht teil: {e['grund']}."
        radar.append(e)
    for g in gesperrt:
        radar.append({"kuerzel": g["kuerzel"], "name": g["name"], "art": "Aktie", "ampel": r2(ampel.get(g["kuerzel"]), 1) if ampel.get(g["kuerzel"]) is not None else None,
                      "momentum": None, "rang": None, "status": "gesperrt", "grund": g["grund"], "warum": f"Nimmt nicht teil: {g['grund']}.", "kurs": None, "kurs_datum": None})
    for s in gehalten:                          # gehalten, aber nicht mehr im Universum (z. B. aus dem Nasdaq-100 gestrichen)
        if s not in folge:
            radar.append({"kuerzel": s, "name": k.info.get(s, {}).get("name", s), "art": ART_TEXT.get(k.info.get(s, {}).get("art"), ""), "ampel": None, "momentum": None, "rang": None,
                          "status": "im Depot", "grund": "nicht mehr im Universum", "warum": "Im Depot, aber nicht mehr im Universum: wird bei der nächsten Wochen-Entscheidung verkauft."}
                         | _letzter_kurs(k, i, s))
    radar.sort(key=lambda e: (e["rang"] is None, e["rang"] or 0, e["kuerzel"]))
    out["radar"] = radar
    out["radar_erklaerung"] = {"momentum": "12-1-Rendite (252 Handelstage ohne die letzten 21) geteilt durch die Schwankung im selben Zeitraum – höher ist stärker",
                               "ampel": "Ampel der Seite (0–100, hoch = historisch günstig); geht NICHT in die Regel ein. Leer = für diesen Wert liegt keine Ampel vor.",
                               "status": ["im Depot", "Kandidat", "beobachten", "gesperrt"]}
    out["fluss"] = zaehler
    out["kursnaht_offen"] = sorted(k.naht_offen)        # Werte mit ungeklaertem Kurssprung (in diesem Lauf nicht neu ladbar) – gesperrt
    out["wochenreihen"] = {"erklaerung": "Wochenschlusskurse (bereinigt, wie in der Regel) und 40-Wochen-Linie der letzten rund zwei Jahre",
                           "qqq": _wochenreihe(k, i, "QQQ"), "spy": _wochenreihe(k, i, "SPY")}
    return out


# ================================================================= bot_depot.json
def depot_datei(tage: list[dict], k: D.Kurse, probe: bool = False) -> dict:
    stand, de = tage[-1], lambda x, n=2: f"{x:,.{n}f}".replace(",", "X").replace(".", ",").replace("X", ".")
    heute = pd.Timestamp(stand["tag"])
    out = {"stand": stand["tag"], "start": stand["start"], "startkapital": stand["startkapital"], "waehrung_hinweis": "Modell-Kapital; alle Kurse in Dollar, kein Wechselkurs gerechnet",
           "handelstage_seit_start": len(tage) - 1, "erstellt": dt.datetime.now().isoformat(timespec="minutes"), "probe": probe, "hinweis": HINWEIS,
           "abweichungen": D.ABWEICHUNGEN, "regeln": {}}
    for regel, meta in D.REGELN.items():
        d = stand["regeln"][regel]
        wert = np.array([t["regeln"][regel]["wert"] for t in tage])
        hoch = np.maximum.accumulate(wert)
        trades = [x for t in tage for x in t["regeln"][regel]["abgeschlossen"]]
        gew, verl = sum(x["ergebnis"] for x in trades if x["ergebnis"] > 0), -sum(x["ergebnis"] for x in trades if x["ergebnis"] < 0)
        journal = []
        for t in tage:
            r = t["regeln"][regel]
            if t["tag"] == stand["start"]:
                journal.append({"tag": t["tag"], "art": "Start", "text": f"Start mit {de(stand['startkapital'], 0)} Modell-Kapital in Cash.", "betrag": stand["startkapital"]})
            if r.get("entscheidung"):
                e = r["entscheidung"]
                ziel = ", ".join(f"{s} {w * 100:.0f} %" for s, w in e["ziel"].items()) or "alles Cash"
                journal.append({"tag": t["tag"], "art": "Start" if e.get("uebernahme") else "Entscheidung",
                                "text": (f"Start: Übernahme des Stands vom {e['tag']}: Ziel {ziel}." if e.get("uebernahme") else f"Entscheidung vom {e['tag']}: Ziel {ziel}.") +
                                (f" Trend-Schalter {'an' if e['schalter']['an'] else 'aus'}." if e.get("schalter") else ""),
                                "entscheidung_vom": e["tag"], "uebernahme": bool(e.get("uebernahme")), "schalter_an": e["schalter"]["an"] if e.get("schalter") else None,
                                "ziel": [{"kuerzel": s, "name": k.info.get(s, {}).get("name", s), "anteil_prozent": r2(w * 100, 1)} for s, w in e["ziel"].items()]})
            for a in r["auftraege"]:
                journal.append({"tag": t["tag"], "art": a["art"], "text": f"{a['art']} {de(a['stueck'], 4)} Stück {a['kuerzel']} zu {de(a['kurs'])} = {de(a['betrag'], 0)} "
                                                                     f"(Kosten {de(a['kosten'])}) – {a['grund']}.",
                                "kuerzel": a["kuerzel"], "name": a.get("name") or k.info.get(a["kuerzel"], {}).get("name", a["kuerzel"]), "stueck": r2(a["stueck"], 4),
                                "kurs": r2(a["kurs"], 4), "betrag": r2(a["betrag"]), "kosten": r2(a["kosten"]), "grund": a["grund"]})
            for h in r["hinweise"]:
                journal.append({"tag": t["tag"], "art": "Hinweis", "text": h})
        pos = [{"kuerzel": p["kuerzel"], "name": k.info.get(p["kuerzel"], {}).get("name", p["kuerzel"]), "art": ART_TEXT.get(k.info.get(p["kuerzel"], {}).get("art"), ""),
                "einstieg_tag": p["einstieg_tag"], "einstieg_kurs": r2(p["einstieg_kurs"], 4), "stueck": r2(p["stueck"], 4), "kurs": r2(p["kurs"], 4),
                "kurs_datum": p.get("kurs_tag"), "gesperrt_kursnaht": p["kuerzel"] in k.naht_offen, "wert": r2(p["wert"]),
                "anteil_prozent": r2(p["wert"] / d["wert"] * 100, 1), "einstand": r2(p["einstand"]), "gewinn_betrag": r2(p["wert"] - p["einstand"]),
                "gewinn_prozent": r2((p["wert"] / p["einstand"] - 1) * 100, 1), "haltedauer_tage": int((heute - pd.Timestamp(p["einstieg_tag"])).days)}
               for p in sorted(d["positionen"], key=lambda p: -p["wert"])]
        out["regeln"][regel] = {
            "name": meta["name"], "kurz": meta["kurz"], "takt": meta["takt"], "wert": r2(d["wert"]), "cash": r2(d["bar"]), "aktienquote_prozent": r2((1 - d["bar"] / d["wert"]) * 100, 1),
            "rendite_seit_start_prozent": r2((d["wert"] / stand["startkapital"] - 1) * 100), "qqq_seit_start_prozent": r2((d["qqq"] / stand["startkapital"] - 1) * 100),
            "spy_seit_start_prozent": r2((d["spy"] / stand["startkapital"] - 1) * 100), "groesster_rueckgang_prozent": r2(float((wert / hoch - 1).min()) * 100, 1),
            "verlauf": {"t": [t["tag"] for t in tage], "depot": [round(t["regeln"][regel]["wert"], 2) for t in tage], "qqq": [round(t["regeln"][regel]["qqq"], 2) for t in tage],
                        "spy": [round(t["regeln"][regel]["spy"], 2) for t in tage], "cash_quote": [round(t["regeln"][regel]["bar"] / t["regeln"][regel]["wert"] * 100, 1) for t in tage]},
            "positionen": pos,
            "abgeschlossene_trades": [{"kuerzel": x["kuerzel"], "name": k.info.get(x["kuerzel"], {}).get("name", x["kuerzel"]), "kauf_tag": x["kauf_tag"], "verkauf_tag": x["verkauf_tag"],
                                       "kaufkurs": r2(x["kaufkurs"], 4), "verkaufskurs": r2(x["verkaufskurs"], 4), "eingesetzt": r2(x["eingesetzt"]), "ergebnis_betrag": r2(x["ergebnis"]),
                                       "ergebnis_prozent": r2(x["prozent"], 1), "haltedauer_tage": x["tage"], "grund": x["grund"]} for x in trades],
            "trefferquote_prozent": r2(sum(x["ergebnis"] > 0 for x in trades) / len(trades) * 100, 1) if trades else None,
            "profit_faktor": r2(gew / verl) if trades and verl > 0 else None,
            "kosten_gesamt": r2(sum(a["kosten"] for t in tage for a in t["regeln"][regel]["auftraege"])),
            "auftraege_gesamt": sum(len(t["regeln"][regel]["auftraege"]) for t in tage),
            "klumpen_warnung": klumpen([p["kuerzel"] for p in d["positionen"]], k.info) if regel == "staerkste5" else None,
            "journal": journal[::-1],
        }
    return out


# ================================================================= bot_makro.json
def _reihe(schluessel: str) -> pd.Series | None:
    if schluessel == "VIX":
        d = bot._kurse(["^VIX"]).get("^VIX")
        return None if d is None else d["Close"].dropna()
    return bot.fred(schluessel)


def makro_datei() -> dict:
    lagen = json.loads(LAGEN_DATEI.read_text(encoding="utf-8"))
    out = {"erstellt": dt.datetime.now().isoformat(timespec="minutes"), "urteil": lagen["urteil"], "lesehilfe": lagen["lesehilfe"], "markt": lagen["markt"], "einheit": lagen["einheit"],
           "reihen": [], "lagen": [], "lagen_stand": None, "lagen_hinweis": None,
           "lagen_luecke": "Arbeitslosenquote und Verbraucherpreise für Oktober 2025 wurden nie veröffentlicht; für „gilt heute“ wird die Lücke mit dem Vormonatswert überbrückt. "
                           "Die Prüfung selbst hat die davon betroffenen Monate ausgelassen.", "pruefung": {"stufe1": lagen["stufe1"], "stufe3": lagen["stufe3"], "quelle": lagen["quelle"]}}
    for schluessel, name, einheit, quelle, takt in REIHEN:
        e = {"schluessel": schluessel, "name": name, "einheit": einheit, "quelle": quelle, "wert": None, "datum": None}
        try:
            s = _reihe(schluessel)
            if s is not None and len(s):
                s.index = pd.DatetimeIndex(s.index)
                kurz = s.index[-1] - (pd.DateOffset(months=1) if takt == "monat" else pd.Timedelta(days=28))
                hist = s if takt == "monat" else s.resample("W-FRI").last().dropna()
                hist = hist.iloc[-60:] if takt == "monat" else hist.iloc[-104:]
                e |= {"wert": r2(s.iloc[-1], 3), "datum": s.index[-1].strftime("%Y-%m-%d"), "veraenderung_kurz": r2(s.iloc[-1] - s.asof(kurz), 3),
                      "veraenderung_kurz_bezug": "zum Vormonat" if takt == "monat" else "gegenüber vor 4 Wochen",
                      "veraenderung_jahr": r2(s.iloc[-1] - s.asof(s.index[-1] - pd.DateOffset(years=1)), 3),
                      "historie": {"t": [d.strftime("%Y-%m-%d") for d in hist.index], "v": [r2(v, 3) for v in hist.values]}}
                if schluessel == "UNRATE":
                    u3 = s.rolling(3).mean()
                    sahm = u3 - u3.shift(1).rolling(12).min()
                    e["sahm"] = {"wert": r2(sahm.iloc[-1]), "schwelle": 0.5, "ausgeloest": bool(sahm.iloc[-1] >= 0.5),
                                 "erklaerung": "Sahm-Wert: 3-Monats-Schnitt der Arbeitslosenquote minus sein Tief der 12 Monate davor; ab 0,5 gilt die Regel als ausgelöst"}
        except Exception as ex:
            e["fehler"] = f"{ex.__class__.__name__}: {ex}"
        out["reihen"].append(e)
    heute = {}
    try:
        import bot_makro as M
        m, _ = M.makro(luecken_fuellen=True)      # Oktober 2025 wurde nie veroeffentlicht – sonst blieben Sahm und Inflation ein Jahr leer
        mw = M.monatswerte(M.markt()["sp"])
        mw = mw.iloc[:-1]                                              # der laufende Monat ist noch nicht abgeschlossen
        m = m.reindex(pd.period_range("1919-01", mw.index[-1], freq="M"))
        for name, flag in M.lagen_flaggen(m, mw, M.vorhersagen_kern(m)).items():
            f = flag.dropna()
            if len(f):
                heute[name.split()[0]] = (bool(f.iloc[-1]), str(f.index[-1]))
        out["lagen_stand"] = max(v[1] for v in heute.values()) if heute else None
    except Exception as ex:
        out["lagen_hinweis"] = f"„Gilt heute“ nicht bestimmbar ({ex.__class__.__name__}: {ex}) – die Tabelle zeigt nur die Geschichte."
    for lage in lagen["lagen"]:
        h = heute.get(lage["schluessel"])
        out["lagen"].append({k: v for k, v in lage.items() if k != "name_in_pruefung"} | {"gilt_heute": None if h is None else h[0], "gilt_heute_monat": None if h is None else h[1]})
    return out


# ================================================================= Alles schreiben
def schreiben(ordner: Path, start: str | None = None, bis: str | None = None, probe: bool = False, protokoll=print) -> dict:
    """Tagebuch fortschreiben und die vier Dateien nach <ordner> schreiben. Rueckgabe: Groesse je Datei in Bytes."""
    ordner = Path(ordner)
    ordner.mkdir(parents=True, exist_ok=True)
    k, folge, gesperrt = D.lade_kurse()
    D.fortschreiben(bis=bis, start=start, k=k, folge=folge, protokoll=protokoll)
    tage = D.alle_tage()
    groesse = {"bot_signale.json": _json(ordner / "bot_signale.json", signale(k, folge, gesperrt, tage[-1], probe)),
               "bot_depot.json": _json(ordner / "bot_depot.json", depot_datei(tage, k, probe))}
    for name, quelle in EINGEFROREN.items():
        shutil.copyfile(quelle, ordner / name)
        groesse[name] = (ordner / name).stat().st_size
    groesse["bot_makro.json"] = _json(ordner / "bot_makro.json", makro_datei())
    protokoll("Bot-Dateien: " + ", ".join(f"{n} {g / 1000:.0f} kB" for n, g in groesse.items()))
    return groesse


def rueckfall(ordner: Path) -> str:
    """Wenn der Bot-Teil eines Laufs scheitert: die eingefrorene Datei aus dem Repo und die zuletzt veroeffentlichten uebrigen Dateien
    in den Seiten-Ordner legen (nur in der Pipeline, mit Zeitlimit; klappt es nicht, fehlt die Datei und die Seite zeigt den Reiter leer)."""
    import requests
    ordner = Path(ordner)
    ordner.mkdir(parents=True, exist_ok=True)
    getan = []
    for name, quelle in EINGEFROREN.items():
        if not (ordner / name).exists() and quelle.exists():
            shutil.copyfile(quelle, ordner / name)
            getan.append(f"{name} aus dem Repo")
    repo, besitzer = os.environ.get("GITHUB_REPOSITORY", ""), os.environ.get("GITHUB_REPOSITORY_OWNER", "")
    if repo and besitzer:
        basis = f"https://{besitzer}.github.io/{repo.split('/', 1)[1]}/daten/"
        for name in DATEIEN:
            if (ordner / name).exists():
                continue
            try:
                a = requests.get(basis + name, timeout=20)
                a.raise_for_status()
                json.loads(a.content)
                (ordner / name).write_bytes(a.content)
                getan.append(f"{name} vom letzten Stand der Seite")
            except Exception as ex:
                getan.append(f"{name} fehlt ({ex.__class__.__name__})")
    return ", ".join(getan) or "nichts zu tun"


if __name__ == "__main__":
    arg = sys.argv[1:]
    wert = lambda name: arg[arg.index(name) + 1] if name in arg else None
    if not arg or arg[0].startswith("--"):
        print(__doc__)
    else:
        schreiben(Path(arg[0]), start=wert("--start"), bis=wert("--bis"), probe="--probe" in arg)
