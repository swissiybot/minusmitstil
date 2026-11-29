# Bot – Forschungsrunde 2: vorab festgeschrieben

Geschrieben und festgeschrieben am 29.11.2026, **bevor irgendeine Zahl der Prüfzeit gerechnet wurde**. Der Commit dieser Datei
ist der Beleg. Nach diesem Commit wird hier nichts mehr geändert; Ergebnisse stehen in eigenen Dateien.

Auftrag: eine Regel finden, die QQQ ehrlich schlägt – ohne Zukunftswissen, ohne Zurechtbiegen an den Daten, die später
als Beweis dienen, ohne verschwiegene Fehlversuche. Besteht nichts die Prüfung, ist das das Ergebnis.

## 1. Lernzeit und Prüfzeit

| | Zeitraum | Zweck |
|---|---|---|
| Lernzeit | bis 30.12.2016 (letzter Handelstag 2016) | alles Suchen, Vergleichen, Einstellen |
| Prüfzeit | Start 30.12.2016 (Schluss), erste Ausführung 03.01.2017, bis 20.11.2026 | je Familie genau EIN Lauf mit der festgeschriebenen Einstellung |

- Beginn der Lernzeit: Familien B, C, D, F ab 30.06.2000 (QQQ gibt es seit 03/1999, ein Jahr Vorlauf fürs Momentum);
  Familien A und E ab 31.01.2008 (die Nasdaq-100-Mitgliedschaft je Zeitpunkt reicht bis 02/2007 zurück, HYG gibt es seit 04/2007).
- Technische Absicherung: Der Such-Lauf (`python bot_forschung.py lernen`) liest alle Daten mit `bot.rohdaten(bis="2016-12-30")`
  – Kurse, Marktbreite, FRED-Reihen und Handelskalender werden beim Einlesen abgeschnitten; spätere Daten sind in diesem
  Programm gar nicht im Speicher. Er schreibt die gewählte Einstellung je Familie nach `bot_festgelegt.json`. Diese Datei
  wird in einem eigenen Commit festgeschrieben, bevor der Prüf-Lauf (`python bot_forschung.py pruefen`) startet. Der Prüf-Lauf
  liest nur diese Datei, rechnet jede Familie einmal und weigert sich, ein zweites Mal zu laufen.

## 2. Gemeinsame Ausführung (für alle Familien gleich, nicht einstellbar)

- Nur Long und Cash. Entscheidung zum Schluss des letzten Handelstags der Woche bzw. des Monats, Ausführung zum
  Eröffnungskurs des nächsten Handelstags, 0,10 % Kosten je Kauf und je Verkauf, Cash zum Geldmarktzins TB3MS.
- Umgeschichtet wird auf Ziel-Gewichte. Aufträge unter 1 Prozentpunkt des Depots werden nicht ausgeführt (außer ein Wert
  wird ganz verkauft). Erst Verkäufe, dann Käufe.
- Kurse wie bisher (Yahoo, um Splits und Dividenden bereinigt). Regime-Signale (a) Trend, (b) Breite, (c) Kredit,
  (d) Zins-Schock, (e) Arbeitsmarkt genau wie in `bot.py` festgelegt, samt Veröffentlichungs-Verzug. Fehlt ein Signal
  (Breite vor 2000, Kredit vor 2008, Aufschlag vor 2024), zählt es als nicht negativ.
- Regime-Varianten (Ziel-Quote):
  - `keins`: immer 100 %
  - `trend`: Signal (a) negativ → 0 %, sonst 100 %
  - `trend_breite`: 0 negative von (a),(b) → 100 %, 1 → 50 %, 2 → 0 %
  - `trend_breite_kredit`: 0 negative von (a),(b),(c) → 100 %, 1 → 70 %, 2 → 35 %, 3 → 0 %
  - `fuenf_ohne`: alle fünf, 100/70/35/15/0 % wie in Schritt 1, ohne Wiedereinstiegs-Stufen
  - `fuenf`: alle fünf mit Wiedereinstieg in drei Stufen, genau wie in Schritt 1
- Grenzen wie bisher: höchstens 15 % je Einzelaktie und für Bitcoin, höchstens 35 % je Branche (ETFs: je Art laut Werteliste).
- Qualität, Nachrichten-Stimmung und Quartalszahlen-Sperre kommen nicht vor (nicht rückrechenbar). Die Ampel wird nicht verändert
  (und in dieser Runde nicht verwendet).

## 3. Regel-Familien und Raster

