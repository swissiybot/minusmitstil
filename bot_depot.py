"""Bot – Papier-Depot im Vorwaerts-Betrieb: drei eingefrorene Regeln, Tag fuer Tag fortgeschrieben, unveraenderlich protokolliert.

Kein echtes Geld, keine Auftraege an eine Boerse: ein Modell-Depot (100.000 je Regel), das ab dem ersten Produktiv-Lauf
mit echten neuen Kursen mitlaeuft. Die Regeln stammen unveraendert aus bot_festgelegt.json (Forschungsrunde 2):

  staerkste5  „Staerkste 5“        = A-beides:    beste 5 nach 12-1-Momentum geteilt durch Schwankung aus ETFs + Bitcoin +
                                                  Nasdaq-100-Aktien, woechentlich, halten bis Platz 10, ohne Regime
  hebel       „Hebel mit Schalter“ = C-N100-halb: monatlich; QQQ UND SPY ueber ihrer 40-Wochen-Linie -> halb QLD (2x), halb QQQ,
                                                  sonst Cash
  schutz      „Schutz-Depot“       = B-QQQ:       monatlich; derselbe Schalter -> QQQ, sonst Cash

Ausfuehrung wie in der Rueckrechnung: Entscheidung zum Schluss des letzten Handelstags der Woche bzw. des Monats, Umsetzung
zum Eroeffnungskurs des naechsten Handelstags, 0,10 % Kosten je Kauf und Verkauf, Cash mit Geldmarktzins (TB3MS, ab dem
Folgemonat). Auftraege unter 1 Prozentpunkt des Depots entfallen (ausser Komplettverkauf).

TAGEBUCH (daten/bot_tagebuch/JJJJ-MM-TT.json): je verarbeitetem Handelstag EINE Datei mit dem Stand aller drei Depots nach
Boersenschluss und allen Buchungen des Tages – maschinenlesbar: je Regel „auftraege“ (art, kuerzel, name, kurs, stueck, betrag,
kosten, grund), „abgeschlossen“ (fertige Positionen), „entscheidung“ (tag, ziel, schalter, uebernahme) und „hinweise“. Dateien werden nur neu angelegt, nie geaendert; jede nennt die Pruefsumme
ihrer Vorgaengerin (bot_tagebuch_pruefung.py prueft die Kette). Der Stand von heute ist immer die juengste Datei.
  - Wiederholte Laeufe am selben Tag buchen nichts doppelt: fuer einen Tag mit Datei wird nichts mehr gerechnet.
  - Ausgefallene Laeufe werden nachgeholt: jeder fehlende Handelstag wird einzeln gerechnet, mit den Kursen genau dieses
    Tages (Entscheidung nur mit Daten bis zum Vortag, Ausfuehrung zur Eroeffnung des Tages selbst).
  - Verarbeitet werden nur ABGESCHLOSSENE Handelstage (Datum vor dem heutigen Datum in New York).

START: Der Starttag ist KEIN eigener Entscheidungstag (ein frei gewaehlter Tag waere eine neue, ungetestete Variante). Das
Depot uebernimmt zur ersten Eroeffnung nach dem Start die Ziel-Gewichte, die die Regel an ihrem letzten REGULAEREN
Entscheidungstag (letzter Wochen- bzw. Monatsschluss bis zum Starttag) festgelegt haette; danach gelten nur noch regulaere
Entscheidungstage. Fuer „Staerkste 5“ wird die Auswahl dafuer 52 Wochen lang vorgerechnet (nur die Auswahl, kein Depot),
damit auch Werte auf Platz 6 bis 10 dabei sind, die die Regel zu diesem Zeitpunkt noch gehalten haette.

ABWEICHUNGEN von der Rueckrechnungs-Fassung (siehe ABWEICHUNGEN unten; stehen auch in den Daten der Seite):
  Uebernahme des Stands beim Start, eine Aktiengattung je Firma, Ausbuchen nach 5 Handelstagen ohne Kurs, Warten auf
  vollstaendige Kurse (hoechstens 3 Handelstage), heutige Nasdaq-100-Liste statt rekonstruierter Mitgliedschaft.
"""
import datetime as dt
import hashlib
import json
import math
import os
import re
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

import einstellungen as E
import bot
from bot_forschung import MIN_DIFF, gewichte

