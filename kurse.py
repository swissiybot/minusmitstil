"""Laedt Tageskurse von Yahoo (ueber yfinance), gedrosselt, und speichert sie platzsparend.

Speicher: EINE Datei daten/kurse.parquet (alle Werte untereinander, nach Symbol sortiert,
float32, zstd-komprimiert). Einzelne Werte lassen sich trotzdem schnell lesen, weil die Datei
in Bloecke je Symbol geteilt ist und nur der passende Block gelesen wird.

- Erster Lauf: komplette Historie je Wert ("max").
- Folgelaeufe: nur der letzte Monat, wird angehaengt.
Kurse sind um Splits und Dividenden bereinigt (auto_adjust), damit Renditen Dividenden enthalten.

NAHT (30.11.2026): Bereinigte Kurse aendern sich RUECKWIRKEND – nach jeder Ausschuettung ein wenig, nach einem Split um den
ganzen Faktor. Der frisch geladene Monat steht dann auf einem anderen Bereinigungsstand als die aeltere, gespeicherte
Geschichte; einfach angehaengt, entstuende dort ein kuenstlicher Sprung. Deshalb wird vor dem Anhaengen an den gemeinsamen
Tagen das Verhaeltnis neu/alt bestimmt (naht()):
  - gleich (bis auf Rundung)            -> anhaengen wie bisher
  - kleiner, konstanter Unterschied     -> aeltere Kurse mit dem Faktor umrechnen (Ausschuettung), Volumen bleibt
  - grosser Unterschied, keine oder zu kurze Ueberlappung, schwankende Verhaeltnisse
                                        -> Wert im selben Lauf einmal KOMPLETT neu laden ("max"; dann stimmen auch die Volumina)
Scheitert das Komplett-Laden (Yahoo sperrt, Reihe verkuerzt), bleibt der alte Stand des Werts unveraendert stehen – nie halb
ueberschrieben – und der Wert steht in kurse_lauf.json unter „naht_offen“ (der naechste Lauf versucht es wieder).
Aeltere Naehte aus der Zeit VOR dieser Pruefung heilt das nicht: dafuer einmal KURSE_KOMPLETT=1 (alles neu laden).
Indizes (^GSPC usw.) haben keine Dividenden – das wird im Dashboard gekennzeichnet.

Aufruf:  python kurse.py            (alle Werte)
         python kurse.py SPY AAPL   (nur diese Symbole)

Umgebungsvariablen (fuer den Online-Lauf auf GitHub):
  KURSE_NEU_LADEN=1      auch heute schon geladene Werte neu holen (mehrere Laeufe am Tag)
  KURSE_ABBRUCH_NACH=5   nach so vielen Stapeln in Folge ganz ohne Daten aufhoeren (Yahoo sperrt);
                         der bisherige Stand bleibt erhalten und wird trotzdem ausgewertet
  KURSE_KOMPLETT=1       einmalig ALLE Werte komplett neu laden und ersetzen (heilt alte Naehte; dauert wie der erste Lauf)
"""
import os
import sys
import time
import datetime as dt
import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

import einstellungen as E

# yfinance oeffnet je Stapel viele Verbindungen; als Hintergrunddienst ist das Limit sonst zu knapp.
try:
    import resource
    _weich, _hart = resource.getrlimit(resource.RLIMIT_NOFILE)
    resource.setrlimit(resource.RLIMIT_NOFILE, (min(_hart, 65536), _hart))
except Exception:
    pass

DATEI = E.DATEN / "kurse.parquet"
SPALTEN = ["Open", "High", "Low", "Close", "Volume"]
_SPEICHER: dict[str, pd.DataFrame] | None = None   # alle Werte im Arbeitsspeicher (nur fuer Laeufe)

# Naht zwischen gespeicherter Geschichte und frisch geladenem Monat (siehe Kopf)
NAHT_GLEICH = 2e-6      # Verhaeltnis neu/alt weicht hoechstens so viel von 1 ab: gleicher Stand (float32 traegt rund 6e-8)
NAHT_SPLIT = 0.05       # ab 5 %: Split, Gratisaktien oder Sonderausschuettung -> komplett neu laden (uebliche Ausschuettungen liegen weit darunter)
NAHT_STREUUNG = 5e-4    # so konstant muss das Verhaeltnis ueber die gemeinsamen Tage sein, sonst komplett neu laden
NAHT_MIN_TAGE = 2       # so viele gemeinsame Tage braucht es (der letzte zaehlt nicht: sein alter Schlusskurs kann ein Zwischenstand sein)
PREISE = ["Open", "High", "Low", "Close"]
ABRUF = None            # fuer Tests austauschbar: Funktion (symbole, zeitraum) -> Tabelle wie yf.download(..., group_by="ticker")
_LAUF = {"umskaliert": {}, "komplett_noetig": {}, "komplett_neu": [], "naht_offen": {}}   # was dieser Lauf an den Naehten getan hat