Reihenfolge im Raster = von einfach nach weniger einfach (für die Regel „bei Gleichstand die einfachere“).
Verschachtelung der Reihenfolge: A zuerst Regime, dann Takt, dann Maß, dann N · B und C zuerst Regime, dann Takt ·
D zuerst L, dann K · F zuerst Trend-Filter, dann W, dann Ziel – jeweils in der unten genannten Abfolge der Werte.

### A – Momentum-Auswahl, voll investiert, mit Regime-Quote (3 Unterfamilien, je 36 Einstellungen)
Die besten N Werte nach 12-1-Momentum (252 Handelstage ohne die letzten 21). Ein gehaltener Wert bleibt, solange er unter
den besten 2·N ist (Rang-Hysterese); frei werdende Plätze füllen die Bestplatzierten. Keine Stopps, keine Zeit-Stopps.
Die Ziel-Quote des Regimes wird gleichmäßig auf die Auswahl verteilt; was an einer Grenze (15 % / 35 %) hängen bleibt, geht an
die übrigen Werte der Auswahl, erst der Rest bleibt Cash.
- Unterfamilien (Universum): **A-ETF** = ETFs/Makro mit Bitcoin · **A-N100** = Nasdaq-100 mit den Mitgliedern von damals ·
  **A-beides**.
- Raster: N ∈ {5, 10, 20} × Takt ∈ {Monat, Woche} × Maß ∈ {12-1-Rendite, 12-1-Rendite geteilt durch Schwankung} ×
  Regime ∈ {keins, trend, fuenf} = 36.

### B – einfacher Regime-Schalter auf den Index (2 Unterfamilien, je 10)
Den Index mit der Ziel-Quote halten, Rest Cash. **B-QQQ**, **B-SPY**.
- Raster: Regime ∈ {trend, trend_breite, trend_breite_kredit, fuenf_ohne, fuenf} × Takt ∈ {Woche, Monat} = 10.

### C – Hebel im guten Regime (4 Unterfamilien, je 10)
Ziel-Quote 100 % → 2x-Produkt; Quote von 50 % bis unter 100 % → einfacher Index zu 100 %; darunter Cash.
**C-N100-voll** (QLD/QQQ), **C-SP-voll** (SSO/SPY); vorsichtige Fassungen **C-N100-halb**, **C-SP-halb**: bei Quote 100 %
nur 50 % im 2x-Produkt und 50 % im einfachen Index.
- Raster: wie B (5 Regime × 2 Takte) = 10.
- Kurse: QLD und SSO echt ab 21.06.2006 (Yahoo). Davor Nachbau mit der Formel und den Kosten aus `hebel_nachbau.py`
  (2 × Tagesrendite von QQQ bzw. SPY − Tagesgeldzins DFF − laufende Kosten 0,89 % bzw. 0,84 %), am ersten echten Tag
  angeschlossen. Eröffnungskurs im Nachbau: Vortagesschluss × (1 + 2 × Bewegung des Basis-ETF bis zu dessen Eröffnung).
  Der Nachbau wird gegen die echten Kurse geprüft (Abweichung pro Jahr, Gleichlauf) und im Bericht als Nachbau gekennzeichnet.

### D – Klassen-Wechsel / Dual Momentum (9)
Töpfe: QQQ, SPY, EFA (Welt ohne USA), GLD, TLT, Bitcoin (sobald ein Jahr Geschichte da ist; höchstens 15 %).
Zum Monatsschluss die K stärksten Töpfe nach Rendite der letzten L Handelstage; jeder bekommt 1/K, aber nur wenn seine
eigene Rendite über L positiv ist – sonst bleibt sein Anteil Cash.
- Raster: L ∈ {252, 126, 63} × K ∈ {1, 2, 3} = 9.

### E – Kombination (1, keine Suche)
Die in der Lernzeit beste Einstellung aus A (über alle drei Unterfamilien nach dem Auswahlmaß) – und zusätzlich im guten
Regime ein 2x-Anteil: Steht die Quote der Regel `fuenf` (im Takt der A-Einstellung) auf 100 %, gilt 70 % A-Gewichte + 30 % QLD;
sonst die A-Gewichte unverändert. Anteile 70/30 hiermit fest.

