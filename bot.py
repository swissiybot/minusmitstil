"""Bot: regelbasiertes MUSTERDEPOT (Papier-Depot, kein echtes Geld) – Rechen-Kern und ehrliche Rueckrechnung.

Schritt 1 des Auftrags („Beweis zuerst“): die Regeln als Rechen-Kern, Rueckrechnung ohne Zukunftswissen, nackte Zahlen gegen
QQQ und SPY. Keine Oberflaeche, kein Tageslauf. Nur „Long + Cash-Schutz“ (kein Hedge, keine Leerverkaeufe, kein Hebel).

Daten (nur gelesen): Kursdatei daten/kurse.parquet (Yahoo, auto_adjust: um Splits UND Dividenden bereinigt – Renditen
enthalten Dividenden, alte Kurse sind rueckwirkend skaliert; alle Regeln hier nutzen nur Verhaeltnisse, die das nicht stoert),
FRED-Reihen, Nasdaq-100-Liste. Zusatzdaten (fehlende ETF-Kurse, weitere FRED-Reihen, Nasdaq-100-Historie) laedt bot_daten.py
in den Zusatz-Ordner. Ordner per Umgebungsvariable: BOT_DATEN (Kursdatei usw.), BOT_ZUSATZ, BOT_BERICHT.

=====================================================================================================================
FESTLEGUNGEN (alle VOR der ersten Rueckrechnung getroffen und danach nicht mehr veraendert)
=====================================================================================================================
Takt: Entscheidung zum Schluss des letzten Handelstags der Woche (Modus „woche“) bzw. des Monats (Modus „monat“),
Ausfuehrung zum Eroeffnungskurs des naechsten Handelstags, 0,10 % Kosten je Kauf und je Verkauf. Handelskalender = Tage, an
denen SPY einen Kurs hat. Wochenwerte (ATR, 10- und 40-Wochen-Schnitt, Ampel) stammen immer vom letzten ABGESCHLOSSENEN
Wochenschluss (im Monats-Modus also hoechstens vier Tage alt).

1. Marktregime – fuenf Signale, jedes ist „negativ“ oder nicht:
   (a) Trend:    QQQ ODER SPY schliesst unter seiner 40-Wochen-Linie.
   (b) Breite:   weniger als 50 % der Nasdaq-Aktien der Kursdatei (mit 200 Tagen Geschichte) stehen ueber ihrer 200-Tage-Linie.
   (c) Kredit:   Verhaeltnis HYG/TLT unter seinem 40-Wochen-Schnitt UND – sobald 40 Wochen Daten da sind – Hochzins-Aufschlag
                 BAMLH0A0HYM2 ueber seinem 40-Wochen-Schnitt. (FRED liefert den Aufschlag nur ab 28.11.2023; davor zaehlt
                 allein HYG/TLT.)
   (d) Zins:     10-jaehrige US-Rendite DGS10 in 28 Kalendertagen um mindestens 0,50 Prozentpunkte gestiegen.
   (e) Arbeit:   Sahm-Regel ausgeloest (3-Monats-Schnitt UNRATE mindestens 0,50 Punkte ueber dem Tief der 3-Monats-Schnitte
                 der 12 Monate davor) ODER 4-Wochen-Schnitt der Erstantraege ICSA mindestens 10 % ueber dem von vor 4 Wochen.
   Verzug (Veroeffentlichung): UNRATE Monat M ab M-01 + 45 Tage; ICSA (Woche bis Samstag) ab dem Freitag danach; DGS10 und
   Aufschlag ab dem Folgetag; Geldmarktzins TB3MS ab dem Folgemonat. Spaetere REVISIONEN der Reihen sind nicht herausgerechnet
   (wir haben nur den heutigen Stand). Fehlt ein Signal (Reihe noch zu kurz), zaehlt es als nicht negativ.
   EINE Regel fuer die Stufe = Zahl der negativen Signale (einfachste Zaehlung, kein Signal bevorzugt):
       0 -> Expansion 100 %   1 -> Uebergang 70 %   2 -> Stress 35 %   3 -> Kontraktion 15 %   4-5 -> Kontraktion 0 %
   Rest ist Cash zum Geldmarktzins (TB3MS).
   Wiedereinstieg: Solange die Stufe Stress oder Kontraktion ist (Quote <= 35 %), wird bei jeder Entscheidung geprueft, ob
   10-Wochen-Trend und Marktbreite gedreht haben (QQQ ueber seinem 10-Wochen-Schnitt UND Breite ueber ihrem 10-Wochen-Schnitt).
   Ja -> eine Stufe hoeher (33 % -> 66 % -> 100 %), nein -> zurueck auf Anfang. Quote = das Groessere aus Regime-Quote und
   Wiedereinstiegs-Stufe. (Lesart: frueher Wiedereinstieg in drei Schritten, bevor die traegen Signale gruen sind.)

2. Punktzahl 0-100 je Wert = 35 % Momentum + 20 % Ampel + 20 % Wahrscheinlichkeits-Vorteil + 10 % Qualitaet + 15 % Stimmung.
   Momentum: Mittel aus zwei Rangplaetzen (Prozentrang im Universum): (1) 12-1-Rendite (252 Handelstage, ohne die letzte
     Periode = 5 bzw. 21 Handelstage) geteilt durch die Schwankung der Tagesrenditen im selben Fenster, (2) relative Staerke
     = eigene 126-Tage-Rendite minus die des QQQ.
   Ampel: der Wochenwert der Ampel des Tools, unveraendert (analyse.ampel_rechnen auf analyse.wochen; ETFs mit
     Index-Vorgeschichte ueber analyse.verketten, Bitcoin mit btc_alt.verlaengern) – 0-100, hoch = historisch guenstig.
     Ohne Ampel (unter 5 Jahren Geschichte): 50.
   Vorteil: 400 Zufallspfade aus den EIGENEN vergangenen Renditen des Werts (Woche: letzte 156 Wochenrenditen, 13 Wochen
     voraus; Monat: letzte 60 Monatsrenditen, 6 Monate voraus; gezogen mit Zuruecklegen, Zufallszahlen fest aus dem Datum).
     Ziel = +2R, Stopp = -1R, R = 3 x Wochen-ATR in Prozent des Kurses. P = Anteil der Pfade, die das Ziel vor dem Stopp
     erreichen; Erwartungswert in R (Ziel +2, Stopp -1, sonst Endstand/R). Teilwert = Mittel der Prozentraenge von P und
     Erwartungswert. Zu wenig Geschichte (unter 52 Wochen- bzw. 24 Monatsrenditen): 50.
   Qualitaet und Stimmung: NICHT rueckrechenbar (SEC-Fakten lokal nur 2024-2026, GDELT-Vergangenheit fehlt). Beide stehen in
     der Rueckrechnung fuer jeden Wert fest auf 50. Das verschiebt alle Punktzahlen um dieselben 12,5 Punkte; weil nur die
     Rangfolge zaehlt (beste 8, Platz 20), aendert es kein einziges Geschaeft. Wirksam sind also 35:20:20.
   Teilnahme: Wert ist am Stichtag Mitglied des Universums, hat an dem Tag einen Kurs, 12-1-Momentum, Wochen-ATR und
     40-Wochen-Linie (also gut ein Jahr Geschichte).

3. Schutz- und Ausstiegsregeln
   ATR = Wilder-ATR ueber 14 WOCHEN. Stopp = 3 x ATR (Chandelier: hoechstes Hoch seit Kauf minus 3 x ATR, wird zu jedem
   Wochenschluss nachgezogen, nie gesenkt). R = Abstand Kaufkurs - Anfangsstopp.
   Kauf: nur aus Platz 1-8, nur wenn nicht gehalten, Kurs hoechstens 2,5 x ATR ueber dem 10-Wochen-Schnitt UND ueber der
     40-Wochen-Linie (sonst wuerde der Trend-Bruch sofort wieder verkaufen). Kein Nachkaufen bestehender Positionen.
   Groesse – ZWEI Lesarten, beide werden ausgewiesen (keine Auswahl nach Ergebnis):
     „risiko“ (zuerst festgelegt): Risiko je Position 1 % des Depots (uebliche 1-%-Regel): Gewicht = 1 % / (3 x ATR / Kurs).
     „quote“ (nach dem allerersten Probelauf ergaenzt, OFFEN GESAGT: die 1-%-Regel liess das Depot im Schnitt nur zu rund
        40 % investiert, obwohl die Ziel-Quote im Schnitt bei 70 % lag – das widerspricht der Vorgabe „Ziel-Aktienquote“):
        Zielportfolio sind die besten 8; die Ziel-Quote wird unter ihnen umgekehrt zur Schwankung (ATR / Kurs) aufgeteilt;
        ein Kaufkandidat bekommt seinen Anteil daran. Das ist die Hauptfassung, weil sie die Quote der Vorgabe anstrebt.
     Fuer beide: hoechstens 15 % je Einzelaktie (und fuer Bitcoin), hoechstens 35 % je Branche (ETFs: je Art laut Werteliste –
     Index, Branche, Thema, Faktor, Land, Region, Anleihen, Rohstoff; fuer ETFs keine 15-%-Grenze). Kleiner als 1 % wird nicht
     gekauft. Gekauft wird in Rangfolge, solange unter der Ziel-Quote Platz ist. Bestehende Positionen werden nicht
     nachgekauft und nur gekuerzt, wenn eine Grenze reisst.
   Verkauf (ganz): Platz schlechter als 20, Wochenschluss unter der 40-Wochen-Linie („Trend-Bruch“), Stopp, Zeit-Stopp, nicht
     mehr im Universum. Zeit-Stopp: genau bei der 4. Wochen- bzw. 3. Monats-Entscheidung nach dem Kauf, wenn der Kurs dann
     weniger als 1 % ueber dem Kaufkurs steht (einmalige Pruefung).
   Teilverkauf: 30 % der Position, einmal, bei +2R (als Limit: am Tag, an dem das Hoch das Ziel erreicht, zum Zielkurs bzw.
     zum hoeheren Eroeffnungskurs).
   Stopp innerhalb der Periode: an dem Tag, an dem das Tagestief den Stopp erreicht, zum Stopp-Kurs – eroeffnet der Tag schon
     darunter (Kursluecke), zum Eroeffnungskurs. Treffen Stopp und Ziel am selben Tag zu, gilt der Stopp (vorsichtig).
   Kuerzen: Liegt das Investierte um mehr als 5 Prozentpunkte ueber der Ziel-Quote, werden alle Positionen anteilig auf die
     Quote gekuerzt; ebenso ueber 15 % / 35 % hinausgewachsene Positionen bzw. Branchen. Anpassungen unter 0,5 % des Depots
     werden nicht ausgefuehrt.
   Depot-Bremse: Rueckgang des Depots gegen seinen Hoechststand der letzten 252 Handelstage. Ab -8 % halbe Positionsgroesse
     (halbes Gewicht), ab -12 % keine Neukaeufe, bis der Rueckgang wieder kleiner als 8 % ist („Erholung“). Das gleitende
     Jahresfenster verhindert, dass ein Depot in Cash fuer immer gesperrt bleibt.

4. Universen
   (i)   ETFs/Makro: alle ungehebelten ETFs der Werteliste mit US-Listing in Dollar (ohne IWDA.AS, VWRL.L, EXS1.DE, EXW1.DE,
         ISF.L: andere Waehrung, andere Handelstage), dazu der Rohstoff-Korb DBC und Bitcoin (BTC-USD). Keine Endlos-Futures
         (nicht kaufbar). Einmal MIT und einmal OHNE Bitcoin.
         Bitcoin handelt taeglich: Seine Kurse werden auf die US-Handelstage gelegt – Schluss und Eroeffnung des Handelstags
         (Mitternacht UTC), Hoch und Tief schliessen Wochenende und Feiertage davor ein. Ein Stopp, der am Wochenende
         gerissen und bis Montag wieder ueberschritten wird, zaehlt also (zum Stopp-Kurs); eroeffnet der Montag darunter, zum
         Montagskurs (vorsichtig).
   (ii)  Nasdaq-100: (a) die HEUTIGEN Mitglieder ueber die ganze Zeit (nach oben verzerrt: Gewinner von heute),
         (b) die Mitglieder zum jeweiligen Zeitpunkt laut Wikipedia-Aenderungsliste – soweit Kurse vorhanden sind.
   (iii) beides zusammen ((i) mit Bitcoin + (ii)), wieder in Fassung (a) und (b).

Vorab festgelegte EINE Bremsen-Variante (nur getrennt ausgewiesen, falls der Umschlag der Vorgabe ueber dem 5-Fachen des
Depots pro Jahr liegt): Wiederkauf-Sperre – ein per Stopp oder Zeit-Stopp verkaufter Wert darf erst nach 4 weiteren
Entscheidungen (Woche) bzw. 1 weiteren (Monat) wieder gekauft werden. Mehr Varianten gibt es nicht.

Aufruf:  python bot.py rueckrechnung     alle Fassungen, Tabellen als Text und JSON in den Berichts-Ordner
         python bot.py pruefung          die vier Plausibilitaetspruefungen
         python bot.py tageslauf [Ordner]   Papier-Depot (drei eingefrorene Regeln aus bot_festgelegt.json) um die noch nicht
                                         gebuchten abgeschlossenen Handelstage fortschreiben; mit Ordner zusaetzlich die Dateien
                                         fuer die Seite schreiben. Im grossen Lauf ruft export.py das auf (bot_export.schreiben).

Dieses Programm ist der Rechen-Kern der ERSTEN Fassung (Schritt 1, Regeln mit Stopps) und die gemeinsame Grundlage (Kurse,
Regime-Signale, Kennzahlen). Das Papier-Depot im Vorwaerts-Betrieb steht in bot_depot.py, seine Dateien in bot_export.py.
"""
import json
import math
import os
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

