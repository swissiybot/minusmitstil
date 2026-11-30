"""Tests der Naht-Pruefung in kurse.py (Splits und Ausschuettungen zwischen zwei Laeufen). Ohne Netz, mit nachgestellten Reihen.

Nachgestellt wird, was Yahoo bei auto_adjust liefert: Zu jedem Ladezeitpunkt steht die GANZE Geschichte auf dem
Bereinigungsstand dieses Zeitpunkts. Ein Ereignis nach dem Ladezeitpunkt (Split, Ausschuettung) aendert spaeter alle
aelteren Kurse um denselben Faktor (Split 2:1 -> Kurse halbiert, Volumen verdoppelt; Ausschuettung 0,4 % -> Kurse x 0,996).

Je Fall: Lauf 1 laedt alles ("max") zum Zeitpunkt T1, dann geschieht etwas, Lauf 2 laedt zum Zeitpunkt T2 den letzten Monat
("1mo") mit der neuen Naht-Pruefung. Erwartung: Die gespeicherte Reihe ist danach gleich einer frischen Komplett-Ladung zum
Zeitpunkt T2 (bis auf Rundung der Speicherung). Zum Vergleich wird gezeigt, welchen Sprung das fruehere Anhaengen liesse.

Aufruf:  python kurse_test.py           (ohne Netz)
         python kurse_test.py --echt    (zusaetzlich: 5 Werte mit bekanntem Split aus der Kursdatei, zwei echte Yahoo-Abrufe;
                                         die Kursdatei wird nur gelesen)
"""
import sys

import numpy as np
import pandas as pd

import kurse

FENSTER = 22                    # Handelstage, die "1mo" etwa liefert
ERGEBNIS = []
SPLITS_ECHT = {"NVDA": ("2024-06-10", 10), "AVGO": ("2024-07-15", 10), "WMT": ("2024-02-26", 3), "NFLX": ("2025-11-17", 10), "ORLY": ("2025-06-10", 15)}


def melde(name: str, ok: bool, text: str):
    ERGEBNIS.append(ok)
    print(f"[{'OK    ' if ok else 'FEHLER'}] {name}: {text}")


def reihe(n: int = 600, seed: int = 1, start: float = 100.0) -> pd.DataFrame:
    """Endgueltig bereinigte Reihe (Stand nach allen Ereignissen)."""
    rng = np.random.default_rng(seed)
    c = start * np.exp(np.cumsum(rng.normal(0.0004, 0.015, n)))
    o = c * (1 + rng.normal(0, 0.004, n))
    idx = pd.bdate_range("2024-01-02", periods=n)
    return pd.DataFrame({"Open": o, "High": np.maximum(o, c) * (1 + np.abs(rng.normal(0, 0.004, n))), "Low": np.minimum(o, c) * (1 - np.abs(rng.normal(0, 0.004, n))),
                         "Close": c, "Volume": rng.integers(1_000_000, 5_000_000, n).astype(float)}, index=idx)


def stand(end: pd.DataFrame, ereignisse: list, t: int) -> pd.DataFrame:
    """Was Yahoo am Ladetag t (Zeilennummer) liefert: Geschichte bis t auf dem Bereinigungsstand von t.
    ereignisse: Liste (Zeilennummer des Ex-Tags, Kursfaktor, Volumenfaktor) – alle Ereignisse NACH t sind noch nicht eingerechnet."""
    p = v = 1.0
    for tag, kf, vf in ereignisse:
        if tag > t:
            p, v = p / kf, v / vf
    d = end.iloc[:t + 1].copy()
    d[kurse.PREISE] *= p
    d["Volume"] *= v
    return d


def gespeichert(d: pd.DataFrame) -> pd.DataFrame:
    return d.astype("float32").astype("float64")            # so liegt es in der Kursdatei


