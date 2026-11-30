"""Tests des Bot-Papier-Depots (bot_depot.py, bot_tagebuch_pruefung.py). Jeder Test rechnet wirklich und nennt Zahlen.

  1. Gleichlauf mit der Rueckrechnung: Die Vorwaerts-Maschine laeuft ueber 2025/2026 Tag fuer Tag als EINZELNE Laeufe
     (jeder Lauf liest den Stand aus dem Tagebuch) – im Rueckrechnungs-Modus muss dieselbe Kurve herauskommen wie in der
     Forschungs-Rechnung. Danach dieselbe Strecke mit den Korrekturen des Vorwaerts-Betriebs, zur Einordnung.
  2. Idempotenz: Ein zweiter Lauf am selben Tag aendert nichts.
  3. Nachholen: Ein einziger Lauf ueber viele ausgefallene Tage ergibt dieselben Tagesstaende wie taegliche Laeufe.
  4. Kein Zukunftswissen: Mit Kursen, die am Stichtag abgeschnitten sind, kommen dieselben Tagesstaende heraus.
  5. Tagebuch-Schutz: veraenderte, geloeschte, ueberschriebene oder rueckdatierte Eintraege werden erkannt bzw. verweigert.
  6. Werte ohne Kurs: nach 5 Handelstagen ohne Kurs wird ausgebucht.
  7. Warten auf vollstaendige Kurse: ein Tag mit fehlendem Kurs wird erst nach 3 Handelstagen gerechnet.
  8. Start: Uebernahme des Stands vom letzten regulaeren Entscheidungstag, der Starttag selbst ist keiner.
  9. Eine Aktiengattung je Firma (GOOG/GOOGL).

Test 1 braucht die Zusatzdaten der Forschung (BOT_ZUSATZ: Kurse frueherer Mitglieder, Nasdaq-100-Historie); fehlen sie, wird er
uebersprungen und das gemeldet. Geschrieben wird nur in einen Wegwerf-Ordner.

Aufruf: python bot_test.py
"""
import copy
import hashlib
import json
import shutil
import sys
import tempfile
import time
from pathlib import Path

import numpy as np
import pandas as pd

import bot
import bot_depot as D
import bot_tagebuch_pruefung as TP

START = "2025-01-31"          # Freitag UND Monatsende: in beiden Rechnungen ein regulaerer Entscheidungstag
STILL = lambda *a, **k: None
FAMILIE = {"staerkste5": "A-beides", "hebel": "C-N100-halb", "schutz": "B-QQQ"}
ERGEBNIS = []


def melde(name: str, ok: bool, text: str):
    ERGEBNIS.append(ok)
    print(f"[{'OK    ' if ok else 'FEHLER'}] {name}: {text}")


def ordner_summe(ordner: Path) -> str:
    return hashlib.sha256(b"".join(f.name.encode() + f.read_bytes() for f in sorted(ordner.glob("*.json")))).hexdigest()


def ohne_zeit(tag: dict) -> dict:
    return {k: v for k, v in tag.items() if k not in ("erstellt", "vorgaenger")}


def mit_luecke(k: D.Kurse, s: str, ab: int, bis: int | None = None) -> D.Kurse:
    """Kopie der Kurse, in der Wert s von Tag ab (bis Tag bis) keine Kurse hat."""
    n = copy.copy(k)
    n.O, n.C = k.O.copy(), k.C.copy()
    j = k.spalte[s]
    n.O[ab:bis, j] = np.nan
    n.C[ab:bis, j] = np.nan
    n.CF = pd.DataFrame(n.C).ffill().values
    n.fehlt = np.zeros_like(k.fehlt)
    leer = np.isnan(n.C)
    for i in range(1, len(n.kal)):
        n.fehlt[i] = np.where(leer[i], n.fehlt[i - 1] + 1, 0)
    return n