# ----------------------------------------------------------------- Lesen
def alle_laden() -> dict[str, pd.DataFrame]:
    """Liest die ganze Kursdatei einmal ein (fuer Download und Auswertung)."""
    global _SPEICHER
    if _SPEICHER is None:
        _SPEICHER = {}
        if DATEI.exists():
            t = pq.read_table(DATEI).to_pandas()
            for s, teil in t.groupby("s", sort=False, observed=True):
                _SPEICHER[str(s)] = teil.set_index("datum")[SPALTEN].astype("float64")
    return _SPEICHER


def lade_lokal(symbol: str) -> pd.DataFrame | None:
    """Kurse eines Werts. Nutzt den Arbeitsspeicher, sonst wird nur der passende Block gelesen."""
    if _SPEICHER is not None:
        return _SPEICHER.get(symbol)
    if not DATEI.exists():
        return None
    t = pq.read_table(DATEI, filters=[("s", "==", symbol)]).to_pandas()
    if t.empty:
        return None
    return t.set_index("datum")[SPALTEN].astype("float64")


# ----------------------------------------------------------------- Schreiben
def speichern_alle():
    """Schreibt alle Werte als eine komprimierte Datei (erst in Zwischendatei, dann umbenennen)."""
    teile = []
    for s in sorted(_SPEICHER):
        d = _SPEICHER[s]
        if d is None or d.empty:
            continue
        x = d[SPALTEN].astype("float32").copy()
        x.index.name = "datum"
        x = x.reset_index()
        x.insert(0, "s", s)
        teile.append(x)
    df = pd.concat(teile, ignore_index=True)
    df["datum"] = pd.to_datetime(df["datum"]).astype("datetime64[ms]")
    tabelle = pa.Table.from_pandas(df, preserve_index=False)
    tmp = DATEI.with_suffix(".tmp")
    pq.write_table(tabelle, tmp, compression="zstd", compression_level=9, row_group_size=20000,
                   use_dictionary=["s"], write_statistics=True)
    tmp.replace(DATEI)


def naht(alt: pd.DataFrame | None, neu: pd.DataFrame) -> tuple[str, float | None, str]:
    """Wie passt der frisch geladene Abschnitt an die gespeicherte Geschichte? Rueckgabe (Art, Faktor, Grund):
    "ersetzen"  – es gibt keine aelteren Zeilen (neuer Wert oder alles liegt im neuen Abschnitt)
    "gleich"    – gleicher Bereinigungsstand, einfach anhaengen
    "skalieren" – aeltere Kurse mit dem Faktor umrechnen (Ausschuettung seit dem letzten Laden)
    "komplett"  – nicht sicher heilbar: Wert komplett neu laden (Grund im Text)"""
    if alt is None or alt.empty or alt[alt.index < neu.index.min()].empty:
        return "ersetzen", None, ""
    a, n = alt["Close"], neu["Close"]
    gem = a.index.intersection(n.index)
    gem = gem[(a.reindex(gem).values > 0) & (n.reindex(gem).values > 0)]
    if len(gem) == 0:
        return "komplett", None, f"keine Überlappung (gespeichert bis {alt.index.max():%Y-%m-%d}, neu ab {neu.index.min():%Y-%m-%d})"
    gem = gem[:-1]                                   # letzter gemeinsamer Tag: der alte Schlusskurs kann ein Zwischenstand aus der Handelszeit sein
    if len(gem) < NAHT_MIN_TAGE:
        return "komplett", None, "Überlappung zu kurz"
    v = n.reindex(gem).values / a.reindex(gem).values
    f = float(np.median(v))
    if float(np.max(np.abs(v / f - 1))) > NAHT_STREUUNG:
        return "komplett", f, f"Verhältnis neu/alt schwankt ({v.min():.6g} bis {v.max():.6g})"
    if abs(f - 1) <= NAHT_GLEICH:
        return "gleich", f, ""
    if abs(f - 1) > NAHT_SPLIT:
        return "komplett", f, f"Sprung um Faktor {f:.6g} (Split oder Sonderausschüttung)"
    return "skalieren", f, ""