def lauf(end: dict, ereignisse: dict, t1: int, t2: int, komplett_geht=True, zwischenstand: float | None = None, kuerzen: int | None = None):
    """Lauf 1 (alles) am Tag t1, Lauf 2 (letzter Monat + Naht-Pruefung) am Tag t2. Rueckgabe: gespeicherte Reihen, frische Komplett-Ladung, Protokoll."""
    def yahoo(t, geht=True, kurz=None):
        def abruf(symbole, zeitraum):
            if zeitraum == "max" and not geht:
                raise ConnectionError("Yahoo sperrt")
            teile = {}
            for s in symbole:
                d = stand(end[s], ereignisse.get(s, []), t)
                if zeitraum == "1mo":
                    d = d.iloc[-FENSTER:]
                elif kurz:
                    d = d.iloc[-kurz:]
                teile[s] = d
            return pd.concat(teile, axis=1) if len(symbole) > 1 else teile[symbole[0]]
        return abruf
    kurse._SPEICHER = {}
    for k in kurse._LAUF:
        kurse._LAUF[k].clear()
    kurse.ABRUF = yahoo(t1)
    kurse.lade_stapel(list(end), "max")
    if zwischenstand:                                        # der Lauf lief waehrend der Handelszeit: letzter Schlusskurs ist ein Zwischenstand
        for s in end:
            kurse._SPEICHER[s].iloc[-1, kurse._SPEICHER[s].columns.get_loc("Close")] *= zwischenstand
    kurse._SPEICHER = {s: gespeichert(d) for s, d in kurse._SPEICHER.items()}
    vorher = {s: d.copy() for s, d in kurse._SPEICHER.items()}
    for k in kurse._LAUF:
        kurse._LAUF[k].clear()
    kurse.ABRUF = yahoo(t2, komplett_geht, kuerzen)          # Lauf 1 lud vollstaendig; erst jetzt kann das Komplett-Laden scheitern oder verkuerzt kommen
    kurse.lade_stapel(list(end), "1mo")
    import time
    schlaf, time.sleep = time.sleep, lambda s: None          # die Wartezeiten des echten Laufs im Test ueberspringen
    try:
        kurse.naehte_heilen()
    finally:
        time.sleep = schlaf
    frisch = {s: gespeichert(stand(end[s], ereignisse.get(s, []), t2)) for s in end}
    protokoll = {k: (dict(v) if isinstance(v, dict) else list(v)) for k, v in kurse._LAUF.items()}
    return {s: gespeichert(d) for s, d in kurse._SPEICHER.items()}, frisch, protokoll, vorher


def abweichung(a: pd.DataFrame, b: pd.DataFrame) -> tuple[float, float]:
    if len(a) != len(b) or not a.index.equals(b.index):
        return float("inf"), float("inf")
    return float((a[kurse.PREISE] / b[kurse.PREISE] - 1).abs().max().max()), float((a["Volume"] / b["Volume"] - 1).abs().max())