import einstellungen as E

DATEN = Path(os.environ.get("BOT_DATEN", E.DATEN))
ZUSATZ = Path(os.environ.get("BOT_ZUSATZ", E.DATEN / "bot"))
BERICHT = Path(os.environ.get("BOT_BERICHT", ZUSATZ / "bericht"))

# ----------------------------------------------------------------- feste Zahlen (siehe Kopf)
START_KAPITAL = 100_000.0
KOSTEN = 0.001
ATR_LAENGE, STOPP_ATR, EINSTIEG_MAX_ATR = 14, 3.0, 2.5
KAUF_RANG, HALTE_RANG = 8, 20
MAX_EINZEL, MAX_BRANCHE = 0.15, 0.35
RISIKO, MIN_POSITION, MIN_ORDER = 0.01, 0.01, 0.005
TEIL_R, TEIL_ANTEIL = 2.0, 0.30
ZEIT_STOPP = {"woche": 4, "monat": 3}
ZEIT_FORTSCHRITT = 0.01
BREMSE_HALB, BREMSE_STOPP, BREMSE_FENSTER = -0.08, -0.12, 252
QUOTE = {0: 1.0, 1: 0.70, 2: 0.35, 3: 0.15, 4: 0.0, 5: 0.0}
STUFEN = (0.0, 0.33, 0.66, 1.0)
QUOTE_BAND = 0.05
GEWICHT = {"momentum": 0.35, "ampel": 0.20, "vorteil": 0.20, "qualitaet": 0.10, "stimmung": 0.15}
NEUTRAL = 50.0
MOM_TAGE, RS_TAGE = 252, 126
MOM_AUS = {"woche": 5, "monat": 21}
BOOT_PFADE = 400
BOOT = {"woche": (156, 52, 13), "monat": (60, 24, 6)}      # Fenster, Mindestzahl Renditen, Horizont in Perioden
BREITE_GRENZE, ZINS_SCHOCK, SAHM_GRENZE, ICSA_GRENZE = 50.0, 0.50, 0.50, 0.10
SPERRE_VARIANTE = {"woche": 4, "monat": 1}
UMSCHLAG_GRENZE = 5.0
KALENDER_AB = "2000-01-03"
FREMD_LISTING = (".AS", ".L", ".DE", ".PA", ".MI", ".MC")

SIC_GROB = {"Technologie": ("357", "367", "737", "366", "355", "382"), "Gesundheit": ("283", "384", "80", "385", "873"),
            "Telekommunikation": ("48",), "Versorger": ("49",), "Basiskonsum": ("20", "21", "54", "514"), "Energie": ("13", "29"),
            "Finanzen": ("60", "61", "62", "63", "64", "67"), "Immobilien": ("65",), "Grundstoffe": ("10", "12", "14", "28", "33"),
            "Zyklischer Konsum": ("52", "53", "55", "56", "57", "58", "59", "70", "78", "79", "371", "23", "25", "31", "39", "72", "75"),
            "Industrie": ("",)}


# ================================================================= Daten lesen
def fred(reihe: str) -> pd.Series | None:
    for ordner in (ZUSATZ / "fred", DATEN / "fred"):
        f = ordner / f"{reihe}.csv"
        if f.exists():
            df = pd.read_csv(f)
            s = pd.to_numeric(df.iloc[:, 1], errors="coerce")
            s.index = pd.to_datetime(df.iloc[:, 0])
            return s.dropna()
    return None


def _kurse(symbole: list[str]) -> dict[str, pd.DataFrame]:
    spalten = ["Open", "High", "Low", "Close", "Volume"]
    teile = [pq.read_table(DATEN / "kurse.parquet", filters=[("s", "in", symbole)]).to_pandas()]
    z = ZUSATZ / "kurse_zusatz.parquet"
    if z.exists():
        x = pd.read_parquet(z)
        teile.append(x[x["s"].isin(symbole)])
    out = {}
    for t in teile:
        for s, teil in t.groupby("s", sort=False, observed=True):
            if str(s) not in out:
                out[str(s)] = teil.set_index("datum")[spalten].astype("float64").sort_index()
    for d in out.values():
        d.index = pd.DatetimeIndex(d.index).as_unit("ns")
    return out