def main() -> int:
    t0 = time.time()
    tmp = Path(tempfile.mkdtemp(prefix="bot_test_"))
    try:
        D.TAGEBUCH = tmp / "leer"
        k, folge, gesperrt = D.lade_kurse()
        ende = k.tag(len(k.kal) - 1)
        s_i = k.index_von(START)
        tage = [k.tag(i) for i in range(s_i, len(k.kal))]

        # ---------- 1. Gleichlauf mit der Rueckrechnung (taegliche Einzellaeufe aus dem Tagebuch)
        try:
            import bot_forschung as F
            fest = json.loads(F.FESTGELEGT.read_text())["festgelegt"]
            roh = F.daten()
            m = bot.Markt(roh)
            info = {s: {"name": v["name"], "branche": v["branche"], "art": v["art"]} for s, v in roh["info"].items()}
            kr = D.Kurse(info, [s for s in info if s in m.spalte])
            damals = lambda i: m.mitglieder("etf+btc+n100pit", i)
            D.TAGEBUCH = tmp / "taeglich_rueckrechnung"
            for tag in tage:
                D.fortschreiben(bis=tag, start=START, k=kr, folge=damals, protokoll=STILL, korrekturen=False)
            buch = D.alle_tage()
            for regel, name in FAMILIE.items():
                alt = F.fahre(m, F.ziele(m, name, fest[name]["einstellung"], START), START)["eq"]
                neu = pd.Series([t["regeln"][regel]["wert"] for t in buch], index=alt.index)
                abw = float((neu / alt - 1).abs().max())
                melde(f"1 Gleichlauf {regel}", abw < 1e-9, f"{len(buch) - 1} Handelstage als Einzelläufe {START} bis {ende}: Endwert Vorwärts-Maschine {neu.iloc[-1]:,.2f}, "
                      f"Forschungs-Rechnung {alt.iloc[-1]:,.2f}, größte Abweichung {abw:.1e}")
            # zur Einordnung: dieselbe Strecke mit den Korrekturen und der heutigen Werteliste
            for regel in FAMILIE:
                mitk = D.verlauf(k, regel, START, folge=folge, korrekturen=True)
                ohne = [t["regeln"][regel]["wert"] for t in buch]
                print(f"         Einordnung {regel}: mit Korrekturen des Vorwärts-Betriebs (Start-Übernahme, eine Gattung je Firma, Ausbuchen ohne Kurs, HEUTIGE Mitgliederliste) "
                      f"Endwert {mitk[-1]['wert']:,.2f} gegen {ohne[-1]:,.2f} in der Rückrechnungs-Fassung ({(mitk[-1]['wert'] / ohne[-1] - 1) * 100:+.2f} %)")
        except (FileNotFoundError, KeyError) as ex:
            melde("1 Gleichlauf", False, f"übersprungen – Zusatzdaten der Forschung fehlen ({ex})")

        # ---------- 2. und 3. Idempotenz und Nachholen (Vorwaerts-Fassung mit allen Korrekturen)
        start2 = "2026-03-10"                       # Dienstag mitten im Monat
        tage2 = [k.tag(i) for i in range(k.index_von(start2), len(k.kal))]
        D.TAGEBUCH = tmp / "taeglich"
        for tag in tage2:
            D.fortschreiben(bis=tag, start=start2, k=k, folge=folge, protokoll=STILL)
        taeglich = D.alle_tage()
        vorher = ordner_summe(D.TAGEBUCH)
        getan = [D.fortschreiben(bis=tage2[-1], k=k, folge=folge, protokoll=STILL) for _ in range(3)]
        melde("2 Idempotenz", ordner_summe(D.TAGEBUCH) == vorher and all(not g["tage"] and not g["neu_gestartet"] for g in getan),
              f"{len(taeglich)} Tagebuch-Dateien, drei weitere Läufe am selben Tag: 0 neue Buchungen, Prüfsumme des Ordners unverändert")
        D.TAGEBUCH = tmp / "nachholen"
        D.fortschreiben(bis=tage2[0], start=start2, k=k, folge=folge, protokoll=STILL)
        g = D.fortschreiben(bis=tage2[-1], k=k, folge=folge, protokoll=STILL)
        nach = D.alle_tage()
        gleich = len(nach) == len(taeglich) and all(ohne_zeit(a) == ohne_zeit(b) for a, b in zip(nach, taeglich))
        melde("3 Nachholen", gleich, f"ein Lauf holt {len(g['tage'])} ausgefallene Handelstage nach; alle {len(nach)} Tagesstände stimmen mit den täglichen Läufen überein "
              f"(Endwerte {', '.join(f'{r} {nach[-1]['regeln'][r]['wert']:,.2f}' for r in D.REGELN)})")

        # ---------- 4. Kein Zukunftswissen
        ok, n = True, 0
        for stich in ("2026-06-18", "2026-07-31", "2026-10-14"):
            _, f2, _ = D.universum()
            kk = D.Kurse(k.info, k.sym, bis=stich)
            for regel in D.REGELN:
                a = D.verlauf(kk, regel, start2, folge=f2)
                b = D.verlauf(k, regel, start2, bis=stich, folge=folge)
                ok &= a == b
                n += len(a)
        melde("4 Kein Zukunftswissen", ok, f"Kurse an 3 Stichtagen abgeschnitten und neu gerechnet: {n} Tagesstände (alle drei Regeln) exakt gleich wie mit vollständigen Kursen")

        # ---------- 5. Tagebuch-Schutz
        fehler0 = TP.pruefe(tmp / "taeglich", mit_git=False)
        befunde = []
        for art in ("veraendert", "geloescht", "eingeschoben"):
            kopie = tmp / f"schutz_{art}"
            shutil.copytree(tmp / "taeglich", kopie)
            dateien = sorted(kopie.glob("*.json"))
            if art == "veraendert":
                d = json.loads(dateien[5].read_text())
                d["regeln"]["schutz"]["wert"] += 1000
                d["regeln"]["schutz"]["bar"] += 1000
                dateien[5].write_text(json.dumps(d, ensure_ascii=False, separators=(",", ":")))
            elif art == "geloescht":
                dateien[7].unlink()
            else:
                d = json.loads(dateien[9].read_text())
                d["tag"] = "2026-03-22"                 # Sonntag: ein Tag, den es im Tagebuch nicht gibt
                (kopie / "2026-03-22.json").write_text(json.dumps(d, ensure_ascii=False, separators=(",", ":")))
            befunde.append((art, len(TP.pruefe(kopie, mit_git=False))))
        D.TAGEBUCH = tmp / "taeglich"
        verweigert = 0
        for tag in (taeglich[-1]["tag"], taeglich[3]["tag"], "2026-03-22"):
            try:
                D._schreibe(dict(taeglich[-1]) | {"tag": tag})
            except (FileExistsError, RuntimeError):
                verweigert += 1
        melde("5 Tagebuch-Schutz", not fehler0 and all(n > 0 for _, n in befunde) and verweigert == 3 and ordner_summe(D.TAGEBUCH) == vorher,
              f"unverändertes Tagebuch: {len(fehler0)} Fehler; " + ", ".join(f"{a}: {n} Fehler gemeldet" for a, n in befunde) +
              f"; Überschreiben/Rückdatieren {verweigert} von 3 Mal verweigert, Tagebuch danach unverändert")

        # ---------- 6. Werte ohne Kurs
        i6 = k.index_von("2026-05-15")
        stand = next(t for t in taeglich if t["tag"] == "2026-05-15")["regeln"]["staerkste5"]
        wert = max(stand["positionen"], key=lambda p: p["wert"])["kuerzel"]
        kl = mit_luecke(k, wert, i6 + 1)
        d, raus = stand | {"tag": "2026-05-15"}, None
        for i in range(i6 + 1, i6 + 9):
            d = D.tagesschritt("staerkste5", d, kl, i, k.index_von(start2), folge)
            if raus is None and any(a["grund"].startswith("Kursende") for a in d["auftraege"]):
                raus = i - i6
        melde("6 Werte ohne Kurs", raus == D.OHNE_KURS_TAGE and wert not in [p["kuerzel"] for p in d["positionen"]],
              f"{wert} ab dem Folgetag ohne Kurs: ausgebucht am {raus}. Handelstag ohne Kurs zum letzten bekannten Kurs, danach nicht mehr im Depot")

        # ---------- 7. Warten auf vollstaendige Kurse
        L = k.index_von("2026-05-18")
        kw = mit_luecke(k, wert, L, L + 1)                    # genau ein Tag fehlt
        D.TAGEBUCH = tmp / "warten"
        D.fortschreiben(bis=start2, start=start2, k=kw, folge=folge, protokoll=STILL)
        D.fortschreiben(bis=k.tag(L - 1), k=kw, folge=folge, protokoll=STILL)
        a = D.fortschreiben(bis=k.tag(L), k=kw, folge=folge, protokoll=STILL)
        b = D.fortschreiben(bis=k.tag(L + 2), k=kw, folge=folge, protokoll=STILL)
        c = D.fortschreiben(bis=k.tag(L + 3), k=kw, folge=folge, protokoll=STILL)
        melde("7 Warten auf Kurse", a["wartet_auf_kurse"] == k.tag(L) and not a["tage"] and not b["tage"] and c["tage"][0] == k.tag(L) and len(c["tage"]) == 4,
              f"{wert} ohne Kurs am {k.tag(L)}: Lauf am selben und am 2. Folgetag bucht nichts (wartet), der Lauf am 3. Folgetag bucht {len(c['tage'])} Tage nach")

        # ---------- 8. Start-Uebernahme
        erster = taeglich[1]["regeln"]
        e = {r: erster[r].get("entscheidung") for r in D.REGELN}
        kein_extra = all("entscheidung" not in t["regeln"]["schutz"] for t in taeglich[2:] if not k.ist_me[k.index_von(t["tag"]) - 1])
        melde("8 Start-Übernahme", all(e[r] and e[r].get("uebernahme") for r in D.REGELN) and e["staerkste5"]["tag"] == "2026-03-06" and e["hebel"]["tag"] == "2026-02-27" and kein_extra,
              f"Start {start2} (Dienstag): Stärkste 5 übernimmt den Stand vom {e['staerkste5']['tag']} (letzter Wochenschluss), Hebel und Schutz vom {e['hebel']['tag']} "
              f"(letzter Monatsschluss); danach entscheidet Schutz nur noch nach Monatsschlüssen")

        # ---------- 9. Eine Aktiengattung je Firma
        gs = [g["kuerzel"] for g in gesperrt]
        melde("9 Eine Gattung je Firma", "GOOG" in gs and "GOOG" not in folge and "GOOGL" in folge, f"gesperrt: {', '.join(gs)}; GOOGL nimmt teil; Universum {len(folge)} Werte")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"\n{sum(ERGEBNIS)} von {len(ERGEBNIS)} Tests bestanden, {time.time() - t0:.0f} s")
    return 0 if all(ERGEBNIS) else 1


if __name__ == "__main__":
    sys.exit(main())