def ohne_netz():
    end = {"X": reihe()}
    n = len(end["X"])
    t1, t2 = n - 12, n - 1
    faelle = [
        ("kein Ereignis", [], "gleich", {}),
        ("Ausschüttung 0,4 %", [(n - 6, 0.996, 1.0)], "umskaliert", {}),
        ("Split 2:1", [(n - 6, 1 / 2, 1 / 2)], "komplett_neu", {}),
        ("Split 10:1", [(n - 6, 1 / 10, 1 / 10)], "komplett_neu", {}),
        ("Zusammenlegung 1:8", [(n - 6, 8.0, 8.0)], "komplett_neu", {}),
        ("zwei Ausschüttungen (0,4 % und 0,25 %)", [(n - 9, 0.996, 1.0), (n - 3, 0.9975, 1.0)], "umskaliert", {}),
        ("Ausschüttung 0,4 % und Split 3:1", [(n - 9, 0.996, 1.0), (n - 3, 1 / 3, 1 / 3)], "komplett_neu", {}),
        ("Ausschüttung 0,4 %, letzter alter Tag als Zwischenstand (+1,2 %)", [(n - 6, 0.996, 1.0)], "umskaliert", {"zwischenstand": 1.012}),
        ("Split 10:1, letzter alter Tag als Zwischenstand (−2 %)", [(n - 6, 1 / 10, 1 / 10)], "komplett_neu", {"zwischenstand": 0.98}),
        ("Sonderausschüttung 7 %", [(n - 6, 0.93, 1.0)], "komplett_neu", {}),
    ]
    for name, er, erwartet, extra in faelle:
        sp, frisch, pr, vorher = lauf(end, {"X": er}, t1, t2, **extra)
        ap, av = abweichung(sp["X"], frisch["X"])
        art = "umskaliert" if pr["umskaliert"] else "komplett_neu" if pr["komplett_neu"] else "gleich"
        naht_alt = float(np.prod([kf for _, kf, _ in er])) if er else 1.0
        melde(name, art == erwartet and ap < 5e-7 and av < 5e-7 and not pr["naht_offen"],
              f"{'unverändert angehängt' if art == 'gleich' else 'ältere Kurse umgerechnet mit Faktor ' + format(list(pr['umskaliert'].values())[0], '.6f') if art == 'umskaliert' else 'komplett neu geladen'}; "
              f"größte Abweichung von einer frischen Komplett-Ladung: Kurse {ap:.1e}, Volumen {av:.1e}; früher wäre an der Naht ein Sprung um Faktor {naht_alt:.4g} geblieben")
    # ohne Ueberlappung: der alte Stand ist aelter als das Fenster
    sp, frisch, pr, _ = lauf(end, {"X": [(n - 60, 0.996, 1.0)]}, n - 80, n - 1)
    ap, av = abweichung(sp["X"], frisch["X"])
    melde("keine Überlappung (letzter Lauf vor 80 Handelstagen)", pr["komplett_neu"] == ["X"] and ap < 5e-7 and av < 5e-7, f"komplett neu geladen; Abweichung Kurse {ap:.1e}, Volumen {av:.1e}")
    # junger Wert: alles liegt im neuen Fenster
    jung = {"J": reihe(15, seed=3)}
    sp, frisch, pr, _ = lauf(jung, {"J": [(12, 0.5, 0.5)]}, 9, 14)
    ap, av = abweichung(sp["J"], frisch["J"])
    melde("junger Wert (10 Tage alt) mit Split 2:1", not pr["komplett_neu"] and not pr["naht_offen"] and ap < 5e-7 and av < 5e-7, f"vom neuen Abschnitt ganz ersetzt, ohne Komplett-Ladung; Abweichung Kurse {ap:.1e}")
    # fehlgeschlagenes Komplett-Laden: alter Stand bleibt Bit fuer Bit
    for name, extra in (("Komplett-Laden scheitert (Yahoo sperrt)", {"komplett_geht": False}), ("Komplett-Ladung kommt verkürzt (nur 100 Tage)", {"kuerzen": 100})):
        sp, frisch, pr, vorher = lauf(end, {"X": [(n - 6, 1 / 10, 1 / 10)]}, t1, t2, **extra)
        gleich = sp["X"].equals(vorher["X"])
        melde(name, gleich and "X" in pr["naht_offen"] and not pr["komplett_neu"], f"alter Stand unverändert ({len(sp['X'])} Zeilen, letzte {sp['X'].index[-1]:%Y-%m-%d}), nichts halb überschrieben; "
              f"gemeldet als naht_offen: {pr['naht_offen'].get('X', '')}")
    # mehrere Werte in einem Sammelabruf, je ein anderes Ereignis
    viele = {s: reihe(seed=i + 10) for i, s in enumerate("ABCD")}
    er = {"A": [], "B": [(n - 6, 0.996, 1.0)], "C": [(n - 6, 1 / 4, 1 / 4)], "D": [(n - 4, 5.0, 5.0)]}
    sp, frisch, pr, _ = lauf(viele, er, t1, t2)
    ab = {s: abweichung(sp[s], frisch[s]) for s in viele}
    melde("Sammelabruf mit vier Werten (nichts, Ausschüttung, Split 4:1, Zusammenlegung 1:5)",
          sorted(pr["umskaliert"]) == ["B"] and sorted(pr["komplett_neu"]) == ["C", "D"] and all(max(v) < 5e-7 for v in ab.values()),
          f"umgerechnet: {sorted(pr['umskaliert'])}, komplett neu: {sorted(pr['komplett_neu'])}, größte Abweichung {max(max(v) for v in ab.values()):.1e}")