def _branche_sic() -> dict[str, str]:
    """Grobe Branche fuer fruehere Mitglieder ohne Eintrag in der heutigen Liste: SEC-Branchencode -> ICB-aehnliche Gruppe."""
    try:
        ct = json.loads((DATEN / "sec" / "company_tickers.json").read_text())
        st = json.loads((DATEN / "sec" / "stammdaten.json").read_text())
    except Exception:
        return {}
    out = {}
    for z in ct.values():
        sic = str((st.get(str(z["cik_str"])) or {}).get("sic") or "")
        if not sic:
            continue
        treffer = [(len(p), b) for b, liste in SIC_GROB.items() for p in liste if p and sic.startswith(p)]
        out[z["ticker"].replace(".", "-")] = max(treffer)[1] if treffer else "Industrie"
    return out


def auf_kalender(d: pd.DataFrame, kal: pd.DatetimeIndex) -> pd.DataFrame:
    """Taeglich gehandelte Werte (Bitcoin) auf die Handelstage legen: Eroeffnung und Schluss des Handelstags selbst,
    Hoch/Tief einschliesslich der handelsfreien Tage davor. Tage nach dem letzten Handelstag entfallen."""
    pos = kal.searchsorted(d.index, side="left")
    ok = pos < len(kal)
    d, ziel = d[ok], kal[pos[ok]]
    g = d.groupby(ziel)
    out = pd.DataFrame({"Open": g["Open"].last(), "High": g["High"].max(), "Low": g["Low"].min(), "Close": g["Close"].last(),
                        "Volume": g["Volume"].sum()})
    genau = d.index.isin(kal)                                    # Eroeffnung/Schluss nur vom Handelstag selbst
    return out[out.index.isin(d.index[genau])]


def rohdaten(kalender_ab: str = KALENDER_AB, breite_ab: str = "2004-06-01", bis: str | None = None, zusatz: dict | None = None) -> dict:
    """Liest alles einmal ein. Nichts hiervon haengt vom Stichtag ab; Markt(roh, bis=...) schneidet ab.
    Fuer die Forschungsrunde (bot_forschung.py): kalender_ab/breite_ab = frueherer Beginn, zusatz = weitere Werte
    {Kuerzel: {name, branche, art, etf}}, bis = ALLES schon beim Einlesen abschneiden (Lernzeit: spaetere Daten kommen gar
    nicht in den Speicher). Ohne Angaben bleibt alles wie in Schritt 1."""
    uni = pd.read_csv(DATEN / "universum.csv").fillna("")
    n100 = json.loads((DATEN / "nasdaq100.json").read_text())["mitglieder"]
    f = ZUSATZ / "nasdaq100_historie.csv"
    hist = pd.read_csv(f).fillna("") if f.exists() else None
    etfs = [e for e in E.ETFS if not e.get("hebel") and not e.get("bot_aus") and e.get("branche") != E.HEBEL_BRANCHE and not e["etf"].endswith(FREMD_LISTING)]
    info = {e["etf"]: {"name": e["name"], "branche": e.get("branche", "Index"), "art": "etf", "etf": e} for e in etfs}
    for r in E.ROHSTOFFE:
        if r["art"] == "etf":
            info[r["symbol"]] = {"name": r["name"], "branche": "Rohstoff", "art": "etf", "etf": None}
    btc = E.BITCOIN["symbol"]
    info[btc] = {"name": "Bitcoin", "branche": "Krypto", "art": "krypto", "etf": None}
    etf_liste = [s for s in info if s != btc]
    sic = _branche_sic()
    for m in n100:
        info[m["symbol"]] = {"name": m["name"], "branche": m["branche"], "art": "aktie", "etf": None}
    if hist is not None:
        for s, name in zip(hist["kurs"], hist["name"]):
            if s and s not in info:
                info[s] = {"name": name, "branche": sic.get(s) or f"ohne Angabe ({s})", "art": "aktie", "etf": None}
    info.update(zusatz or {})
    vorlauf = [x for e in etfs for x in (e.get("index"), e.get("index_tr"), e.get("vorlauf_etf")) if x]
    kurse = _kurse(list(dict.fromkeys(list(info) + vorlauf + ["SPY", "QQQ", "HYG", "TLT"])))
    grenze = pd.Timestamp(bis) if bis else None
    if grenze is not None:
        kurse = {s: d[d.index <= grenze] for s, d in kurse.items()}
        kurse = {s: d for s, d in kurse.items() if len(d)}
    kal = kurse["SPY"].index[kurse["SPY"].index >= kalender_ab]
    btc_voll = None
    if btc in kurse:
        import btc_alt
        btc_alt.BS_DATEI, btc_alt.CM_DATEI = DATEN / "btc_alt" / "bitstamp.csv", DATEN / "btc_alt" / "coinmetrics.csv"
        btc_voll = btc_alt.verlaengern(kurse[btc], [])[0]          # Vorgeschichte nur fuer die Ampel, wie im Tool
        btc_voll = btc_voll[btc_voll["Close"] > 0]
    # Marktbreite: Schlusskurse aller Nasdaq-Aktien der Kursdatei
    nasdaq = set(uni.loc[uni["gruppe"] == "Nasdaq", "symbol"])
    t = pq.read_table(DATEN / "kurse.parquet", columns=["s", "datum", "Close"], filters=[("datum", ">=", pd.Timestamp(breite_ab))]).to_pandas()
    t = t[t["s"].isin(nasdaq)]
    if grenze is not None:
        t = t[t["datum"] <= grenze]
        btc_voll = None if btc_voll is None else btc_voll[btc_voll.index <= grenze]
    breit = t.pivot(index="datum", columns="s", values="Close")
    breit.index = pd.DatetimeIndex(breit.index).as_unit("ns")
    return {"kurse": kurse, "info": info, "etf_liste": etf_liste, "btc": btc, "btc_voll": btc_voll, "n100": [m["symbol"] for m in n100],
            "hist": hist, "kal": kal, "breit": breit,
            "fred": {r: (s if s is None or grenze is None else s[s.index <= grenze])
                     for r, s in ((r, fred(r)) for r in ("TB3MS", "UNRATE", "ICSA", "DGS10", "BAMLH0A0HYM2", "DFF"))}}


# ================================================================= Markt: alle Kennzahlen, nur mit Wissen bis zum Tag
def _rang(x: np.ndarray) -> np.ndarray:
    """Prozentrang (0-1] unter den gueltigen Werten, NaN bleibt NaN."""
    return pd.Series(x).rank(pct=True).values