def _einfuegen(symbol: str, neu: pd.DataFrame, komplett: bool = False) -> bool:
    """Haengt neu geladene Zeilen an (komplett=False) bzw. ersetzt die Reihe durch eine Komplett-Ladung (komplett=True).
    Rueckgabe: Yahoo hat Daten geliefert. Ob angehaengt, umgerechnet oder zum Komplett-Laden vorgemerkt wurde, steht in _LAUF."""
    neu = neu.dropna(subset=["Close"])
    if neu.empty:
        return False
    neu = neu[SPALTEN].astype("float64")
    neu.index = pd.to_datetime(neu.index).tz_localize(None).normalize()
    neu = neu[~neu.index.duplicated(keep="last")].sort_index()
    alt = _SPEICHER.get(symbol)
    if komplett:
        if alt is not None and len(alt) > 60 and (neu.index.min() - alt.index.min()).days > 45:
            _LAUF["naht_offen"][symbol] = f"Komplett-Ladung verkürzt (beginnt {neu.index.min():%Y-%m-%d} statt {alt.index.min():%Y-%m-%d})"
            return False                              # alten Stand nicht gegen eine abgeschnittene Reihe tauschen
        _SPEICHER[symbol] = neu
        _LAUF["komplett_neu"].append(symbol)
        _LAUF["naht_offen"].pop(symbol, None)
        return True
    art, f, grund = naht(alt, neu)
    if art == "komplett":
        _LAUF["komplett_noetig"][symbol] = grund      # gespeicherte Reihe bleibt in diesem Schritt unveraendert
        return True
    if art in ("gleich", "skalieren"):
        davor = alt[alt.index < neu.index.min()]
        if art == "skalieren":
            davor = davor.copy()
            davor[PREISE] = davor[PREISE] * f         # Volumen bleibt: Ausschuettungen aendern es nicht
            _LAUF["umskaliert"][symbol] = f
        neu = pd.concat([davor, neu])
    _SPEICHER[symbol] = neu[~neu.index.duplicated(keep="last")].sort_index()
    return True


def migrieren():
    """Einmalig: alte Einzeldateien aus daten/kurse/ uebernehmen."""
    alte = sorted(E.KURSE.glob("*.parquet"))
    if not alte or DATEI.exists():
        return
    print(f"Uebernehme {len(alte)} alte Einzeldateien in {DATEI.name} ...")
    global _SPEICHER
    _SPEICHER = {}
    for f in alte:
        sym = f.stem.replace("_", "^", 1) if f.stem.startswith("_") else f.stem
        _SPEICHER[sym] = pd.read_parquet(f)
    speichern_alle()
    print("Fertig uebernommen.")


# ----------------------------------------------------------------- Download
def alle_symbole() -> list[str]:
    uni = pd.read_csv(E.DATEN / "universum.csv")
    s = [x for x in uni["symbol"] if "/" not in str(x)]   # „USD/EUR“ …: Währungen aus devisen.py (EZB), kein Yahoo-Kürzel
    for e in E.ETFS:  # Index-Vorlaeufe
        s += [x for x in (e.get("index"), e.get("index_tr"), e.get("vorlauf_etf")) if x]
    s += ["^VIX"]  # fuer Stufe 2 (Marktumfeld)
    import hebel_nachbau
    s += hebel_nachbau.symbole()   # Basiswerte der Hebel-Produkte (nachgebaute Vorgeschichte, Vergleich mit dem Basiswert)
    return list(dict.fromkeys(s))


def _yahoo(symbole: list[str], zeitraum: str) -> pd.DataFrame:
    import yfinance as yf
    return yf.download(symbole, period=zeitraum, interval="1d", auto_adjust=True, group_by="ticker", threads=True, progress=False)


def lade_stapel(symbole: list[str], zeitraum: str, komplett: bool = False) -> tuple[int, list[str]]:
    df = (ABRUF or _yahoo)(symbole, zeitraum)
    ok, fehlt = 0, []
    for s in symbole:
        try:
            teil = df[s] if isinstance(df.columns, pd.MultiIndex) else df
            if _einfuegen(s, teil.copy(), komplett=komplett):
                ok += 1
            else:
                fehlt.append(s)
        except KeyError:
            fehlt.append(s)
    return ok, fehlt


def naehte_heilen(abgebrochen: bool = False) -> int:
    """Alle Werte, deren neuer Abschnitt nicht sicher an die Geschichte passt, einmal komplett neu laden und ersetzen.
    Was nicht klappt, bleibt beim alten Stand (nie halb ueberschrieben) und steht danach in _LAUF["naht_offen"]."""
    offen = dict(_LAUF["komplett_noetig"])
    geheilt = 0
    if offen and not abgebrochen:
        liste = sorted(offen)
        print(f"Naht: {len(liste)} Werte komplett neu laden ({', '.join(liste[:15])}{' …' if len(liste) > 15 else ''})", flush=True)
        for i in range(0, len(liste), E.STAPEL_GROESSE):
            stapel = liste[i:i + E.STAPEL_GROESSE]
            for versuch in range(3):
                try:
                    geheilt += lade_stapel(stapel, "max", komplett=True)[0]
                    break
                except Exception as ex:
                    print(f"  Fehler ({ex.__class__.__name__}: {ex}); warte {20 * (versuch + 1)}s")
                    time.sleep(20 * (versuch + 1))
            time.sleep(E.PAUSE_SEKUNDEN)
    for s, grund in offen.items():
        if s not in _LAUF["komplett_neu"]:
            _LAUF["naht_offen"].setdefault(s, grund + (" – Yahoo sperrt, nicht neu geladen" if abgebrochen else " – Komplett-Laden gescheitert"))
    _LAUF["komplett_noetig"].clear()
    return geheilt