def ganzer_lauf():
    """kurse.main() von vorn bis hinten in einem Wegwerf-Ordner (Yahoo nachgestellt): Kursdatei schreiben, nachladen, heilen, kurse_lauf.json."""
    import json
    import shutil
    import tempfile
    import time
    from pathlib import Path
    import einstellungen as E
    end = {s: reihe(seed=i + 20) for i, s in enumerate(["AA", "BB", "CC", "DD"])}
    n = len(end["AA"])
    er = {"AA": [], "BB": [(n - 6, 0.996, 1.0)], "CC": [(n - 6, 1 / 10, 1 / 10)], "DD": [(n - 6, 1 / 2, 1 / 2)]}
    tmp = Path(tempfile.mkdtemp(prefix="kurse_test_"))
    alt = (E.DATEN, kurse.DATEI, time.sleep)
    try:
        E.DATEN, kurse.DATEI, time.sleep = tmp, tmp / "kurse.parquet", lambda s: None
        kurse._SPEICHER = {s: stand(end[s], er[s], n - 12) for s in end}
        kurse.speichern_alle()                                   # die Kursdatei, wie sie der vorige Lauf hinterlassen hat
        kurse._SPEICHER = None
        heute = stand(end["AA"], [], n - 1).index[-1]

        def abruf(symbole, zeitraum):
            if zeitraum == "max" and "DD" in symbole:
                symbole = [s for s in symbole if s != "DD"]      # DD laesst sich nicht komplett laden
            teile = {s: (stand(end[s], er[s], n - 1).iloc[-FENSTER:] if zeitraum == "1mo" else stand(end[s], er[s], n - 1)) for s in symbole}
            return pd.concat(teile, axis=1)
        kurse.ABRUF = abruf
        kurse.main(list(end))
        lauf_ = json.loads((tmp / "kurse_lauf.json").read_text())
        kurse._SPEICHER = None
        datei = kurse.alle_laden()
        ab = {s: abweichung(datei[s], gespeichert(stand(end[s], er[s], n - 1))) for s in ("AA", "BB", "CC")}
        dd_alt = gespeichert(stand(end["DD"], er["DD"], n - 12))
        melde("ganzer Lauf kurse.main() im Wegwerf-Ordner", lauf_["umskaliert"] == 1 and lauf_["komplett_neu"] == 1 and lauf_["naht_offen"] == ["DD"]
              and all(max(v) < 5e-7 for v in ab.values()) and datei["DD"].equals(dd_alt),
              f"kurse_lauf.json: umskaliert {lauf_['umskaliert']}, komplett_neu {lauf_['komplett_neu']}, naht_offen {lauf_['naht_offen']}; Kursdatei danach: AA/BB/CC wie frisch geladen "
              f"(Abweichung {max(max(v) for v in ab.values()):.1e}), DD unverändert auf altem Stand ({len(datei['DD'])} Zeilen)")
    finally:
        E.DATEN, kurse.DATEI, time.sleep = alt
        kurse._SPEICHER, kurse.ABRUF = None, None
        shutil.rmtree(tmp, ignore_errors=True)