TAGEBUCH = Path(os.environ.get("BOT_TAGEBUCH", E.DATEN / "bot_tagebuch"))
FESTGELEGT = Path(__file__).resolve().parent / "bot_festgelegt.json"
STARTKAPITAL = bot.START_KAPITAL
KOSTEN = bot.KOSTEN
KALENDER_AB = "1999-03-10"          # wie in der Forschungsrunde (gleiche Zahlen bis auf die letzte Stelle)
OHNE_KURS_TAGE = 5                  # so viele Handelstage in Folge ohne Kurs -> Position wird zum letzten bekannten Kurs ausgebucht
WARTE_TAGE = 3                      # so lange wird hoechstens auf vollstaendige Kurse eines Tages gewartet
VORLAUF_WOCHEN = 52                 # „Staerkste 5“: so lange wird die Auswahl vor dem Start vorgerechnet (Rang-Hysterese braucht Vorgeschichte)
INDEX, HEBEL2X = "QQQ", "QLD"
REGELN = {
    "staerkste5": {"name": "Stärkste 5", "familie": "A-beides", "takt": "woche",
                   "kurz": "Die 5 stärksten Werte aus ETFs, Bitcoin und Nasdaq-100-Aktien, wöchentlich geprüft."},
    "hebel": {"name": "Hebel mit Schalter", "familie": "C-N100-halb", "takt": "monat",
              "kurz": "Stehen QQQ und SPY über ihrer 40-Wochen-Linie: halb Nasdaq-100 2x (QLD), halb QQQ – sonst Cash. Monatlich geprüft."},
    "schutz": {"name": "Schutz-Depot", "familie": "B-QQQ", "takt": "monat",
               "kurz": "Stehen QQQ und SPY über ihrer 40-Wochen-Linie: QQQ – sonst Cash. Monatlich geprüft."},
}
ABWEICHUNGEN = [
    {"kurz": "Start: Übernahme des Stands", "text": "Der Starttag ist kein eigener Entscheidungstag. Das Depot übernimmt zur ersten Eröffnung nach dem Start die "
     "Ziel-Gewichte vom letzten regulären Wochen- bzw. Monatsschluss; danach gelten nur reguläre Entscheidungstage. Für „Stärkste 5“ wird die Auswahl dafür "
     f"{VORLAUF_WOCHEN} Wochen vorgerechnet (mit der heutigen Werteliste). Die Rückrechnung begann an einem Tag, der ohnehin Wochen- und Monatsende war."},
    {"kurz": "Eine Aktiengattung je Firma", "text": "GOOG und GOOGL zählen als eine Firma; nur die zuerst gelistete Gattung nimmt teil. "
     "In der Rückrechnung konnten beide gleichzeitig im Depot liegen."},
    {"kurz": "Werte ohne Kurs", "text": f"Hat ein gehaltener Wert {OHNE_KURS_TAGE} Handelstage in Folge keinen Kurs (eine volle Handelswoche – länger als jeder "
     "reguläre Feiertagsausfall), wird er zum letzten bekannten Kurs ausgebucht. In der Rückrechnung blieb er liegen."},
    {"kurz": "Sperre bei ungeklärtem Kurssprung", "text": "Kann die Kursbeschaffung einen Wert nach einem Split nicht sauber neu laden, ist er gesperrt: Er bekommt keinen Rang, "
     "wird nicht gekauft, und eine gehaltene Position wird weder verkauft noch nachgekauft noch ausgebucht, bis die Reihe geheilt ist. Eine Daten-Sperre wie „ohne Kurs“, keine Auswahlregel."},
    {"kurz": "Warten auf vollständige Kurse", "text": f"Fehlt an einem Tag der Kurs eines gehaltenen oder zu kaufenden Werts, wartet der Lauf bis zu {WARTE_TAGE} "
     "Handelstage auf den Nachtrag, bevor er den Tag rechnet. Die Rückrechnung kannte keine Lieferlücken."},
    {"kurz": "Nasdaq-100-Liste", "text": "Vorwärts gilt die jeweils aktuelle Mitgliederliste (täglich von Wikipedia). Die Rückrechnung nutzte die "
     "nachträglich rekonstruierte Mitgliedschaft, soweit Kurse vorhanden waren."},
    {"kurz": "Nicht voll investiert", "text": "„Stärkste 5“ ist nicht voll investiert: Bei 5 Werten und höchstens 15 % je Einzelaktie bleiben bis zu 25 % Cash "
     "(in der Rückrechnung im Schnitt 21 %). Das ist so getestet und bleibt so."},
    {"kurz": "Klumpen", "text": "Die Grenze von 35 % je Branche sieht nicht in ETFs hinein (z. B. Südkorea-ETF ≈ Speicherchips). Das wird nicht „repariert“ "
     "(wäre eine neue, ungetestete Regel), sondern als Warnhinweis ausgegeben."},
]