class Markt:
    """Kennzahlen je Handelstag. bis=Stichtag: alle Kursdaten und Reihen danach werden VOR der Rechnung weggeschnitten
    (Test auf Zukunftswissen). Der Handelskalender (welche Tage Woche/Monat beenden) gilt als bekannt – Feiertage stehen fest."""

    def __init__(self, roh: dict, bis=None):
        import analyse
        import kurse as kurse_modul
        self.roh, self.info = roh, roh["info"]
        voll = roh["kal"]
        bis = pd.Timestamp(bis) if bis is not None else voll[-1]
        self.kal = kal = voll[voll <= bis]
        n = len(kal)
        woche = voll.to_period("W-FRI")
        we_voll = np.r_[woche[:-1] != woche[1:], voll[-1].weekday() == 4]
        me_voll = np.r_[voll.month[:-1] != voll.month[1:], False]
        self.ist_we, self.ist_me = we_voll[:n], me_voll[:n]
        we_tage = kal[self.ist_we]
        k = {s: (d[d.index <= bis] if s != roh["btc"] else auf_kalender(d[d.index <= bis], kal)) for s, d in roh["kurse"].items()}
        self.sym = [s for s in self.info if s in k and len(k[s])]
        self.spalte = {s: j for j, s in enumerate(self.sym)}
        feld = lambda f: pd.DataFrame({s: k[s][f] for s in self.sym}).reindex(kal)
        self.O, self.H, self.L, self.C = feld("Open"), feld("High"), feld("Low"), feld("Close")
        self.CF = self.C.ffill()
        # Wochenkerzen (nur abgeschlossene Wochen), Index = letzter Handelstag der Woche
        pos = np.searchsorted(we_tage.values, kal.values, side="left")
        ganz = pos < len(we_tage)                                  # Tage einer noch nicht beendeten Woche bleiben draussen
        wc = self.C[ganz].groupby(pos[ganz]).last()
        wh, wl = self.H[ganz].groupby(pos[ganz]).max(), self.L[ganz].groupby(pos[ganz]).min()
        for w in (wc, wh, wl):
            w.index = we_tage[w.index]
        vor = wc.shift(1)
        tr = np.fmax((wh - wl).values, np.fmax((wh - vor).abs().values, (wl - vor).abs().values))
        atr = pd.DataFrame(tr, index=wc.index, columns=wc.columns).ewm(alpha=1 / ATR_LAENGE, adjust=False, min_periods=ATR_LAENGE).mean()
        self.wc = wc
        self.wr = wc.pct_change(fill_method=None)
        tag = lambda w: w.reindex(kal).ffill()
        self.ATR, self.S10, self.S40 = tag(atr), tag(wc.rolling(10).mean()), tag(wc.rolling(40).mean())
        # Momentum und relative Staerke (Tagesdaten)
        cf5 = self.C.ffill(limit=5)
        lr = np.log(cf5).diff()
        self.MOM, self.VOL = {}, {}
        for modus, aus in MOM_AUS.items():
            self.MOM[modus] = cf5.shift(aus) / cf5.shift(MOM_TAGE) - 1
            self.VOL[modus] = lr.rolling(MOM_TAGE - aus, min_periods=(MOM_TAGE - aus) * 3 // 4).std().shift(aus) * math.sqrt(252)
        r126 = cf5 / cf5.shift(RS_TAGE) - 1
        self.RS = r126.sub(r126["QQQ"], axis=0)
        self.MOM_ROH = cf5.shift(21) / cf5.shift(MOM_TAGE) - 1        # fuer die Kontrolle „nur Momentum“
        # Ampel des Tools je Woche (unveraenderte Funktionen aus analyse.py)
        alt_speicher = kurse_modul._SPEICHER
        kurse_modul._SPEICHER = {s: d[d.index <= bis] for s, d in roh["kurse"].items()}
        amp = {}
        try:
            for s in self.sym:
                inf = self.info[s]
                if inf["etf"] is not None:
                    reihe = analyse.verketten(inf["etf"])[0]
                elif s == roh["btc"]:
                    reihe = auf_kalender(roh["btc_voll"][roh["btc_voll"].index <= bis], kal)
                else:
                    reihe = k[s]
                reihe = reihe[reihe["Close"] > 0]
                w = analyse.wochen(reihe)
                if len(w) < 156:
                    continue
                score = analyse.ampel_rechnen(w["Close"].values.astype(float), False)[1]
                amp[s] = pd.Series(score, index=w.index)
        finally:
            kurse_modul._SPEICHER = alt_speicher
        freitag = we_tage + pd.to_timedelta(4 - we_tage.day_of_week, unit="D")
        a = pd.DataFrame(amp).reindex(freitag)
        a.index = we_tage
        self.AMP = tag(a.reindex(columns=self.sym))
        self._signale()
        self._vorteil, self._tabelle, self._quote = {}, {}, {}
        self._np = {f: getattr(self, f).values for f in ("O", "H", "L", "C", "CF", "ATR", "S10", "S40", "AMP")}

    # ----------------------------------------------------------------- Regime
    def _signale(self):
        kal, roh = self.kal, self.roh
        bis = kal[-1]
        we_tage = kal[self.ist_we]
        tag = lambda w: w.reindex(kal).ffill()
        wo = lambda s: s.reindex(we_tage)
        sig = pd.DataFrame(index=kal)
        # (a) Trend
        ueber = (self.C[["QQQ", "SPY"]] > self.S40[["QQQ", "SPY"]])
        sig["a"] = np.where(self.S40[["QQQ", "SPY"]].notna().all(axis=1), ~ueber.all(axis=1), np.nan)
        # (b) Breite
        b = roh["breit"]
        b = b[b.index <= bis].reindex(kal[kal >= b.index[0]])
        sma = b.rolling(200, min_periods=200).mean()
        gueltig = (sma.notna() & b.notna()).sum(axis=1)
        breite = ((b > sma).sum(axis=1) / gueltig.where(gueltig >= 200) * 100).reindex(kal)
        self.breite = breite
        sig["b"] = np.where(breite.notna(), breite < BREITE_GRENZE, np.nan)
        # (c) Kredit
        if "HYG" in roh["kurse"] and "TLT" in roh["kurse"]:
            v = (roh["kurse"]["HYG"]["Close"] / roh["kurse"]["TLT"]["Close"]).dropna()
            v = v[v.index <= bis].reindex(kal)
            v40 = tag(wo(v).rolling(40).mean())
            c1 = pd.Series(np.where(v40.notna() & v.notna(), v < v40, np.nan), index=kal)
        else:
            c1 = pd.Series(np.nan, index=kal)
        sp = roh["fred"].get("BAMLH0A0HYM2")
        c2 = pd.Series(np.nan, index=kal)
        if sp is not None:
            sp = sp.copy()
            sp.index = sp.index + pd.Timedelta(days=1)
            spd = sp[sp.index <= bis].reindex(kal, method="ffill")
            sp40 = tag(wo(spd).rolling(40).mean())
            c2 = pd.Series(np.where(sp40.notna(), spd > sp40, np.nan), index=kal)
        self.kredit_teile = pd.DataFrame({"hyg_tlt": c1, "aufschlag": c2})
        sig["c"] = np.where(c1.isna(), np.nan, (c1 == 1) & ((c2 == 1) | c2.isna()))
        # (d) Zins-Schock
        z = roh["fred"].get("DGS10")
        if z is not None:
            z = z.copy()
            z.index = z.index + pd.Timedelta(days=1)
            z = z[z.index <= bis]
            zt = z.reindex(pd.date_range(z.index[0], bis), method="ffill")
            anstieg = (zt - zt.shift(28)).reindex(kal)
            sig["d"] = np.where(anstieg.notna(), anstieg >= ZINS_SCHOCK, np.nan)
        else:
            sig["d"] = np.nan
        # (e) Arbeitsmarkt
        e1 = e2 = pd.Series(np.nan, index=kal)
        u = roh["fred"].get("UNRATE")
        if u is not None:
            u3 = u.rolling(3).mean()
            sahm = u3 - u3.shift(1).rolling(12).min()
            sahm.index = sahm.index + pd.Timedelta(days=45)
            e1 = sahm[sahm.index <= bis].reindex(kal, method="ffill")
            e1 = pd.Series(np.where(e1.notna(), e1 >= SAHM_GRENZE, np.nan), index=kal)
        ic = roh["fred"].get("ICSA")
        if ic is not None:
            m4 = ic.rolling(4).mean()
            tr = m4 / m4.shift(4) - 1
            tr.index = tr.index + pd.Timedelta(days=6)
            e2 = tr[tr.index <= bis].reindex(kal, method="ffill")
            e2 = pd.Series(np.where(e2.notna(), e2 >= ICSA_GRENZE, np.nan), index=kal)
        self.arbeit_teile = pd.DataFrame({"sahm": e1, "antraege": e2})
        sig["e"] = np.where(e1.isna() & e2.isna(), np.nan, (e1 == 1) | (e2 == 1))
        sig = sig.astype(float)
        sig["n_neg"] = sig[list("abcde")].fillna(0).sum(axis=1).astype(int)
        sig["q_regime"] = sig["n_neg"].map(QUOTE)
        b10 = tag(wo(breite).rolling(10).mean())
        sig["dreh"] = ((self.C["QQQ"] > self.S10["QQQ"]) & (breite > b10)).astype(float)
        self.sig = sig
        # Geldmarktzins (% p.a.), ab dem Folgemonat bekannt
        zm = roh["fred"].get("TB3MS")
        if zm is not None:
            zm = zm.copy()
            zm.index = zm.index + pd.DateOffset(months=1)
            self.zins = zm[zm.index <= bis].reindex(kal, method="ffill").fillna(0.0).values
        else:
            self.zins = np.zeros(len(kal))

    def tage(self, modus: str) -> np.ndarray:
        return self.ist_we if modus == "woche" else self.ist_me

    def quote(self, modus: str) -> np.ndarray:
        """Ziel-Quote je Handelstag (gueltig an Entscheidungstagen), mit Wiedereinstieg in drei Stufen."""
        if modus not in self._quote:
            q = np.full(len(self.kal), np.nan)
            stufe = 0
            qr, dreh, ent = self.sig["q_regime"].values, self.sig["dreh"].values, self.tage(modus)
            for i in np.flatnonzero(ent):
                if qr[i] <= 0.35:
                    stufe = min(stufe + 1, 3) if dreh[i] == 1 else 0
                    q[i] = max(qr[i], STUFEN[stufe])
                else:
                    stufe = 0
                    q[i] = qr[i]
            self._quote[modus] = q
        return self._quote[modus]

    # ----------------------------------------------------------------- Wahrscheinlichkeits-Vorteil
    def vorteil(self, modus: str, i: int):
        """P(Ziel vor Stopp) und Erwartungswert in R je Wert am Entscheidungstag i – nur aus Renditen bis zu diesem Tag."""
        cache = self._vorteil.setdefault(modus, {})
        if i in cache:
            return cache[i]
        fenster, mindest, horizont = BOOT[modus]
        tag = self.kal[i]
        if modus == "woche":
            ret = self.wr[self.wr.index <= tag].iloc[-fenster:].values
        else:
            me = self._np["CF"][np.flatnonzero(self.ist_me[:i + 1])][-(fenster + 1):]
            ret = me[1:] / me[:-1] - 1 if len(me) > 1 else np.empty((0, len(self.sym)))
        r = STOPP_ATR * self._np["ATR"][i] / self._np["CF"][i]
        A = len(self.sym)
        P, EV = np.full(A, np.nan), np.full(A, np.nan)
        gut = ~np.isnan(ret)
        anz = gut.sum(axis=0)
        ok = np.flatnonzero((anz >= mindest) & np.isfinite(r) & (r > 0))
        if len(ok):
            V = np.zeros((len(ok), ret.shape[0]))
            for a, j in enumerate(ok):
                V[a, :anz[j]] = ret[gut[:, j], j]
            u = np.random.default_rng(int(tag.strftime("%Y%m%d"))).random((BOOT_PFADE, horizont))
            idx = (u[None, :, :] * anz[ok][:, None, None]).astype(np.int64)
            cum = np.cumprod(1 + V[np.arange(len(ok))[:, None, None], idx], axis=2) - 1
            R = r[ok][:, None, None]
            oben, unten = cum >= TEIL_R * R, cum <= -R
            fo = np.where(oben.any(axis=2), oben.argmax(axis=2), horizont)
            fu = np.where(unten.any(axis=2), unten.argmax(axis=2), horizont)
            ziel, stopp = fo < fu, fu < fo
            erg = np.where(ziel, TEIL_R, np.where(stopp, -1.0, cum[:, :, -1] / r[ok][:, None]))
            P[ok], EV[ok] = ziel.mean(axis=1), erg.mean(axis=1)
        cache[i] = (P, EV)
        return cache[i]

    # ----------------------------------------------------------------- Universen und Punktzahl
    def mitglieder(self, universum: str, i: int) -> list[str]:
        roh = self.roh
        teile = universum.split("+")
        out = []
        for t in teile:
            if t == "etf":
                out += roh["etf_liste"]
            elif t == "btc":
                out.append(roh["btc"])
            elif t == "n100":
                out += roh["n100"]
            elif t == "n100pit":
                h = roh["hist"]
                tag = self.kal[i].strftime("%Y-%m-%d")
                out += [s for s in h.loc[(h["von"] <= tag) & (h["bis"] > tag), "kurs"] if s]
            else:
                raise ValueError(t)
        return [s for s in dict.fromkeys(out) if s in self.spalte]

    def tabelle(self, universum: str, modus: str, i: int) -> pd.DataFrame:
        """Punktzahl und Rang aller teilnehmenden Werte am Entscheidungstag i (Index = Kuerzel, nach Rang sortiert)."""
        cache = self._tabelle.setdefault((universum, modus), {})
        if i in cache:
            return cache[i]
        sym = self.mitglieder(universum, i)
        j = np.array([self.spalte[s] for s in sym], dtype=int)
        N = self._np
        mom = self.MOM[modus].values[i, j] / self.VOL[modus].values[i, j]
        rs = self.RS.values[i, j]
        da = np.isfinite(mom) & np.isfinite(rs) & np.isfinite(N["ATR"][i, j]) & np.isfinite(N["S40"][i, j]) & np.isfinite(N["C"][i, j])
        sym, j, mom, rs = [s for s, d in zip(sym, da) if d], j[da], mom[da], rs[da]
        if not len(sym):
            cache[i] = pd.DataFrame(columns=["score", "rang", "momentum", "ampel", "vorteil"])
            return cache[i]
        P, EV = self.vorteil(modus, i)
        t = pd.DataFrame(index=sym)
        t["momentum"] = (_rang(mom) + _rang(rs)) / 2 * 100
        t["ampel"] = np.where(np.isnan(N["AMP"][i, j]), NEUTRAL, N["AMP"][i, j])
        v = (_rang(P[j]) + _rang(EV[j])) / 2 * 100
        t["vorteil"] = np.where(np.isnan(v), NEUTRAL, v)
        t["score"] = (GEWICHT["momentum"] * t["momentum"] + GEWICHT["ampel"] * t["ampel"] + GEWICHT["vorteil"] * t["vorteil"]
                      + (GEWICHT["qualitaet"] + GEWICHT["stimmung"]) * NEUTRAL)
        t["kuerzel"] = t.index
        t = t.sort_values(["score", "kuerzel"], ascending=[False, True]).drop(columns="kuerzel")
        t["rang"] = np.arange(1, len(t) + 1)
        cache[i] = t
        return t


# ================================================================= Musterdepot: Simulation Tag fuer Tag
def simuliere(m: Markt, universum: str, modus: str, start: str, ende: str | None = None, kosten: float = KOSTEN,
              sperre: int = 0, protokoll: bool = False, groesse: str = "quote") -> dict:
    """Rueckrechnung der Bot-Regeln. start = Tag, an dessen Schluss das Depot mit Bargeld beginnt.
    sperre > 0: Bremsen-Variante (Wiederkauf-Sperre in Entscheidungen nach Stopp/Zeit-Stopp)."""
    kal, N = m.kal, m._np
    O, H, L, C, CF, ATR, S10, S40 = (N[f] for f in ("O", "H", "L", "C", "CF", "ATR", "S10", "S40"))
    i0 = int(kal.searchsorted(pd.Timestamp(start)))
    i1 = len(kal) - 1 if ende is None else int(kal.searchsorted(pd.Timestamp(ende), side="right")) - 1
    ent, we, quote = m.tage(modus), m.ist_we, m.quote(modus)
    tagnr = kal.values.astype("datetime64[D]").astype(int)
    einzel = {s: m.info[s]["art"] != "etf" for s in m.sym}
    branche = {s: m.info[s]["branche"] for s in m.sym}
    bar = START_KAPITAL
    pos: dict[str, dict] = {}
    kauf_offen, verkauf_offen = [], []
    eq = np.full(len(kal), np.nan)
    inv = np.zeros(len(kal))
    trades, log = [], []
    st = {"kosten": 0.0, "umsatz": 0.0, "kaeufe": 0, "verkaeufe": 0, "gesperrt": 0, "halb": 0, "entscheidungen": 0}
    gruende: dict[str, int] = {}
    gesperrt = False
    gesperrt_bis: dict[str, int] = {}
    n_ent = 0

    def verkaufe(s, menge, kurs, i, grund):
        nonlocal bar
        p = pos[s]
        menge = min(menge, p["q"])
        erloes = menge * kurs * (1 - kosten)
        bar += erloes
        st["kosten"] += menge * kurs * kosten; st["umsatz"] += menge * kurs; st["verkaeufe"] += 1
        p["real"] += erloes - menge * p["ein"]
        p["q"] -= menge
        gruende[grund] = gruende.get(grund, 0) + 1
        if protokoll:
            log.append((kal[i].strftime("%Y-%m-%d"), s, "Verkauf", grund, round(kurs, 4), round(menge, 4)))
        if p["q"] <= 1e-9:
            trades.append({"s": s, "kauf": kal[p["i"]].strftime("%Y-%m-%d"), "verkauf": kal[i].strftime("%Y-%m-%d"),
                           "kaufkurs": p["kurs"], "letzter_kurs": kurs, "ergebnis": p["real"], "einsatz": p["einsatz"],
                           "prozent": p["real"] / p["einsatz"] * 100, "grund": grund, "tage": int(tagnr[i] - tagnr[p["i"]])})
            del pos[s]
            if sperre and grund in ("Stopp", "Zeit-Stopp"):
                gesperrt_bis[s] = n_ent + sperre

    for i in range(i0, i1 + 1):
        if i > i0:
            bar += bar * m.zins[i - 1] / 100 * (tagnr[i] - tagnr[i - 1]) / 365
        # 1) Auftraege der letzten Entscheidung: zum Eroeffnungskurs, erst Verkaeufe, dann Kaeufe
        if verkauf_offen:
            rest = []
            for s, menge, grund in verkauf_offen:
                if s not in pos:
                    continue
                o = O[i, m.spalte[s]]
                if np.isnan(o):
                    rest.append((s, menge, grund))        # heute kein Handel in diesem Wert: naechster Tag
                    continue
                verkaufe(s, pos[s]["q"] if menge is None else menge, o, i, grund)
            verkauf_offen = rest
        if kauf_offen:
            wert_jetzt = bar + sum(p["q"] * CF[i, m.spalte[s]] for s, p in pos.items())
            for s, menge, atr in kauf_offen:
                o = O[i, m.spalte[s]]
                if np.isnan(o) or s in pos:
                    continue                               # kein Kurs: Kauf verfaellt
                menge = min(menge, bar / (o * (1 + kosten)))
                if menge * o < MIN_ORDER * wert_jetzt:
                    continue
                bar -= menge * o * (1 + kosten)
                st["kosten"] += menge * o * kosten; st["umsatz"] += menge * o; st["kaeufe"] += 1
                r = STOPP_ATR * atr
                pos[s] = {"q": menge, "ein": o * (1 + kosten), "kurs": o, "i": i, "stopp": o - r, "hoch": o, "r": r,
                          "ziel": o + TEIL_R * r, "teil": False, "n": 0, "real": 0.0, "einsatz": menge * o * (1 + kosten)}
                if protokoll:
                    log.append((kal[i].strftime("%Y-%m-%d"), s, "Kauf", f"Stopp {o - r:.4f}, Ziel {o + TEIL_R * r:.4f}", round(o, 4), round(menge, 4)))
            kauf_offen = []
        # 2) Stopp und Teilverkauf innerhalb des Tages
        for s in list(pos):
            p, j = pos[s], m.spalte[s]
            lo, hi, o = L[i, j], H[i, j], O[i, j]
            if np.isnan(lo):
                continue
            if lo <= p["stopp"]:
                verkaufe(s, p["q"], min(p["stopp"], o), i, "Stopp")
                continue
            if not p["teil"] and hi >= p["ziel"]:
                p["teil"] = True
                verkaufe(s, p["q"] * TEIL_ANTEIL, max(p["ziel"], o), i, "Teilverkauf +2R")
            p["hoch"] = max(p["hoch"], hi)
        # 3) Bewertung zum Schluss
        werte = {s: p["q"] * CF[i, m.spalte[s]] for s, p in pos.items()}
        investiert = sum(werte.values())
        eq[i] = bar + investiert
        inv[i] = investiert / eq[i]
        # 4) Stopp nachziehen (jeder Wochenschluss)
        if we[i]:
            for s, p in pos.items():
                a = ATR[i, m.spalte[s]]
                if not np.isnan(a):
                    p["stopp"] = max(p["stopp"], p["hoch"] - STOPP_ATR * a)
        # 5) Entscheidung
        if not ent[i] or i == i1:
            continue
        n_ent += 1
        st["entscheidungen"] += 1
        e = eq[i]
        hoch = np.nanmax(eq[max(i0, i - BREMSE_FENSTER + 1):i + 1])
        rueck = e / hoch - 1
        if rueck <= BREMSE_STOPP:
            gesperrt = True
        elif rueck > BREMSE_HALB:
            gesperrt = False
        halb = rueck <= BREMSE_HALB
        st["gesperrt"] += gesperrt; st["halb"] += (halb and not gesperrt)
        q = quote[i]
        t = m.tabelle(universum, modus, i)
        rang = t["rang"].to_dict()
        raus = {}
        for s, p in pos.items():
            j = m.spalte[s]
            p["n"] += 1
            c = C[i, j]
            if np.isnan(c) and np.isnan(C[max(i - 5, 0):i + 1, j]).all():
                raus[s] = "Kursende"
            elif s not in rang:
                raus[s] = "nicht mehr im Universum"
            elif rang[s] > HALTE_RANG:
                raus[s] = "Rang"
            elif CF[i, j] < S40[i, j]:
                raus[s] = "Trend-Bruch"
            elif p["n"] == ZEIT_STOPP[modus] and CF[i, j] / p["kurs"] - 1 < ZEIT_FORTSCHRITT:
                raus[s] = "Zeit-Stopp"
        for s, grund in raus.items():
            if grund == "Kursende":
                verkaufe(s, pos[s]["q"], CF[i, m.spalte[s]], i, grund)       # kein Handel mehr: zum letzten Kurs ausbuchen
            else:
                verkauf_offen.append((s, None, grund))
        ziel = {s: w for s, w in werte.items() if s not in raus}
        grund_k = {}
        for s in ziel:
            if einzel[s] and ziel[s] > MAX_EINZEL * e:
                ziel[s], grund_k[s] = MAX_EINZEL * e, "Kuerzung 15 %"
        bsum: dict[str, float] = {}
        for s, w in ziel.items():
            bsum[branche[s]] = bsum.get(branche[s], 0.0) + w
        for b, w in bsum.items():
            if w > MAX_BRANCHE * e:
                for s in ziel:
                    if branche[s] == b:
                        ziel[s] *= MAX_BRANCHE * e / w
                        grund_k[s] = "Kuerzung Branche"
                bsum[b] = MAX_BRANCHE * e
        gesamt = sum(ziel.values())
        if gesamt > (q + QUOTE_BAND) * e:
            f = q * e / gesamt
            for s in ziel:
                ziel[s] *= f
                grund_k[s] = "Kuerzung Quote"
            bsum = {b: w * f for b, w in bsum.items()}
            gesamt = q * e
        for s, w in ziel.items():
            weniger = werte[s] - w
            if w <= 1e-9:
                verkauf_offen.append((s, None, "Quote 0"))
            elif weniger > MIN_ORDER * e:
                verkauf_offen.append((s, weniger / CF[i, m.spalte[s]], grund_k[s]))
        raum = q * e - gesamt
        if not gesperrt and raum > MIN_POSITION * e:
            faktor = 0.5 if halb else 1.0
            beste = [m.spalte[s] for s in t.index[:KAUF_RANG]]
            kehr = C[i, beste] / ATR[i, beste]                      # umgekehrte Schwankung der besten 8
            for s in t.index[:KAUF_RANG]:
                if s in pos or gesperrt_bis.get(s, 0) >= n_ent:
                    continue
                j = m.spalte[s]
                c, a = C[i, j], ATR[i, j]
                if c > S10[i, j] + EINSTIEG_MAX_ATR * a or not c > S40[i, j]:
                    continue
                w = faktor * (RISIKO / (STOPP_ATR * a / c) if groesse == "risiko" else q * (c / a) / kehr.sum())
                if einzel[s]:
                    w = min(w, MAX_EINZEL)
                w = min(w, MAX_BRANCHE - bsum.get(branche[s], 0.0) / e, raum / e)
                if w < MIN_POSITION:
                    continue
                kauf_offen.append((s, w * e / c, a))
                raum -= w * e
                bsum[branche[s]] = bsum.get(branche[s], 0.0) + w * e
    offen = [{"s": s, "kauf": kal[p["i"]].strftime("%Y-%m-%d"), "ergebnis": p["real"] + p["q"] * (CF[i1, m.spalte[s]] * (1 - kosten) - p["ein"]),
              "einsatz": p["einsatz"]} for s, p in pos.items()]
    return {"eq": pd.Series(eq[i0:i1 + 1], index=kal[i0:i1 + 1]), "inv": pd.Series(inv[i0:i1 + 1], index=kal[i0:i1 + 1]),
            "trades": trades, "offen": offen, "st": st, "gruende": gruende, "log": log}


def simuliere_gewichte(m: Markt, ziel_fn, ent: np.ndarray, start: str, ende: str | None = None, kosten: float = KOSTEN) -> dict:
    """Einfache Kontrollen: an Entscheidungstagen liefert ziel_fn(i) Ziel-Gewichte {Kuerzel: Anteil} oder None (nichts tun);
    umgeschichtet wird zum naechsten Eroeffnungskurs, Rest ist Cash mit Geldmarktzins."""
    kal, N = m.kal, m._np
    O, CF = N["O"], N["CF"]
    i0 = int(kal.searchsorted(pd.Timestamp(start)))
    i1 = len(kal) - 1 if ende is None else int(kal.searchsorted(pd.Timestamp(ende), side="right")) - 1
    tagnr = kal.values.astype("datetime64[D]").astype(int)
    bar, q = START_KAPITAL, {}
    eq, inv = np.full(len(kal), np.nan), np.zeros(len(kal))
    st = {"kosten": 0.0, "umsatz": 0.0, "kaeufe": 0, "verkaeufe": 0}
    offen = ziel_fn(i0)
    for i in range(i0 + 1, i1 + 1):
        bar += bar * m.zins[i - 1] / 100 * (tagnr[i] - tagnr[i - 1]) / 365
        if offen is not None:
            kurs = {s: O[i, m.spalte[s]] for s in set(q) | set(offen)}
            kurs = {s: (k if not np.isnan(k) else CF[i - 1, m.spalte[s]]) for s, k in kurs.items()}
            handelbar = {s for s in kurs if not np.isnan(O[i, m.spalte[s]])}
            wert = bar + sum(q[s] * kurs[s] for s in q)
            for runde in (0, 1):                                   # erst Verkaeufe, dann Kaeufe
                for s in sorted(handelbar):
                    soll = offen.get(s, 0.0) * wert / kurs[s]
                    diff = soll - q.get(s, 0.0)
                    if (runde == 0 and diff < -1e-12) or (runde == 1 and diff > 1e-12):
                        if diff > 0:
                            diff = min(diff, max(bar, 0.0) / (kurs[s] * (1 + kosten)))
                        bar -= diff * kurs[s] + abs(diff) * kurs[s] * kosten
                        st["kosten"] += abs(diff) * kurs[s] * kosten; st["umsatz"] += abs(diff) * kurs[s]
                        st["kaeufe" if diff > 0 else "verkaeufe"] += 1
                        q[s] = q.get(s, 0.0) + diff
                        if q[s] <= 1e-12:
                            del q[s]
            offen = None
        investiert = sum(menge * CF[i, m.spalte[s]] for s, menge in q.items())
        eq[i] = bar + investiert
        inv[i] = investiert / eq[i]
        if ent[i] and i < i1:
            offen = ziel_fn(i)
    eq[i0] = START_KAPITAL
    return {"eq": pd.Series(eq[i0:i1 + 1], index=kal[i0:i1 + 1]), "inv": pd.Series(inv[i0:i1 + 1], index=kal[i0:i1 + 1]),
            "trades": [], "offen": [], "st": st, "gruende": {}, "log": []}


# ----------------------------------------------------------------- Kontrollen
def kontrolle_halten(m: Markt, symbole: list[str], start: str, kosten: float = 0.0) -> dict:
    """Kaufen und Halten (gleichgewichtet zum Start, danach nichts mehr). Fuer QQQ/SPY: ein Wert, ohne Kosten."""
    i0 = int(m.kal.searchsorted(pd.Timestamp(start)))
    da = [s for s in symbole if s in m.spalte and not np.isnan(m._np["O"][i0 + 1, m.spalte[s]])]
    erg = simuliere_gewichte(m, lambda i: ({s: 1 / len(da) for s in da} if i == i0 else None), np.zeros(len(m.kal), bool), start, kosten=kosten)
    erg["anzahl"] = len(da)
    return erg


def kontrolle_regime(m: Markt, start: str) -> dict:
    """Nur der Regime-Schalter: QQQ mit der Ziel-Quote (Wochen-Entscheidung), Rest Cash. Umschichtung nur, wenn die Quote sich aendert."""
    q = m.quote("woche")
    merk = {"alt": None}

    def ziel(i):
        if np.isnan(q[i]) or q[i] == merk["alt"]:
            return None
        merk["alt"] = q[i]
        return {"QQQ": q[i]}
    return simuliere_gewichte(m, ziel, m.ist_we, start)


def kontrolle_momentum(m: Markt, universum: str, start: str) -> dict:
    """Nur Momentum: die besten 8 nach 12-1-Rendite, monatlich, gleichgewichtet, ohne Regime und ohne jede Feinregel."""
    def ziel(i):
        sym = m.mitglieder(universum, i)
        w = pd.Series(m.MOM_ROH.values[i, [m.spalte[s] for s in sym]], index=sym)
        w = w[np.isfinite(w.values) & np.isfinite(m._np["C"][i, [m.spalte[s] for s in sym]])]
        beste = w.sort_values(ascending=False, kind="stable").index[:8]
        return {s: 1 / 8 for s in beste} if len(beste) else None
    return simuliere_gewichte(m, ziel, m.ist_me, start)


def kontrolle_gleich(m: Markt, universum: str, start: str) -> dict:
    """Alle Mitglieder des Universums gleichgewichtet, monatlich neu gewichtet (zeigt, was das Universum allein bringt)."""
    def ziel(i):
        sym = [s for s in m.mitglieder(universum, i) if not np.isnan(m._np["C"][i, m.spalte[s]])]
        return {s: 1 / len(sym) for s in sym} if sym else None
    return simuliere_gewichte(m, ziel, m.ist_me, start)


# ================================================================= Kennzahlen
def rueckgaenge(eq: pd.Series, anzahl: int = 3) -> list[dict]:
    """Die groessten Rueckgaenge (Hoch -> Tief -> wieder erreicht), ohne Ueberschneidung."""
    hoch = eq.cummax()
    dd = eq / hoch - 1
    out, i, n = [], 0, len(eq)
    v = dd.values
    while i < n:
        if v[i] < 0:
            j = i
            while j < n and v[j] < 0:
                j += 1
            tief = i + int(np.argmin(v[i:j]))
            out.append({"hoch": eq.index[i - 1].strftime("%Y-%m-%d"), "tief": eq.index[tief].strftime("%Y-%m-%d"),
                        "rueckgang": round(float(v[tief]) * 100, 1),
                        "erholt": eq.index[j].strftime("%Y-%m-%d") if j < n else None})
            i = j
        else:
            i += 1
    return sorted(out, key=lambda x: x["rueckgang"])[:anzahl]


def _jahre(eq: pd.Series) -> dict:
    ende = eq.groupby(eq.index.year).last()
    vor = ende.shift(1)
    vor.iloc[0] = eq.iloc[0]
    anz = eq.groupby(eq.index.year).size()
    return {str(j): round(float(ende[j] / vor[j] - 1) * 100, 1) for j in ende.index if anz[j] > 1}


def kennzahlen(erg: dict, m: Markt) -> dict:
    eq = erg["eq"].dropna()
    jahre = (eq.index[-1] - eq.index[0]).days / 365.25
    r = eq.pct_change().dropna()
    zins = pd.Series(m.zins, index=m.kal).reindex(r.index) / 100 / 252
    ex = r - zins
    abwaerts = math.sqrt(float((np.minimum(ex, 0) ** 2).mean()))
    out = {
        "von": eq.index[0].strftime("%Y-%m-%d"), "bis": eq.index[-1].strftime("%Y-%m-%d"), "jahre": round(jahre, 2),
        "endwert": round(float(eq.iloc[-1])),
        "rendite_pa": round(((eq.iloc[-1] / eq.iloc[0]) ** (1 / jahre) - 1) * 100, 2),
        "max_rueckgang": round(float((eq / eq.cummax() - 1).min()) * 100, 1),
        "sharpe": round(float(ex.mean() / ex.std() * math.sqrt(252)), 2) if ex.std() > 0 else None,
        "sortino": round(float(ex.mean() / abwaerts * math.sqrt(252)), 2) if abwaerts > 0 else None,
        "schwankung_pa": round(float(r.std() * math.sqrt(252)) * 100, 1),
        "aktienquote_mittel": round(float(erg["inv"].mean()) * 100, 1),
        "zeit_in_cash": round(float((erg["inv"] < 0.01).mean()) * 100, 1),
        "kosten_gesamt": round(erg["st"]["kosten"]),
        "kosten_prozent_start": round(erg["st"]["kosten"] / START_KAPITAL * 100, 1),
        "umschlag_pa": round(erg["st"]["umsatz"] / 2 / float(eq.mean()) / jahre, 2),
        "auftraege": erg["st"]["kaeufe"] + erg["st"]["verkaeufe"],
        "jahre_einzeln": _jahre(eq),
        "rueckgaenge": rueckgaenge(eq),
    }
    tr = erg["trades"]
    if tr:
        gew = sum(t["ergebnis"] for t in tr if t["ergebnis"] > 0)
        verl = -sum(t["ergebnis"] for t in tr if t["ergebnis"] < 0)
        out.update({"trades": len(tr), "trefferquote": round(sum(t["ergebnis"] > 0 for t in tr) / len(tr) * 100, 1),
                    "profit_faktor": round(gew / verl, 2) if verl > 0 else None,
                    "haltedauer_tage_median": int(np.median([t["tage"] for t in tr])),
                    "offene_positionen": len(erg["offen"]), "gruende": dict(sorted(erg["gruende"].items(), key=lambda x: -x[1]))})
    for k in ("gesperrt", "halb", "entscheidungen"):
        if k in erg["st"]:
            out[k] = erg["st"][k]
    return out


# ================================================================= Rueckrechnung: alle Fassungen
ZEITRAEUME = {"ab 2015": "2014-12-31", "ab 2008": "2008-01-31"}
UNIVERSEN = {
    "i ETFs/Makro mit Bitcoin": "etf+btc",
    "i ETFs/Makro ohne Bitcoin": "etf",
    "ii Nasdaq-100 heutige Mitglieder (verzerrt)": "n100",
    "ii Nasdaq-100 Mitglieder damals": "n100pit",
    "iii beides, heutige Mitglieder (verzerrt)": "etf+btc+n100",
    "iii beides, Mitglieder damals": "etf+btc+n100pit",
}


GROESSEN = {"Quote ausgeschoepft": "quote", "1-%-Risiko": "risiko"}


def universum_liste(m: Markt) -> list[dict]:
    """Universum (i) vollstaendig, mit erstem Kursdatum je Wert."""
    return [{"kuerzel": s, "name": m.info[s]["name"], "art": m.info[s]["branche"], "erster_kurs": m.roh["kurse"][s].index[0].strftime("%Y-%m-%d")}
            for s in m.roh["etf_liste"] + [m.roh["btc"]] if s in m.spalte]


def abdeckung(m: Markt) -> dict:
    """Nasdaq-100 zum jeweiligen Zeitpunkt: wie viele Mitglieder haben am Stichtag ueberhaupt einen Kurs?"""
    h = m.roh["hist"]
    je_jahr = {}
    for jahr in range(2008, m.kal[-1].year + 1):
        i = int(m.kal.searchsorted(pd.Timestamp(f"{jahr}-01-31")))
        tag = m.kal[i].strftime("%Y-%m-%d")
        mit = h[(h["von"] <= tag) & (h["bis"] > tag)]
        da = [k for k in mit["kurs"] if k and k in m.spalte and not np.isnan(m._np["CF"][i, m.spalte[k]])]
        fehlt = sorted(s for s, k in zip(mit["s"], mit["kurs"]) if not (k and k in m.spalte and not np.isnan(m._np["CF"][i, m.spalte[k]])))
        je_jahr[str(jahr)] = {"mitglieder": len(mit), "mit_kurs": len(da), "ohne_kurs": fehlt}
    out = {"je_jahr": je_jahr}
    for ab in ("2008-01-31", "2014-12-31"):
        z = h[h["bis"] > ab]
        heute = set(m.roh["n100"])
        frueher = z[~z["s"].isin(heute)].drop_duplicates("s")
        ohne = [s for s, k in zip(frueher["s"], frueher["kurs"]) if not (k and k in m.spalte)]
        out[f"seit {ab}"] = {"kuerzel_gesamt": int(z["s"].nunique()), "davon_heute_nicht_mehr_mitglied": len(frueher),
                             "davon_ohne_jede_kursreihe": len(ohne), "ohne_kursreihe": sorted(ohne)}
    return out


KURZ = {"i ETFs/Makro mit Bitcoin": "i+BTC", "i ETFs/Makro ohne Bitcoin": "i", "ii Nasdaq-100 heutige Mitglieder (verzerrt)": "ii-heute",
        "ii Nasdaq-100 Mitglieder damals": "ii-damals", "iii beides, heutige Mitglieder (verzerrt)": "iii-heute",
        "iii beides, Mitglieder damals": "iii-damals"}


def _jahre_und_rueckgaenge(block: dict) -> list[str]:
    """Jahresrenditen und groesste Rueckgaenge: QQQ, SPY, Regime-Kontrolle und der Bot (Hauptfassung „Quote ausgeschoepft“)."""
    spalten = {"QQQ kaufen und halten": "QQQ", "SPY kaufen und halten": "SPY", "Kontrolle: nur Regime-Schalter auf QQQ": "Regime"}
    for uname, kurz in KURZ.items():
        for modus, b in (("woche", "W"), ("monat", "M")):
            spalten[f"{uname} | Bot {modus} | Quote ausgeschoepft"] = f"{kurz} {b}"
    jahre = sorted({j for n in spalten for j in block[n]["jahre_einzeln"]})
    out = ["", "Jahresrenditen in % (Bot = Hauptfassung, W = Wochen-, M = Monats-Modus)",
           "Jahr " + " ".join(f"{k:>11}" for k in spalten.values())]
    out += [f"{j} " + " ".join(f"{block[n]['jahre_einzeln'].get(j, float('nan')):11.1f}" for n in spalten) for j in jahre]
    out += ["", "Groesste Rueckgaenge (Hoch -> Tief, wieder erreicht am)"]
    for n, kurz in spalten.items():
        teile = [f"{r['rueckgang']:.1f} % ({r['hoch']} -> {r['tief']}, {'erholt ' + r['erholt'] if r['erholt'] else 'noch nicht erholt'})" for r in block[n]["rueckgaenge"]]
        out.append(f"{kurz:>11}: " + " | ".join(teile))
    return out


def regime_statistik(m: Markt) -> dict:
    """Was die Regime-Signale tun: Anteil negativer Wochen je Jahr, Quote je Jahr, und wie oft der Hochzins-Aufschlag
    (nur wenige Jahre verfuegbar) das Kredit-Signal gegenueber HYG/TLT allein veraendert hat."""
    w = m.kal[m.ist_we]
    w = w[w >= "2008-01-01"]
    sig, kt = m.sig.loc[w], m.kredit_teile.loc[w]
    mit = kt["aufschlag"].notna()
    return {
        "anteil_negativ_je_jahr": {str(j): {k: round(float(v), 2) for k, v in g[list("abcde")].mean().items()} for j, g in sig.groupby(sig.index.year)},
        "quote_je_jahr_woche": {str(j): round(float(v), 2) for j, v in pd.Series(m.quote("woche"), index=m.kal).loc[w].groupby(w.year).mean().items()},
        "stufen_anteil_wochen": {str(k): round(float(v), 3) for k, v in sig["n_neg"].value_counts(normalize=True).sort_index().items()},
        "kredit_erste_woche_mit_signal": m.kredit_teile["hyg_tlt"].dropna().index[0].strftime("%Y-%m-%d"),
        "aufschlag_erste_woche": kt.index[mit][0].strftime("%Y-%m-%d") if mit.any() else None,
        "aufschlag_wochen": int(mit.sum()),
        "aufschlag_hat_kredit_signal_aufgehoben_wochen": int(((kt["hyg_tlt"] == 1) & (kt["aufschlag"] == 0)).sum()),
        "erste_woche_je_signal": {k: sig[k].dropna().index[0].strftime("%Y-%m-%d") for k in "abcde"},
    }


def _zeile(name, k, breite=44):
    f = lambda x, n=1: "   –  " if x is None else f"{x:6.{n}f}"
    return (f"{name[:breite]:<{breite}} {f(k['rendite_pa'], 2)} {f(k['max_rueckgang'])} {f(k.get('sharpe'), 2)} {f(k.get('sortino'), 2)} "
            f"{f(k.get('profit_faktor'), 2)} {f(k.get('trefferquote'))} {k.get('trades', 0):6d} {f(k['umschlag_pa'], 2)} "
            f"{f(k['aktienquote_mittel'])} {f(k['zeit_in_cash'])} {f(k['kosten_prozent_start'])}")


KOPF = (f"{'':<44} {'% p.a.':>6} {'maxRü':>6} {'Sharpe':>6} {'Sortin':>6} {'ProfF':>6} {'Treff%':>6} {'Trades':>6} {'Umschl':>6} "
        f"{'Quote%':>6} {'Cash%':>6} {'Kost%':>6}")


def rueckrechnung(m: Markt | None = None, schreiben: bool = True) -> dict:
    t0 = time.time()
    if m is None:
        m = Markt(rohdaten())
    t_markt = time.time() - t0
    alle, text = {}, []
    for zname, start in ZEITRAEUME.items():
        block = {}
        text += ["", f"===== Zeitraum {zname}: Start {start}, Ende {m.kal[-1].strftime('%Y-%m-%d')} =====", KOPF]
        for s in ("QQQ", "SPY"):
            block[f"{s} kaufen und halten"] = kennzahlen(kontrolle_halten(m, [s], start), m)
            text.append(_zeile(f"{s} kaufen und halten", block[f"{s} kaufen und halten"]))
        block["Kontrolle: nur Regime-Schalter auf QQQ"] = kennzahlen(kontrolle_regime(m, start), m)
        text.append(_zeile("Kontrolle: nur Regime-Schalter auf QQQ", block["Kontrolle: nur Regime-Schalter auf QQQ"]))
        h = kontrolle_halten(m, m.roh["n100"], start, kosten=KOSTEN)
        name = f"Kontrolle: heutige N100 halten ({h['anzahl']} Werte)"
        block[name] = kennzahlen(h, m)
        text.append(_zeile(name, block[name]))
        for uname, uni in UNIVERSEN.items():
            text.append(f"--- Universum {uname}")
            for kname, fn in (("gleichgewichtet, monatlich", kontrolle_gleich), ("nur Momentum beste 8, monatlich", kontrolle_momentum)):
                block[f"{uname} | Kontrolle {kname}"] = k = kennzahlen(fn(m, uni, start), m)
                text.append(_zeile(f"  Kontrolle {kname}", k))
            for modus in ("woche", "monat"):
                for gname, g in GROESSEN.items():
                    erg = simuliere(m, uni, modus, start, groesse=g)
                    block[f"{uname} | Bot {modus} | {gname}"] = k = kennzahlen(erg, m)
                    text.append(_zeile(f"  BOT {modus}, {gname}", k))
                    if g == "quote" and k["umschlag_pa"] > UMSCHLAG_GRENZE:
                        erg = simuliere(m, uni, modus, start, sperre=SPERRE_VARIANTE[modus], groesse=g)
                        block[f"{uname} | Bot {modus} | {gname} + Wiederkauf-Sperre"] = k = kennzahlen(erg, m)
                        text.append(_zeile(f"  BOT {modus}, {gname} + Wiederkauf-Sperre", k))
        text += _jahre_und_rueckgaenge(block)
        alle[zname] = block
    dauer = time.time() - t0
    text += ["", f"Laufzeit: Markt aufbauen {t_markt:.0f} s, alles zusammen {dauer:.0f} s"]
    out = {"erstellt": time.strftime("%Y-%m-%d %H:%M"), "kurse_bis": m.kal[-1].strftime("%Y-%m-%d"), "laufzeit_s": round(dauer),
           "laufzeit_markt_s": round(t_markt), "universum_i": universum_liste(m), "nasdaq100_abdeckung": abdeckung(m),
           "regime": regime_statistik(m),
           "fassungen": alle}
    print("\n".join(text))
    if schreiben:
        BERICHT.mkdir(parents=True, exist_ok=True)
        (BERICHT / "rueckrechnung.json").write_text(json.dumps(out, ensure_ascii=False, indent=1, default=lambda x: x.item()))
        (BERICHT / "rueckrechnung.txt").write_text("\n".join(text) + "\n")
    return out


if __name__ == "__main__":
    if sys.argv[1:] == ["rueckrechnung"]:
        rueckrechnung()
    elif sys.argv[1:] == ["pruefung"]:
        import bot_pruefung
        bot_pruefung.main()
    elif sys.argv[1:2] == ["tageslauf"]:
        # Papier-Depot fortschreiben (bot_depot.py) und, wenn ein Ordner genannt ist, die Dateien fuer die Seite schreiben (bot_export.py)
        if len(sys.argv) > 2:
            import bot_export
            bot_export.schreiben(Path(sys.argv[2]))
        else:
            import bot_depot
            bot_depot.fortschreiben()
    else:
        print(__doc__)
