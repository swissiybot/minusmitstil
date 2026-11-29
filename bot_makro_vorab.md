# Bot – Makro-Prüfung in drei Stufen: vorab festgeschrieben

Geschrieben am 29.11.2026, **bevor irgendein Ergebnis dieser Prüfung gerechnet wurde** (auch Stufe 3 steht schon hier,
damit ihre Regel nicht nach Sicht von Stufe 1 und 2 gebaut wird). Der Commit dieser Datei ist der Beleg; danach wird sie
nicht mehr geändert. Bis hierher wurde nur geprüft, welche Daten es gibt (Beginn, Frequenz, letzter Wert).

Marcs Behauptung: Man kann Wahrscheinlichkeiten für Zinsen und Arbeitslosigkeit ausrechnen (Stufe 1), sehen, wie der
Markt früher in solchen Lagen reagiert hat (Stufe 2), und darauf reagieren (Stufe 3).

## Daten

- **Markt:** S&P 500 täglich aus der Kursdatei (`^GSPC`, Kursindex ab 30.12.1927). Gesamtertrag: ab 04.01.1988 die
  Tagesrenditen von `^SP500TR`; davor Kursrendite plus Dividende nach Shiller (`daten/shiller/ie_data.xls`, Spalte D =
  Jahresdividende je Indexanteil; je Monat D/12 geteilt durch den Schluss des Vormonats, gleichmäßig auf die Handelstage
  verteilt). Der Nachbau wird 1988–2026 gegen `^SP500TR` geprüft. Nasdaq (nur informativ): `^IXIC` ohne Dividenden ab
  02/1971, ab 10.03.1999 QQQ mit Dividenden.
- **Makro (FRED, ohne Schlüssel):** UNRATE (ab 1948), FEDFUNDS (ab 07/1954), TB3MS (ab 1934), GS10 (ab 04/1953),
  CPIAUCSL (ab 1947), INDPRO (ab 1919), BAA und AAA (ab 1919), ICSA (wöchentlich ab 1967), PAYEMS (ab 1939, nur geladen),
  USREC (nur zur Beschreibung, nie als Signal).
- **Wissen am Monatsende M** (Entscheidungszeitpunkt = Schluss des letzten Handelstags):
  Zinsen GS10, TB3MS, FEDFUNDS, BAA, AAA: Monatsschnitt von M (täglich beobachtbar, nie revidiert).
  UNRATE, CPIAUCSL, INDPRO: Wert des Vormonats M−1 (wird in M veröffentlicht).
  ICSA: nur Wochen, deren Samstag mindestens 5 Tage vor dem Monatsende liegt (Veröffentlichung am Donnerstag danach);
  Stand = Schnitt der letzten 4 solchen Wochen.
- **Revisionen** können nicht herausgerechnet werden (nur heutiger Stand). Stark revidiert: INDPRO, PAYEMS, ICSA
  (Saisonbereinigung). Kaum revidiert: UNRATE (nur Saisonfaktoren), CPI (saisonbereinigt: jährlich leicht), Zinsen und
  Kurse gar nicht. Die Hauptaussagen stützen sich deshalb auf das Modell „Kern“ (unten), das INDPRO und ICSA nicht enthält.

## Erklärende Größen (alle mit dem Wissen von M)

| | Größe | ab |
|---|---|---|
| f1 | Zinskurve = GS10 − TB3MS | 04/1953 |
| f2 | Sahm-Wert = 3-Monats-Schnitt UNRATE − Tief der 3-Monats-Schnitte der 12 Monate davor | 1949 |
| f3 | Leitzins-Änderung = FEDFUNDS(M) − FEDFUNDS(M−6) | 01/1955 |
| f4 | Inflation = 12-Monats-Rate des CPI in % | 1948 |
| f5 | Kreditaufschlag-Abweichung = (BAA − AAA) minus sein Schnitt der 12 Monate davor | 1920 |
| f6 | Industrieproduktion: Wachstum über 6 Monate | 1919 |
| f7 | Erstanträge: Stand gegen den Stand vor 26 Wochen | 07/1967 |

Modell **„Kern“ = f1–f5** (Hauptaussage, ab 01/1955). Zusatz **„Kern+“ = f1–f7** (ab 07/1967) – nur als zweite Zeile.

## Modell und Prüfweise (für Stufe 1 und Stufe 3 gleich)

Logistische Regression, Größen mit Mittel und Streuung der Lern-Daten normiert, Ridge-Strafe 1 auf die normierten
Koeffizienten. Fortlaufend: Die Vorhersagen eines Kalenderjahrs J kommen aus einem Modell, das nur Monate kennt, deren
Ergebnis bis Ende J−1 feststand (Monat + Vorhersage-Zeitraum, bei UNRATE plus ein Monat Veröffentlichung). Erste
Vorhersagen: 1970 („Kern“), 1983 („Kern+“). Grundquote zum Vergleich: bisherige Häufigkeit des Ereignisses in denselben
Lern-Daten.

## Stufe 1 – fünf Vorhersagen

- **A:** Arbeitslosenquote 12 Monate nach dem letzten bekannten Wert um mindestens 0,5 Punkte höher.
- **B1 / B2:** Leitzins in 6 / 12 Monaten mindestens 0,5 Punkte tiefer. **B3 / B4:** … mindestens 0,5 Punkte höher.