def echt():
    """Fuenf Werte mit bekanntem Split: Geschichte auf den Stand VOR dem Split zurueckschneiden (alte Bereinigung), dann nachladen."""
    import pyarrow.parquet as pq
    import einstellungen as E
    import os
    from pathlib import Path
    datei = Path(os.environ.get("BOT_DATEN", E.DATEN)) / "kurse.parquet"
    t = pq.read_table(datei, filters=[("s", "in", list(SPLITS_ECHT))]).to_pandas()            # nur lesen
    echt_reihe = {str(s): g.set_index("datum")[kurse.SPALTEN].astype("float64") for s, g in t.groupby("s", observed=True)}
    for d in echt_reihe.values():
        d.index = pd.DatetimeIndex(d.index).as_unit("ns")
    vor = {}
    for s, (tag, r) in SPLITS_ECHT.items():
        d = echt_reihe[s][echt_reihe[s].index < tag].copy()
        d[kurse.PREISE] *= r                                   # Stand vor dem Split: Kurse r-mal so hoch, Volumen ein r-tel
        d["Volume"] /= r
        vor[s] = gespeichert(d)
    # (a) ohne Netz: Lauf am zweiten Tag nach dem Split, Yahoo nachgestellt mit den echten Kursen
    for s, (tag, r) in SPLITS_ECHT.items():
        bis = echt_reihe[s].index[echt_reihe[s].index.searchsorted(pd.Timestamp(tag)) + 1]
        ziel = echt_reihe[s][echt_reihe[s].index <= bis]
        kurse._SPEICHER = {s: vor[s].copy()}
        for k in kurse._LAUF:
            kurse._LAUF[k].clear()
        kurse.ABRUF = lambda symbole, zeitraum, ziel=ziel: ziel.iloc[-FENSTER:] if zeitraum == "1mo" else ziel
        art, f, grund = kurse.naht(vor[s], ziel.iloc[-FENSTER:])
        angehaengt = pd.concat([vor[s][vor[s].index < ziel.index[-FENSTER]], ziel.iloc[-FENSTER:]])
        sprung = float(angehaengt["Close"].pct_change().abs().max())
        kurse.lade_stapel([s], "1mo")
        import time
        schlaf, time.sleep = time.sleep, lambda x: None
        try:
            kurse.naehte_heilen()
        finally:
            time.sleep = schlaf
        ap, av = abweichung(gespeichert(kurse._SPEICHER[s]), gespeichert(ziel))
        geheilt = float(kurse._SPEICHER[s]["Close"].pct_change().abs().loc[ziel.index[-FENSTER - 3]:].max())
        melde(f"echt, nachgestellt: {s} Split {r}:1 am {tag}", art == "komplett" and ap < 5e-7 and av < 5e-7,
              f"erkannt als „{grund}“; früheres Anhängen: größter Tagessprung {sprung * 100:.0f} %; nach der Heilung größter Tagessprung rund um die Naht {geheilt * 100:.1f} %, "
              f"Abweichung von der echten Reihe {ap:.1e}")
    # (b) mit Netz: der Stand vor dem Split gegen Yahoo von heute (zwei Abrufe)
    kurse._SPEICHER = {s: d.copy() for s, d in vor.items()}
    for k in kurse._LAUF:
        kurse._LAUF[k].clear()
    kurse.ABRUF = None
    kurse.lade_stapel(list(vor), "1mo")
    noetig = dict(kurse._LAUF["komplett_noetig"])
    kurse.naehte_heilen()
    for s, (tag, r) in SPLITS_ECHT.items():
        neu, lokal = kurse._SPEICHER[s], echt_reihe[s]
        gem = neu.index.intersection(lokal.index)
        v = (neu["Close"].reindex(gem) / lokal["Close"].reindex(gem))
        f = float(v.median())
        melde(f"echt, Yahoo heute: {s}", s in kurse._LAUF["komplett_neu"] and float((v / f - 1).abs().max()) < 2e-3,
              f"vorgemerkt wegen „{noetig.get(s, '')[:60]}“, komplett neu geladen: {len(neu)} Zeilen {neu.index[0]:%Y-%m-%d} bis {neu.index[-1]:%Y-%m-%d}; gegen die lokale Kursdatei "
              f"an {len(gem)} gemeinsamen Tagen Faktor {f:.6f} (Ausschüttungen seit dem lokalen Stand), größte Abweichung davon {float((v / f - 1).abs().max()):.1e}; "
              f"größter Tagessprung der geheilten Reihe {float(neu['Close'].pct_change().abs().max()) * 100:.0f} %")


if __name__ == "__main__":
    ohne_netz()
    ganzer_lauf()
    if "--echt" in sys.argv:
        echt()
    print(f"\n{sum(ERGEBNIS)} von {len(ERGEBNIS)} Tests bestanden")
    sys.exit(0 if all(ERGEBNIS) else 1)