# ================================================================= Universum
def universum() -> tuple[dict, list[str], list[dict]]:
    """Werte der Regel „Staerkste 5“: ungehebelte US-ETFs der Werteliste, Rohstoff-Korb, Bitcoin, heutige Nasdaq-100-Mitglieder.
    Rueckgabe: info {Kuerzel: name, branche, art}, Reihenfolge, gesperrte Werte (zweite Aktiengattung)."""
    etfs = [e for e in E.ETFS if not e.get("hebel") and not e.get("bot_aus") and e.get("branche") != E.HEBEL_BRANCHE and not e["etf"].endswith(bot.FREMD_LISTING)]
    info = {e["etf"]: {"name": e["name"], "branche": e.get("branche", "Index"), "art": "etf"} for e in etfs}
    for r in E.ROHSTOFFE:
        if r["art"] == "etf":
            info[r["symbol"]] = {"name": r["name"], "branche": "Rohstoff", "art": "etf"}
    info[E.BITCOIN["symbol"]] = {"name": "Bitcoin", "branche": "Krypto", "art": "krypto"}
    folge, gesperrt, firmen = list(info), [], {}
    f = bot.DATEN / "nasdaq100.json"
    for m in (json.loads(f.read_text())["mitglieder"] if f.exists() else []):
        firma = re.sub(r"\s*\((Class|Series) [A-Z]\)\s*$", "", m["name"]).strip().lower()
        if firma in firmen:
            gesperrt.append({"kuerzel": m["symbol"], "name": m["name"], "art": "aktie", "grund": f"zweite Aktiengattung derselben Firma ({firmen[firma]} nimmt teil)"})
            continue
        firmen[firma] = m["symbol"]
        if m["symbol"] not in info:
            info[m["symbol"]] = {"name": m["name"], "branche": m["branche"], "art": "aktie", "untersektor": m.get("untersektor", "")}
            folge.append(m["symbol"])
    for s, d in ((INDEX, "Nasdaq-100"), ("SPY", "S&P 500"), (HEBEL2X, "Nasdaq-100 2x (ProShares Ultra QQQ)")):
        info.setdefault(s, {"name": d, "branche": "Hebel 2x" if s == HEBEL2X else "Index", "art": "etf"})
    return info, folge, gesperrt


