"""Prueft das Bot-Tagebuch (daten/bot_tagebuch/) – laeuft im grossen Lauf VOR dem Sichern. Die Dateien werden NUR GELESEN.

Das Tagebuch des Papier-Depots darf nur wachsen: je Handelstag eine neue Datei, bestehende nie geaendert. Geprueft wird:
  1. Kette: Jede Datei nennt die Pruefsumme (SHA-256) ihrer Vorgaengerin. Wurde eine alte Datei veraendert, geloescht oder
     eine dazwischengeschoben, passt die Kette nicht mehr.
  2. Reihenfolge: Dateiname = Tag in der Datei, Tage streng aufsteigend, derselbe Starttag und dieselben eingefrorenen
     Regeln (Pruefsumme von bot_festgelegt.json) in allen Dateien.
  3. Rechnung: Depotwert = Cash + Summe der Positionen, kein negatives Cash, keine negativen Positionen.
  4. Git: Gegenueber dem letzten gesicherten Stand duerfen nur NEUE Dateien dazugekommen sein.
Bei einem Fehler endet das Programm mit Rueckgabewert 1 – der Lauf sichert das Tagebuch dann nicht (die Seite erscheint trotzdem).

Aufruf: python bot_tagebuch_pruefung.py [Ordner]
"""
import hashlib
import json
import subprocess
import sys
from pathlib import Path

import bot_depot as D


def pruefe(ordner: Path, mit_git: bool = True) -> list[str]:
    fehler = []
    dateien = sorted(ordner.glob("20??-??-??.json")) if ordner.exists() else []
    fremd = sorted(f.name for f in ordner.iterdir() if f not in dateien) if ordner.exists() else []
    if fremd:
        fehler.append(f"fremde Dateien im Tagebuch: {', '.join(fremd[:5])}")
    vor, start, regeln = None, None, None
    for f in dateien:
        roh = f.read_bytes()
        try:
            d = json.loads(roh)
        except Exception as ex:
            fehler.append(f"{f.name}: nicht lesbar ({ex.__class__.__name__})")
            vor = roh
            continue
        if d.get("tag") != f.stem:
            fehler.append(f"{f.name}: Tag in der Datei ist {d.get('tag')}")
        erwartet = None if vor is None else hashlib.sha256(vor).hexdigest()
        if d.get("vorgaenger") != erwartet:
            fehler.append(f"{f.name}: Kette gerissen – die Vorgänger-Datei wurde verändert, gelöscht oder eingeschoben")
        start = start or d.get("start")
        regeln = regeln or d.get("regeln_pruefsumme")
        if d.get("start") != start or d.get("regeln_pruefsumme") != regeln:
            fehler.append(f"{f.name}: anderer Starttag oder andere Regeln als am Anfang des Tagebuchs")
        if set(d.get("regeln", {})) != set(D.REGELN):
            fehler.append(f"{f.name}: Regeln fehlen oder sind unbekannt")
        for name, r in d.get("regeln", {}).items():
            summe = r["bar"] + sum(p["wert"] for p in r["positionen"])
            if abs(summe - r["wert"]) > 1e-6 * max(1.0, abs(r["wert"])):
                fehler.append(f"{f.name}: {name}: Depotwert passt nicht zu Cash und Positionen")
            if r["bar"] < -1e-6 or any(p["wert"] < 0 for p in r["positionen"]):
                fehler.append(f"{f.name}: {name}: negatives Cash oder negative Position")
        vor = roh
    if dateien and start != dateien[0].stem:
        fehler.append(f"erste Datei {dateien[0].name} ist nicht der Starttag {start} – der Anfang des Tagebuchs fehlt")
    if regeln is not None and regeln != D.regeln_pruefsumme():
        fehler.append("bot_festgelegt.json passt nicht mehr zu den Regeln, mit denen das Tagebuch begonnen wurde")
    if mit_git:
        try:
            aus = subprocess.run(["git", "status", "--porcelain", "--", str(ordner)], capture_output=True, text=True, timeout=30, cwd=ordner if ordner.exists() else None)
            if aus.returncode == 0:
                geaendert = [z for z in aus.stdout.splitlines() if z.strip() and not z.startswith("??")]
                if geaendert:
                    fehler.append("gegenüber dem gesicherten Stand verändert oder gelöscht: " + "; ".join(geaendert[:5]))
        except Exception:
            pass                                    # kein Git vorhanden (lokaler Test): die Kette prueft trotzdem
    return fehler


def main(argv: list[str]) -> int:
    ordner = Path(argv[0]) if argv else D.TAGEBUCH
    fehler = pruefe(ordner)
    n = len(list(ordner.glob("20??-??-??.json"))) if ordner.exists() else 0
    if fehler:
        print(f"Bot-Tagebuch: {n} Tage, {len(fehler)} FEHLER – wird nicht gesichert")
        for f in fehler[:20]:
            print("  " + f)
        return 1
    print(f"Bot-Tagebuch: {n} Tage, Kette und Rechnung in Ordnung")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