### F – eigene Familie: Schwankungs-Steuerung des Nasdaq-100 (12)
Begründung: Schwankung tritt gehäuft auf; in ruhigen Phasen mehr, in unruhigen weniger zu halten ist ein bekanntes,
einfaches Verfahren, das anders arbeitet als C (dort entscheidet das Regime, hier die gemessene Schwankung).
Wöchentlich: s = Schwankung der QQQ-Tagesrenditen der letzten W Handelstage (aufs Jahr gerechnet); Ziel-Engagement
x = min(2, Ziel / s). x ≤ 1: x in QQQ, Rest Cash. x > 1: (x − 1) in QLD, (2 − x) in QQQ. Mit Trend-Filter: ist Signal (a)
negativ, x = 0.
- Raster: Ziel ∈ {15 %, 20 %, 25 %} × W ∈ {60, 20} × Trend-Filter ∈ {nein, ja} = 12.

Eine zweite eigene Familie gibt es nicht.

**Zahl der Einstellungen in der Lernzeit: 3·36 + 2·10 + 4·10 + 9 + 1 + 12 = 190.**
**Zahl der Läufe in der Prüfzeit: 12** (A-ETF, A-N100, A-beides, B-QQQ, B-SPY, C-N100-voll, C-N100-halb, C-SP-voll,
C-SP-halb, D, E, F) – jede mit genau einer Einstellung, alle werden berichtet.

## 4. Auswahlmaß in der Lernzeit

Je Unterfamilie: höchste Rendite pro Jahr (nach Kosten) unter den Einstellungen, deren größter Rückgang in der Lernzeit
nicht größer ist als der von „QQQ kaufen und halten“ im selben Zeitraum. Gleichstand = Rendite höchstens 0,5 Prozentpunkte
unter der besten zulässigen; dann gewinnt die im Raster früher stehende (einfachere) Einstellung. Ist keine Einstellung
zulässig, gilt die mit dem kleinsten Rückgang.

## 5. Erfolgskriterien in der Prüfzeit (nach Kosten, gegen QQQ kaufen und halten im selben Zeitraum)

- **Hauptziel:** Rendite pro Jahr über QQQ UND größter Rückgang nicht größer als beim QQQ.
- **Nebenziel** (nur wenn das Hauptziel verfehlt wird): Sharpe über QQQ UND Rendite mindestens QQQ minus 2 Prozentpunkte.

## 6. Härtetests (nur für Familien, die Haupt- oder Nebenziel erreichen; nur zur Einordnung, keine Neuauswahl)

(a) Nachbar-Einstellungen in der Prüfzeit (das ganze Raster der Unterfamilie) · (b) 500 Zufalls-Depots: gleiche
Entscheidungstage, gleich viele Werte aus demselben Universum, gleiche Quote und Grenzen, je Entscheidung gleich viele
Wechsel wie die Regel – Rang der Regel · (c) Kosten 0,30 % · (d) Ausführung einen Handelstag später · (e) Teilzeiträume
2017–2019, 2020–2021, 2022, 2023–2026 gegen QQQ · (f) mit/ohne Bitcoin · (g) Aktien: heutige Mitglieder gegen Mitglieder
damals, dazu der Abstand der Kontrolle „heutige Mitglieder halten“ zu QQQ als Maß der Verzerrung · (h) Hebel: schlechtester
Monat, längste Zeit unter dem alten Höchststand, 2000–2002 und 2008 (Nachbau), 2020 und 2022 (echt).

## 7. Vorbelastung – ehrlich

Die Prüfzeit ist nicht unberührt. Aus Schritt 1 kennen wir Ergebnisse für 2015–2026:
- „Nur Momentum, beste 8“ lag hoch (mit den Mitgliedern von damals 18,7 % p.a. gegen QQQ 16,9 %, bei −56 % Rückgang;
  mit heutigen Mitgliedern 42 %). **Familie A ist dadurch am stärksten vorbelastet** – ihre Bauart (Momentum ohne Stopps)
  wurde gewählt, weil diese Kontrolle gut aussah. Familie E erbt das.
- Der Regime-Schalter auf QQQ lag deutlich unter QQQ (10,3 % p.a.). Für B ist also eher ein Scheitern bekannt.
- Dass QQQ 2015–2026 sehr stark lief (16,9 % p.a.), ist bekannt; das macht Hebel-Familien (C, E, F) im Nachhinein attraktiv.
  Auch das ist Vorwissen.
- Die Aktien-Universen bleiben unvollständig (frühere Mitglieder ohne Kursreihe fehlen: 2017 etwa 21 von 104, 2020 etwa 11,
  2023 etwa 6).
- Bei 12 Prüf-Läufen besteht schon durch Zufall eine merkliche Chance, dass einer ein Ziel erreicht.