# ================================================================= Kurse und Kennzahlen (nur was die drei Regeln brauchen)
class Kurse:
    """Tagesdaten auf dem Handelskalender (Tage mit SPY-Kurs) und die Kennzahlen der Regeln – dieselben Formeln wie bot.Markt."""

    def __init__(self, info: dict, symbole: list[str], bis=None, kurse: dict | None = None, naht_offen=None):
        """kurse/naht_offen: nur fuer Tests – sonst kommen die Kurse aus der Kursdatei und die Sperrliste aus kurse_lauf.json."""
        self.info = info
        k = kurse if kurse is not None else bot._kurse(list(dict.fromkeys(list(symbole) + ["SPY", INDEX, HEBEL2X])))
        if naht_offen is None:
            try:   # Werte, deren Kursreihe an der Naht einen ungeklaerten Sprung hat und nicht neu geladen werden konnte (kurse.py)
                naht_offen = json.loads((bot.DATEN / "kurse_lauf.json").read_text()).get("naht_offen", []) if kurse is None else []
            except Exception:
                naht_offen = []
        self.naht_offen = set(naht_offen)
        kal = k["SPY"].index[k["SPY"].index >= KALENDER_AB]
        if bis is not None:
            kal = kal[kal <= pd.Timestamp(bis)]
        self.kal = kal
        btc = E.BITCOIN["symbol"]
        k = {s: (bot.auf_kalender(d[d.index <= kal[-1]], kal) if s == btc else d[d.index <= kal[-1]]) for s, d in k.items()}
        self.sym = [s for s in dict.fromkeys(list(symbole) + ["SPY", INDEX, HEBEL2X]) if s in k and len(k[s])]
        self.spalte = {s: j for j, s in enumerate(self.sym)}
        feld = lambda f: pd.DataFrame({s: k[s][f] for s in self.sym}).reindex(kal)
        Cdf = feld("Close")
        self.O, self.C, self.CF = feld("Open").values, Cdf.values, Cdf.ffill().values
        woche = kal.to_period("W-FRI")
        self.ist_we = np.r_[woche[:-1] != woche[1:], kal[-1].weekday() == 4]
        self.ist_me = np.r_[kal.month[:-1] != kal.month[1:], False]
        cf5 = Cdf.ffill(limit=5)
        lr = np.log(cf5).diff()
        mom = cf5.shift(21) / cf5.shift(bot.MOM_TAGE) - 1
        vol = lr.rolling(bot.MOM_TAGE - 21, min_periods=(bot.MOM_TAGE - 21) * 3 // 4).std().shift(21) * math.sqrt(252)
        self.MASS = (mom / vol).values                                    # 12-1-Rendite geteilt durch Schwankung
        we_tage = kal[self.ist_we]
        pos = np.searchsorted(we_tage.values, kal.values, side="left")
        ganz = pos < len(we_tage)
        wc = Cdf[["QQQ", "SPY"]][ganz].groupby(pos[ganz]).last()
        wc.index = we_tage[wc.index]
        self.wochen_schluss, self.wochen_linie = wc, wc.rolling(40).mean()  # Wochenschlusskurse und 40-Wochen-Linie (QQQ, SPY) – auch fuer die Grafik
        self.S40 = self.wochen_linie.reindex(kal).ffill().values           # 40-Wochen-Linie (letzte abgeschlossene Woche)
        zm = bot.fred("TB3MS")
        if zm is not None:
            zm = zm.copy()
            zm.index = zm.index + pd.DateOffset(months=1)
            self.zins = zm[zm.index <= kal[-1]].reindex(kal, method="ffill").fillna(0.0).values
        else:
            self.zins = np.zeros(len(kal))
        self.tagnr = kal.values.astype("datetime64[D]").astype(int)
        self.fehlt = np.zeros((len(kal), len(self.sym)), dtype=int)       # Handelstage in Folge ohne Kurs
        leer = np.isnan(self.C)
        for i in range(1, len(kal)):
            self.fehlt[i] = np.where(leer[i], self.fehlt[i - 1] + 1, 0)

    def tag(self, i: int) -> str:
        return self.kal[i].strftime("%Y-%m-%d")

    def index_von(self, tag: str) -> int:
        i = int(self.kal.searchsorted(pd.Timestamp(tag)))
        if i >= len(self.kal) or self.kal[i] != pd.Timestamp(tag):
            raise KeyError(f"{tag} ist kein Handelstag der Kursdatei")
        return i

    def schalter(self, i: int) -> dict:
        """Trend-Schalter (Signal a der Rueckrechnung, umgekehrt): an, wenn QQQ UND SPY ueber ihrer 40-Wochen-Linie schliessen."""
        c = [self.CF[i, self.spalte[s]] for s in ("QQQ", "SPY")]
        ab = {s: (c[j] / self.S40[i, j] - 1) * 100 for j, s in enumerate(("QQQ", "SPY"))}
        return {"an": bool(self.C[i, self.spalte["QQQ"]] > self.S40[i, 0] and self.C[i, self.spalte["SPY"]] > self.S40[i, 1]),
                "abstand_qqq": ab["QQQ"], "abstand_spy": ab["SPY"]}

    def rangliste(self, i: int, folge: list[str]) -> list[tuple[str, float]]:
        """Teilnehmende Werte am Tag i nach Momentum-Mass absteigend (Gleichstand: Reihenfolge der Liste)."""
        sym = [s for s in folge if s in self.spalte and s not in self.naht_offen]      # gesperrt: Kursreihe mit ungeklaertem Sprung
        j = np.array([self.spalte[s] for s in sym], dtype=int)
        wert = self.MASS[i, j]
        ok = np.isfinite(wert) & np.isfinite(self.C[i, j])
        sym, wert = [s for s, o in zip(sym, ok) if o], wert[ok]
        return [(sym[k], float(wert[k])) for k in np.argsort(-wert, kind="stable")]


# ================================================================= Regeln: Ziel-Gewichte am Entscheidungstag
def ziel(regel: str, k: Kurse, i: int, auswahl: list[str], folge: list[str], n: int = 5) -> dict:
    """Ziel-Gewichte der Regel mit dem Wissen vom Schluss des Tages i. Rueckgabe: gewichte, auswahl (neu), gruende je Wert."""
    if regel == "staerkste5":
        rang = k.rangliste(i, folge(i) if callable(folge) else folge)      # aufrufbar: Mitglieder je Tag (nur Rueckrechnung/Tests)
        platz = {s: r for r, (s, _) in enumerate(rang)}
        neu = [s for s in auswahl if s in k.naht_offen or (s in platz and platz[s] < 2 * n)]   # gesperrte Werte bleiben, bis ihre Kursreihe geheilt ist
        raus = {s: (f"nicht mehr unter den besten {2 * n} (Platz {platz[s] + 1})" if s in platz else "nimmt nicht mehr teil (kein Kurs, zu kurze Geschichte oder nicht mehr im Universum)")
                for s in auswahl if s not in neu}
        rein = {}
        for s, _ in rang:
            if len(neu) >= n:
                break
            if s not in neu:
                neu.append(s)
                rein[s] = f"neu unter den besten {n} (Platz {platz[s] + 1})"
        return {"gewichte": gewichte(neu, 1.0, k.info), "auswahl": neu, "rein": rein, "raus": raus, "schalter": None}
    sch = k.schalter(i)
    if regel == "hebel":
        w = {HEBEL2X: 0.5, INDEX: 0.5} if sch["an"] else {}
    elif regel == "schutz":
        w = {INDEX: 1.0} if sch["an"] else {}
    else:
        raise ValueError(regel)
    grund = "Trend-Schalter an (QQQ und SPY über der 40-Wochen-Linie)" if sch["an"] else "Trend-Schalter aus (QQQ oder SPY unter der 40-Wochen-Linie)"
    return {"gewichte": w, "auswahl": [], "rein": {s: grund for s in w}, "raus": {s: grund for s in (INDEX, HEBEL2X) if s not in w}, "schalter": sch}


def entscheidungstag(regel: str, k: Kurse, i: int) -> bool:
    """Regulaerer Entscheidungstag: letzter Handelstag der Woche bzw. des Monats (sicher, sobald ein spaeterer Handelstag in den Kursen steht)."""
    return bool((k.ist_we if REGELN[regel]["takt"] == "woche" else k.ist_me)[i])


def uebernahme(regel: str, k: Kurse, start_i: int, folge: list[str]) -> dict:
    """Start: Ziel-Gewichte vom letzten regulaeren Entscheidungstag bis einschliesslich Starttag. Bei „Staerkste 5“ wird die Auswahl
    VORLAUF_WOCHEN lang Woche fuer Woche vorgerechnet (Rang-Hysterese), ohne Depot und ohne Buchungen."""
    d = start_i
    while d > 0 and not entscheidungstag(regel, k, d):
        d -= 1
    auswahl: list[str] = []
    if regel == "staerkste5":
        for j in np.flatnonzero(k.ist_we[:d]):
            if j >= d - VORLAUF_WOCHEN * 5 - 4:
                auswahl = ziel(regel, k, int(j), auswahl, folge)["auswahl"]
    z = ziel(regel, k, d, auswahl, folge)
    text = f"Start: Übernahme des Stands vom {k.tag(d)}"
    if regel == "staerkste5":
        platz = {s: r + 1 for r, (s, _) in enumerate(k.rangliste(d, folge(d) if callable(folge) else folge))}
        rein = {s: f"{text} – damals Platz {platz[s]}" for s in z["auswahl"]}
    else:
        rein = {s: f"{text} – damals Trend-Schalter an" for s in z["gewichte"]}
    return z | {"tag_i": d, "rein": rein}


# ================================================================= Ein Handelstag
def neues_depot() -> dict:
    return {"wert": STARTKAPITAL, "bar": STARTKAPITAL, "positionen": [], "auswahl": [], "auftraege": [], "abgeschlossen": [],
            "qqq": STARTKAPITAL, "spy": STARTKAPITAL, "hinweise": []}


def tagesschritt(regel: str, alt: dict, k: Kurse, i: int, start_i: int, folge: list[str], korrekturen: bool = True, kosten: float = KOSTEN) -> dict:
    """Rechnet den Handelstag i fuer eine Regel aus dem Stand des Vortags (alt). Nutzt nur Kurse bis einschliesslich Tag i;
    die Entscheidung (falls der Vortag Entscheidungstag war) nur Kurse bis zum Vortag."""
    col = k.spalte
    v = i - 1
    bar = alt["bar"] * (1 + k.zins[v] / 100 * (k.tagnr[i] - k.tagnr[v]) / 365)
    pos = {p["kuerzel"]: dict(p) for p in alt["positionen"]}
    auswahl, auftraege, fertig, hinweise, entscheidung = list(alt["auswahl"]), [], [], [], None
    for s in [s for s in pos if s not in col]:                               # Kursreihe ganz verschwunden: zum letzten gebuchten Wert ausbuchen
        p = pos.pop(s)
        erloes = p["wert"] * (1 - kosten)
        bar += erloes
        fertig.append({"kuerzel": s, "kauf_tag": p["einstieg_tag"], "verkauf_tag": k.tag(i), "kaufkurs": p["einstieg_kurs"], "verkaufskurs": p["kurs"],
                       "eingesetzt": p["gekauft"], "ergebnis": p["erloest"] + erloes - p["gekauft"], "prozent": ((p["erloest"] + erloes) / p["gekauft"] - 1) * 100,
                       "tage": int((pd.Timestamp(k.tag(i)) - pd.Timestamp(p["einstieg_tag"])).days), "grund": "Kursende (Kursreihe nicht mehr vorhanden)"})
        auftraege.append({"art": "Verkauf", "kuerzel": s, "name": k.info.get(s, {}).get("name", s), "kurs": p["kurs"], "stueck": p["stueck"], "betrag": p["wert"],
                          "kosten": p["wert"] * kosten, "grund": "Kursende (Kursreihe nicht mehr vorhanden)"})
        hinweise.append(f"{s}: Kursreihe nicht mehr vorhanden – zum letzten gebuchten Kurs ausgebucht")
    def basis(s, p):
        """Schlusskurs des Tages, mit dem die Position zuletzt bewertet wurde – im HEUTIGEN Bereinigungsstand der Kursdatei."""
        if p.get("kurs_tag"):
            try:
                c = k.C[k.index_von(p["kurs_tag"]), col[s]]
                if np.isfinite(c):
                    return c
            except KeyError:
                pass
        return k.CF[v, col[s]]
    q = {s: p["wert"] / basis(s, p) for s, p in pos.items()}                 # Stueck in der heutigen Kursbasis (Dividenden/Splits stecken im Kurs)

    def buche(s, menge, kurs, grund):
        nonlocal bar
        betrag, geb = abs(menge) * kurs, abs(menge) * kurs * kosten
        if menge > 0:
            bar -= betrag + geb
            p = pos.setdefault(s, {"kuerzel": s, "einstieg_tag": k.tag(i), "einstieg_kurs": kurs, "einstand": 0.0, "gekauft": 0.0, "erloest": 0.0})
            p["einstand"] += betrag + geb
            p["gekauft"] += betrag + geb
            q[s] = q.get(s, 0.0) + menge
        else:
            anteil = min(-menge / q[s], 1.0)
            bar += betrag - geb
            p = pos[s]
            p["einstand"] *= 1 - anteil
            p["erloest"] += betrag - geb
            q[s] += menge
            if q[s] <= 1e-12:
                fertig.append({"kuerzel": s, "kauf_tag": p["einstieg_tag"], "verkauf_tag": k.tag(i), "kaufkurs": p["einstieg_kurs"], "verkaufskurs": kurs,
                               "eingesetzt": p["gekauft"], "ergebnis": p["erloest"] - p["gekauft"], "prozent": (p["erloest"] / p["gekauft"] - 1) * 100,
                               "tage": int(k.tagnr[i] - k.tagnr[k.index_von(p["einstieg_tag"])]), "grund": grund})
                del q[s], pos[s]
        auftraege.append({"art": "Kauf" if menge > 0 else "Verkauf", "kuerzel": s, "name": k.info.get(s, {}).get("name", s), "kurs": kurs, "stueck": abs(menge),
                          "betrag": betrag, "kosten": geb, "grund": grund})

    # 1) War der Vortag Entscheidungstag (oder der Starttag: Uebernahme)? Dann Ziel-Gewichte (Wissen bis Vortag) zur heutigen Eroeffnung umsetzen
    start = korrekturen and v == start_i
    if start or entscheidungstag(regel, k, v):
        z = uebernahme(regel, k, v, folge) if start else ziel(regel, k, v, auswahl, folge)
        auswahl, soll_w = z["auswahl"], z["gewichte"]
        kurs = {s: k.O[i, col[s]] for s in set(q) | set(soll_w)}
        handelbar = sorted(s for s, x in kurs.items() if np.isfinite(x) and s not in k.naht_offen)
        zu = sorted(s for s in set(q) | set(soll_w) if s in k.naht_offen)
        if zu:
            hinweise.append("Kursreihe mit ungeklärtem Sprung (Split?) – gesperrt, weder gekauft noch verkauft, bis sie neu geladen ist: " + ", ".join(zu))
        wert = bar + sum(menge * (kurs[s] if np.isfinite(kurs[s]) else k.CF[v, col[s]]) for s, menge in q.items())
        plan = []
        for s in handelbar:
            soll, ist = soll_w.get(s, 0.0), q.get(s, 0.0) * kurs[s] / wert
            if abs(soll - ist) < MIN_DIFF and not (soll == 0.0 and ist > 0.0):
                continue
            plan.append((s, (soll - ist) * wert / kurs[s], soll))
        for kauf in (False, True):
            for s, menge, soll in plan:
                if (menge > 0) != kauf:
                    continue
                menge = min(menge, max(bar, 0.0) / (kurs[s] * (1 + kosten))) if kauf else -min(-menge, q.get(s, 0.0))
                if menge == 0:
                    continue
                if kauf:
                    grund = z["rein"].get(s, "Gewicht angepasst") if s not in pos else "Gewicht angepasst"
                else:
                    grund = z["raus"].get(s, "Gewicht angepasst") if soll == 0.0 else "Gewicht angepasst"
                buche(s, menge, kurs[s], grund)
        nicht = sorted(s for s in set(q) | set(soll_w) if s not in handelbar and s not in k.naht_offen)
        if nicht:
            hinweise.append("Ohne Eröffnungskurs, nicht gehandelt: " + ", ".join(nicht))
        entscheidung = {"tag": k.tag(z["tag_i"] if start else v), "ziel": {s: round(w, 6) for s, w in soll_w.items()}, "schalter": z["schalter"]} | ({"uebernahme": True} if start else {})
    # 2) Werte ohne Kurs ausbuchen
    if korrekturen:
        for s in sorted(q):
            if k.fehlt[i, col[s]] >= OHNE_KURS_TAGE and s not in k.naht_offen:      # gesperrte Werte warten auf die Heilung, sie werden nicht ausgebucht
                hinweise.append(f"{s}: {OHNE_KURS_TAGE} Handelstage ohne Kurs – zum letzten bekannten Kurs ausgebucht")
                buche(s, -q[s], k.CF[i, col[s]], f"Kursende ({OHNE_KURS_TAGE} Handelstage ohne Kurs)")
    # 3) Bewertung zum Schluss; Stueck so festhalten, wie sie der naechste Lauf aus Wert und Kurs wieder liest
    positionen, investiert = [], 0.0
    for s in sorted(q):
        c = k.CF[i, col[s]]
        w = q[s] * c
        investiert += w
        positionen.append(pos[s] | {"wert": w, "kurs": c, "stueck": w / c, "kurs_tag": k.tag(max(i - int(k.fehlt[i, col[s]]), 0))})
    f = lambda name: (k.C[i, col[name]] / k.O[i, col[name]] if v == start_i else k.CF[i, col[name]] / k.CF[v, col[name]])
    return {"wert": bar + investiert, "bar": bar, "positionen": positionen, "auswahl": auswahl, "auftraege": auftraege, "abgeschlossen": fertig,
            "qqq": alt["qqq"] * f("QQQ"), "spy": alt["spy"] * f("SPY"), "hinweise": hinweise} | ({"entscheidung": entscheidung} if entscheidung else {})


def vollstaendig(alt: dict, k: Kurse, i: int, start_i: int, folge: list[str]) -> bool:
    """Liegen fuer Tag i Eroeffnung und Schluss aller gehaltenen und (falls der Vortag Entscheidungstag war) aller zu kaufenden Werte vor?"""
    werte = {"QQQ", "SPY"}
    for regel, d in alt["regeln"].items():
        werte |= {p["kuerzel"] for p in d["positionen"] if p["kuerzel"] in k.spalte and k.fehlt[i - 1, k.spalte[p["kuerzel"]]] == 0}
        werte -= k.naht_offen
        if i - 1 == start_i:
            werte |= set(uebernahme(regel, k, i - 1, folge)["gewichte"])
        elif entscheidungstag(regel, k, i - 1):
            werte |= set(ziel(regel, k, i - 1, d["auswahl"], folge)["gewichte"])
    return all(np.isfinite(k.O[i, k.spalte[s]]) and np.isfinite(k.C[i, k.spalte[s]]) for s in werte - k.naht_offen)


# ================================================================= Tagebuch
def _dateien() -> list[Path]:
    return sorted(TAGEBUCH.glob("20??-??-??.json")) if TAGEBUCH.exists() else []


def letzter_stand() -> dict | None:
    d = _dateien()
    return json.loads(d[-1].read_text(encoding="utf-8")) if d else None


def alle_tage() -> list[dict]:
    return [json.loads(f.read_text(encoding="utf-8")) for f in _dateien()]


def _schreibe(stand: dict):
    """Neue Tagebuch-Datei anlegen – nie eine bestehende ueberschreiben."""
    TAGEBUCH.mkdir(parents=True, exist_ok=True)
    datei = TAGEBUCH / f"{stand['tag']}.json"
    if datei.exists():
        raise FileExistsError(f"Tagebuch-Eintrag {datei.name} gibt es schon – wird nicht ueberschrieben")
    vor = _dateien()
    if vor and vor[-1].stem >= stand["tag"]:
        raise RuntimeError(f"Tagebuch reicht schon bis {vor[-1].stem} – {stand['tag']} waere ein Eintrag in die Vergangenheit")
    stand["vorgaenger"] = hashlib.sha256(vor[-1].read_bytes()).hexdigest() if vor else None
    tmp = datei.with_suffix(".tmp")
    tmp.write_text(json.dumps(stand, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    tmp.replace(datei)


def regeln_pruefsumme() -> str:
    return hashlib.sha256(FESTGELEGT.read_bytes()).hexdigest()[:16]


def heute_new_york() -> str:
    return dt.datetime.now(ZoneInfo("America/New_York")).strftime("%Y-%m-%d")


def lade_kurse(bis=None) -> tuple[Kurse, list[str], list[dict]]:
    info, folge, gesperrt = universum()
    alt = letzter_stand()
    gehalten = [p["kuerzel"] for d in (alt or {"regeln": {}})["regeln"].values() for p in d["positionen"]]
    for s in gehalten:
        info.setdefault(s, {"name": s, "branche": f"ohne Angabe ({s})", "art": "aktie"})
    return Kurse(info, folge + gehalten, bis=bis), folge, gesperrt


def fortschreiben(bis: str | None = None, start: str | None = None, k: Kurse | None = None, folge: list[str] | None = None, protokoll=print,
                  korrekturen: bool = True) -> dict:
    """Der taegliche Lauf: holt alle noch nicht gebuchten abgeschlossenen Handelstage nach (je Tag eine neue Tagebuch-Datei).
    bis = letzter Tag, der gerechnet werden darf (Voreinstellung: der Tag vor heute in New York). start = Starttag fuer ein
    leeres Tagebuch (Voreinstellung: der letzte abgeschlossene Handelstag). korrekturen=False nur fuer den Test gegen die
    Rueckrechnung (ohne Start-Uebernahme, ohne Ausbuchen, ohne Warten). Rueckgabe: was getan wurde."""
    if k is None:
        k, folge, _ = lade_kurse()
    grenze = pd.Timestamp(bis) if bis else pd.Timestamp(heute_new_york()) - pd.Timedelta(days=1)
    letzter = int(k.kal.searchsorted(grenze, side="right")) - 1          # juengster abgeschlossener Handelstag in der Kursdatei
    stand = letzter_stand()
    getan = {"neu_gestartet": None, "tage": [], "wartet_auf_kurse": None}
    if stand is None:
        s_i = k.index_von(start) if start else letzter
        stand = {"tag": k.tag(s_i), "start": k.tag(s_i), "erstellt": dt.datetime.now().isoformat(timespec="seconds"), "regeln_pruefsumme": regeln_pruefsumme(),
                 "startkapital": STARTKAPITAL, "regeln": {r: neues_depot() for r in REGELN}}
        _schreibe(stand)
        getan["neu_gestartet"] = stand["tag"]
        protokoll(f"Bot: Papier-Depots gestartet am {stand['tag']} (je {STARTKAPITAL:,.0f} Modell-Kapital)".replace(",", "."))
    if stand["regeln_pruefsumme"] != regeln_pruefsumme():
        raise RuntimeError("bot_festgelegt.json wurde veraendert – die eingefrorenen Regeln passen nicht mehr zum Tagebuch")
    start_i = k.index_von(stand["start"])
    i = k.index_von(stand["tag"]) + 1
    while i <= letzter:
        if korrekturen and not vollstaendig(stand, k, i, start_i, folge) and letzter - i < WARTE_TAGE:
            getan["wartet_auf_kurse"] = k.tag(i)
            protokoll(f"Bot: Kurse für {k.tag(i)} noch unvollständig – wird beim nächsten Lauf nachgeholt")
            break
        stand = {"tag": k.tag(i), "start": stand["start"], "erstellt": dt.datetime.now().isoformat(timespec="seconds"), "regeln_pruefsumme": stand["regeln_pruefsumme"],
                 "startkapital": STARTKAPITAL, "regeln": {r: tagesschritt(r, stand["regeln"][r], k, i, start_i, folge, korrekturen) for r in REGELN}}
        _schreibe(stand)
        getan["tage"].append(stand["tag"])
        i += 1
    if getan["tage"]:
        protokoll(f"Bot: {len(getan['tage'])} Handelstag(e) gebucht, bis {getan['tage'][-1]}")
    elif not getan["neu_gestartet"] and not getan["wartet_auf_kurse"]:
        protokoll(f"Bot: nichts zu buchen (Tagebuch reicht bis {stand['tag']})")
    return getan


def verlauf(k: Kurse, regel: str, start: str, bis: str | None = None, folge: list[str] | None = None, korrekturen: bool = True) -> list[dict]:
    """Dieselbe Maschine ohne Dateien (fuer Tests und die eingefrorene Rueckrechnung): Liste der Tagesstaende ab dem Starttag."""
    s_i = k.index_von(start)
    ende = k.index_von(bis) if bis else len(k.kal) - 1
    d = neues_depot() | {"tag": k.tag(s_i)}
    out = [d]
    for i in range(s_i + 1, ende + 1):
        d = tagesschritt(regel, d, k, i, s_i, folge, korrekturen) | {"tag": k.tag(i)}
        out.append(d)
    return out