Maß: Brier-Wert des Modells gegen den der Grundquote; Güte = 1 − Brier(Modell)/Brier(Grundquote). Unsicherheit: 2000
Ziehungen ganzer Kalenderjahre mit Zurücklegen, 90-%-Spanne. **„Besser als die Grundquote“ heißt: die ganze Spanne liegt
über 0.** Kalibrierung in den Klassen 0–10, 10–25, 25–50, 50–75, 75–100 %. Zahl unabhängiger Phasen = zusammenhängende
Ereignis-Monate, Lücken unter 6 Monaten zusammengefasst.

## Stufe 2 – Lagen und Marktreaktion

Lagen (Monat für Monat, Wissen von M):
L1 Zinskurve invertiert (f1 < 0) · L2 Sahm ≥ 0,5 · L3 Erstanträge mindestens 15 % über dem Stand vor 26 Wochen ·
L4 Leitzins in 6 Monaten um mindestens 1 Punkt gestiegen · L5 … um mindestens 1 Punkt gesunken ·
L6 10-jährige Rendite in 3 Monaten um mindestens 0,75 Punkte gestiegen · L7 Kreditaufschlag über seinem 12-Monats-Schnitt
(f5 > 0) · L8 Inflation mindestens 1 Punkt höher als vor 12 Monaten · L9 (zum Vergleich) S&P 500 unter seiner
10-Monats-Linie · L10–L12 Vorhersage A niedrig (< 15 %), mittel (15–40 %), hoch (≥ 40 %) · L13–L15 Vorhersage B2 ebenso.

Je Lage, ab frühester Verfügbarkeit, neben „alle Monate im selben Zeitraum“: Rendite des S&P 500 (mit Dividenden,
Monatsende zu Monatsende) über die nächsten 3, 6, 12 Monate (Mittel; für 12 Monate auch Median und Anteil „höher“),
Anteil mit Rückgang von mindestens 20 % binnen 12 Monaten (tiefster Tagesschluss der folgenden 12 Monate mindestens 20 %
unter dem Stand am Monatsende), und die Rendite der 6 Monate DAVOR. Dazu je Phase (Lücken unter 6 Monaten
zusammengefasst) am ersten Monat: Rendite 6 Monate davor und 6 / 12 Monate danach.
Unsicherheit: Block-Bootstrap (Blöcke von 24 Monaten, 2000 Ziehungen) für den Unterschied der 12-Monats-Rendite „Lage
minus alle Monate“, 90-%-Spanne. Stabilität: derselbe Unterschied getrennt bis 12/1989 und ab 01/1990.
**„Verlässlich abweichend“ heißt: die Spanne schließt 0 aus UND das Vorzeichen ist in beiden Hälften gleich.**

## Stufe 3 – Regel (höchstens drei Varianten, alle werden berichtet)

Zwei fortlaufend gelernte Vorhersagen für den S&P 500 (Modell und Prüfweise wie oben, Größen „Kern“):
pH = Wahrscheinlichkeit, dass der Markt in 12 Monaten höher steht; pR = Wahrscheinlichkeit eines Rückgangs von
mindestens 20 % binnen 12 Monaten (Definition wie in Stufe 2).

Aktienquote (für alle Varianten dieselben Stufen; Begründung: ein solcher Rückgang kam bisher in grob jedem sechsten
Monat vor – doppelte Grundquote heißt raus, darunter und bei klar überwiegender Chance voll):
- 100 %, wenn pR < 20 % und pH ≥ 60 %
- 0 %, wenn pR ≥ 40 % oder pH < 40 %
- sonst 50 %

Varianten:
- **V1 „Makro direkt“:** pH und pR aus den Größen f1–f5. Start 1970.
- **V2 „zweistufig“ (Marcs Wortlaut):** pH und pR aus den fortlaufenden Vorhersagen der Stufe 1 (A, B2, B4, Modell
  „Kern“) als erklärende Größen. Start 1986 (erst 15 Jahre Stufe-1-Vorhersagen mit bekanntem Ausgang).
- **V3 „vom Makro bestätigter Trend“:** 0 %, wenn der S&P 500 am Monatsende unter seiner 10-Monats-Linie steht UND die
  V1-Quote unter 100 % liegt; sonst 100 %.

Ausführung: Entscheidung am Monatsende, umgeschichtet zum Schluss des ersten Handelstags des Folgemonats, 0,10 % Kosten
auf den umgeschichteten Betrag, Cash mit Geldmarktzins (TB3MS des Vormonats). Vergleich: S&P 500 kaufen und halten (ohne
Kosten) und die schlichte Trend-Regel (über der 10-Monats-Linie 100 %, sonst Cash; gleiche Ausführung, gleiche Kosten).
Zeitraum: ab der ersten Ausführung im Januar 1970 bis 20.11.2026; V2 ab Januar 1986, mit den Vergleichen im selben
Fenster. Teilzeiträume: Jahrzehnte (1970er … 2020–2026) und 2000–2002, 2007–2009, 2020, 2022.
Kennzahlen: Rendite pro Jahr, größter Rückgang (Tageswerte), Sharpe (Monatsrenditen über Geldmarktzins), Zeit im Markt.
Zusätzlich, rein informativ: dieselben Quoten auf den Nasdaq (ab 1971).

Es gibt keine getrennte Prüfzeit, weil jede Vorhersage nur aus früheren Jahren gelernt ist. Was hier steht (Größen,
Schwellen, Stufen, Varianten), wird nach dem ersten Ergebnis nicht mehr verändert.

## Was diese Prüfung nicht kann

Revisionen (siehe oben). Die Zahl wirklich unabhängiger Ereignisse ist klein (grob ein Dutzend Abschwünge seit 1950) –
deshalb werden Phasen gezählt, nicht Monate. Der S&P 500 vor 1957 ist ein Vorläufer-Index mit weniger Werten.