def main(argv):
    migrieren()
    alle_laden()
    symbole = argv or alle_symbole()
    heute = pd.Timestamp(dt.date.today())
    neu_laden, nachladen = [], []
    for s in symbole:
        lokal = _SPEICHER.get(s)
        if lokal is None or lokal.empty:
            neu_laden.append(s)
        elif (heute - lokal.index.max()).days >= 1 or os.environ.get("KURSE_NEU_LADEN") == "1":
            nachladen.append(s)
    alles_neu = os.environ.get("KURSE_KOMPLETT") == "1" and not argv
    if alles_neu:                                      # einmalig: alle Reihen ersetzen (heilt Naehte aus der Zeit vor der Naht-Pruefung)
        neu_laden, nachladen = list(symbole), []
    for k in _LAUF:
        _LAUF[k].clear()
    print(f"{len(neu_laden)} Werte komplett laden, {len(nachladen)} Werte aktualisieren")
    fehler, stapel_nr = [], 0
    abbruch_nach = int(os.environ.get("KURSE_ABBRUCH_NACH", "0") or 0)
    leer_in_folge, abgebrochen, geladen = 0, False, 0
    for liste, zeitraum in ((neu_laden, "max"), (nachladen, "1mo")):
        if abgebrochen:
            fehler += liste
            continue
        for i in range(0, len(liste), E.STAPEL_GROESSE):
            if abgebrochen:
                fehler += liste[i:i + E.STAPEL_GROESSE]
                continue
            stapel = liste[i:i + E.STAPEL_GROESSE]
            for versuch in range(4):
                try:
                    ok, fehlt = lade_stapel(stapel, zeitraum, komplett=alles_neu)
                    break
                except Exception as ex:  # Sperre oder Netzfehler: warten und erneut
                    warte = 30 * (versuch + 1)
                    print(f"  Fehler ({ex.__class__.__name__}: {ex}); warte {warte}s")
                    time.sleep(warte)
            else:
                ok, fehlt = 0, stapel
            fehler += fehlt
            geladen += ok
            leer_in_folge = leer_in_folge + 1 if ok == 0 else 0
            print(f"  {zeitraum}: {min(i + E.STAPEL_GROESSE, len(liste))}/{len(liste)} – ok {ok}, ohne Daten {len(fehlt)}", flush=True)
            if abbruch_nach and leer_in_folge >= abbruch_nach:
                print(f"ABBRUCH: {leer_in_folge} Stapel in Folge ohne Daten (Yahoo sperrt vermutlich). "
                      "Es wird mit dem letzten gespeicherten Stand weitergearbeitet.", flush=True)
                abgebrochen = True
            stapel_nr += 1
            if zeitraum == "max" and stapel_nr % 25 == 0:
                speichern_alle()   # Zwischenstand bei langen Erstladungen sichern
            time.sleep(E.PAUSE_SEKUNDEN)
    geladen += naehte_heilen(abgebrochen)
    if geladen:
        speichern_alle()
    (E.DATEN / "ohne_daten.txt").write_text("\n".join(fehler))
    (E.DATEN / "kurse_lauf.json").write_text(__import__("json").dumps({
        "zeit": dt.datetime.now().isoformat(timespec="minutes"), "gesamt": len(symbole), "geladen": geladen,
        "ohne_daten": len(fehler), "abgebrochen": abgebrochen,
        "umskaliert": len(_LAUF["umskaliert"]), "komplett_neu": len(_LAUF["komplett_neu"]), "naht_offen": sorted(_LAUF["naht_offen"])}))
    print(f"Naht: {len(_LAUF['umskaliert'])} Werte umgerechnet (Ausschüttung), {len(_LAUF['komplett_neu'])} komplett neu geladen"
          + (f", {len(_LAUF['naht_offen'])} NICHT geheilt (alter Stand bleibt): {', '.join(sorted(_LAUF['naht_offen'])[:20])}" if _LAUF["naht_offen"] else ""))
    print(f"Fertig. Geladen: {geladen}, ohne Daten: {len(fehler)} von {len(symbole)} (Liste in daten/ohne_daten.txt)"
          + (" – ABGEBROCHEN, alter Stand bleibt" if abgebrochen else ""))


if __name__ == "__main__":
    main(sys.argv[1:])
