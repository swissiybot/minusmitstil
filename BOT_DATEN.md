# Bot (Papier-Depot) – Daten-Vertrag für die Seite

Vier Dateien liegen nach jedem großen Lauf unter `daten/` der veröffentlichten Seite. Die Seite liest nur diese Dateien
und ruft selbst nichts Fremdes ab. Erzeugt werden sie von `bot_export.py` (siehe dort), der Stand der Depots kommt aus dem
Tagebuch `daten/bot_tagebuch/` (`bot_depot.py`).

| Datei | Inhalt | ändert sich | Größe (Stand 30.11.2026) |
|---|---|---|---|
| `daten/bot_signale.json` | Stand heute: Schalter, Radar, geplante Aufträge | jeder Lauf | 40 kB |
| `daten/bot_depot.json` | die drei Papier-Depots seit dem Start | jeder Lauf (wächst um rund 80 kB pro Jahr) | 4 kB am Tag 0, 21 kB nach 57 Handelstagen |
| `daten/bot_rueckrechnung.json` | eingefrorene Rückrechnung 30.12.2016–20.11.2026 | **nie** (Kopie von `studien/bot_rueckrechnung.json`) | 248 kB |
| `daten/bot_makro.json` | Makro-Reihen und 15 Lagen | jeder Lauf (nur „heute“; die Geschichte ist fest) | 27 kB |
| `daten/bot_news.json` | – | **wird nicht geliefert** (siehe unten) | – |

## Grundsätze

- **Fehlt eine Datei** (Bot-Teil des Laufs gescheitert, noch nie gelaufen): den Reiter leer mit Hinweis zeigen, nichts erfinden.
- **`null` heißt „liegt nicht vor“**, nie 0. Beispiele: `ampel` eines Werts ohne Ampel, `trefferquote_prozent` ohne
  abgeschlossene Trades, `gilt_heute` ohne Daten.
- **Regel-Schlüssel** überall gleich: `staerkste5`, `hebel`, `schutz` (Anzeigename im Feld `name`).
- **Datum** immer `JJJJ-MM-TT` (Text), Monat `JJJJ-MM`. Beträge im Modell-Kapital (Kurse in Dollar, kein Wechselkurs).
  Prozentwerte sind schon Prozent (z. B. `14.8` = 14,8 %), Anteile in Feldern mit `_prozent` bzw. `_anteil`.
- **`probe: true`** kennzeichnet die Test-Fassung mit anderem Startdatum. Sie geht nie online; die Seite sollte bei
  `probe: true` einen deutlichen Hinweis zeigen.
- **`hinweis`** (in Signale und Depot) ist der Pflichttext: Modell ohne echtes Geld, keine Regel als verlässlich belegt.
- Nichts in diesen Dateien ist eine Wahrscheinlichkeit für die Zukunft. Die Datei `bot_rueckrechnung.json` liefert nur
  vergangene Wochen- bzw. Monatsrenditen (`renditen_takt`); zieht die Seite daraus einen Fächer, ist das „so breit
  streuten die Ergebnisse früher“ – bitte so beschriften, nicht als Prognose.

## `bot_signale.json`

```
stand                 Datum des letzten gebuchten Handelstags (Schlusskurse dieses Tages)
erstellt              Zeitpunkt des Laufs (JJJJ-MM-TTThh:mm)
probe                 true/false
hinweis               Pflichttext
ausfuehrung           Text: wann geplante Aufträge umgesetzt werden
schalter
  an                  true/false – Trend-Schalter der Regeln „hebel“ und „schutz“
  regel               Text der Regel
  qqq, spy            je { kurs, linie_40_wochen, abstand_prozent }   (Abstand des Schlusskurses zur 40-Wochen-Linie)
regeln.<regel>
  name, kurz, takt    Anzeigename, ein Satz, "woche" oder "monat"
  entscheidung
    heute             true = der Stichtag ist ein regulärer Entscheidungstag (Wochen- bzw. Monatsschluss)
    sicher            false = nur nach Kalender geschätzt (ein Börsenfeiertag kann es verschieben)
    anlass            "Wochenschluss" / "Monatsschluss" (+ " (nach Kalender geschätzt)") oder null
    naechste          Datum des nächsten Wochen- bzw. Monatsschlusses nach Kalender
    naechste_geschaetzt  immer true (Feiertage sind nicht berücksichtigt)
    start_uebernahme  true nur am Starttag: zur nächsten Eröffnung wird der Stand des letzten regulären
                      Entscheidungstags übernommen (der Starttag selbst ist KEIN Entscheidungstag)
    uebernahme_vom    Datum dieses Entscheidungstags, sonst null
    uebernahme_vorlaeufig  true, solange noch kein späterer Handelstag vorliegt (dann kann sich der Tag noch ändern)
    ausfuehrung_am    Tag, an dem die geplanten Aufträge zur Eröffnung umgesetzt werden (nächster Werktag nach Kalender);
                      null, wenn nichts geplant ist
    ausfuehrung_geschaetzt  true (ein Börsenfeiertag kann den Tag verschieben); null ohne Plan
  marktlage
    schalter_an       true/false; bei „staerkste5“ null (kein Schalter)
    abstand_qqq_prozent, abstand_spy_prozent   nur bei „hebel“ und „schutz“
    text              Klartext
    letzter_entscheidungstag  nur „hebel“/„schutz“: letzter regulärer Monatsschluss bis zum Stichtag
    wirksam_an        nur „hebel“/„schutz“: Stand des Schalters an diesem Monatsschluss – danach richtet sich das Depot
                      bis zum nächsten Monatsschluss (kann von `schalter_an` = Stand von heute abweichen)
    wirksam_seit      nur „hebel“/„schutz“: erster Monatsschluss, seit dem der Schalter an den Monatsschlüssen so steht
                      („Schalter an/aus seit …“)
  geplante_auftraege  Liste; gefüllt, wenn `heute` oder `start_uebernahme` gilt, sonst leer; je Eintrag:
    art               "Kauf" / "Verkauf"
    kuerzel, name
    ist_anteil        heutiger Anteil am Depot in %
    ziel_anteil       Ziel-Anteil in %
    betrag            ungefährer Betrag (zum Schlusskurs gerechnet; ausgeführt wird zur nächsten Eröffnung)
    grund             Klartext
  klumpen_warnung            nur „staerkste5“: null oder Objekt (siehe unten) für das heutige Depot
  klumpen_warnung_nach_plan  nur „staerkste5“: dasselbe für das Depot nach den geplanten Aufträgen; null ohne Plan
radar                 Liste aller Werte der Regel „Stärkste 5“, sortiert nach Rang (Werte ohne Rang am Ende); je Eintrag:
  kuerzel, name
  art                 "ETF" / "Krypto" / "Aktie"
  ampel               Ampel der Seite 0–100 (aus rangliste.json, unverändert) oder null
  momentum            das Maß der Regel (y-Achse): 12-1-Rendite geteilt durch Schwankung; null ohne Kursgeschichte
  rang                1 = stärkster; null wenn nicht gerankt
  kurs, kurs_datum    letzter Schlusskurs bis zum Stichtag (bereinigt, wie ihn der Bot benutzt) und sein Datum; null ohne Kursreihe
  status              "im Depot" / "Kandidat" (Platz 1–5, nicht gehalten) / "beobachten" / "gesperrt"
  grund               bei "gesperrt" der Grund, sonst null (Ausnahme: gehalten, aber "nicht mehr im Universum")
  warum               ein Satz Klartext
radar_erklaerung      { momentum, ampel, status[] } – Texte für Legende
fluss                 Zähler für den Entscheidungs-Fluss:
  universum           alle Werte der Liste (einschließlich gesperrter zweiter Aktiengattungen)
  mit_kursgeschichte  davon mit gut einem Jahr Kursen
  rang_berechnet      davon mit Kurs am Stichtag (bekommen einen Rang)
  top5                5
  im_depot            Zahl der Positionen
kursnaht_offen        Liste von Kürzeln, deren Kursreihe nach einem Split in diesem Lauf nicht sauber neu geladen werden konnte.
                      Diese Werte sind gesperrt (im Radar: status "gesperrt" bzw. "im Depot" mit grund). Normalerweise leer.
wochenreihen          für eine kleine Linien-Grafik des Schalters:
  erklaerung          Text
  qqq, spy            je { t[], kurs[], linie_40_wochen[], letzter_punkt_mitten_in_der_woche }
                      rund 104 Wochenschlusskurse und die 40-Wochen-Linie, genau wie in der Regel gerechnet (bereinigte
                      Schlusskurse, nur abgeschlossene Wochen). Liegt der Stichtag mitten in der Woche, ist der letzte Punkt
                      der Tageskurs gegen die Linie der letzten vollen Woche (dann letzter_punkt_mitten_in_der_woche = true).
```

Der nächste reguläre Entscheidungstag steht für alle drei Regeln in `regeln.<regel>.entscheidung.naechste`.

Klumpen-Warnung (Objekt): `branche`, `anzahl`, `von`, `werte[] { kuerzel, grundlage }`, `nicht_einordenbar[]`, `text`.
Sie erscheint, wenn mindestens 3 Positionen sicher derselben Branche angehören. Sicher heißt: Aktie mit Branche laut
Nasdaq-100-Liste, oder ETF, dessen größte Branche laut ETF-Inhaltsdaten mindestens 50 % ausmacht (so wird z. B. der
Südkorea-ETF als „Technologie“ erkannt). Bitcoin und breit gestreute ETFs zählen nicht mit und stehen unter
`nicht_einordenbar`.

## `bot_depot.json`

```
stand, start          letzter gebuchter Handelstag; Starttag (wird nie rückdatiert)
startkapital          100000
waehrung_hinweis      Text
handelstage_seit_start
erstellt, probe, hinweis
abweichungen          Liste { kurz, text } – was der Vorwärts-Betrieb anders macht als die Rückrechnung (bitte anzeigen)
regeln.<regel>
  name, kurz, takt
  wert                Depotwert zum Schluss von `stand`
  cash                Bargeld
  aktienquote_prozent
  rendite_seit_start_prozent, qqq_seit_start_prozent, spy_seit_start_prozent
  groesster_rueckgang_prozent     größter Rückgang seit Start (Tageswerte, ≤ 0)
  verlauf             { t[], depot[], qqq[], spy[], cash_quote[] } – täglich ab Starttag, alle gleich lang;
                      qqq/spy = 100000, am ersten Handelstag nach dem Start zur Eröffnung gekauft, ohne Kosten
  positionen          Liste, nach Wert absteigend; je Eintrag:
    kuerzel, name, art
    einstieg_tag, einstieg_kurs   erster Kauf (Kurs so, wie er an dem Tag galt)
    stueck            Wert geteilt durch aktuellen Kurs (Ausschüttungen gelten als wieder angelegt, wie in der Rückrechnung)
    kurs, wert, anteil_prozent
    kurs_datum        Tag, von dem der Kurs stammt (älter als `stand`, wenn es seither keinen Kurs gab)
    gesperrt_kursnaht true, wenn die Kursreihe einen ungeklärten Sprung hat: dann wird weder verkauft noch nachgekauft
    einstand          eingesetztes Geld einschließlich Kosten (nach Teilverkäufen anteilig)
    gewinn_betrag, gewinn_prozent
    haltedauer_tage   Kalendertage
  abgeschlossene_trades   Liste (Kauf bis Komplettverkauf); je Eintrag:
    kuerzel, name, kauf_tag, verkauf_tag, kaufkurs, verkaufskurs, eingesetzt,
    ergebnis_betrag, ergebnis_prozent, haltedauer_tage, grund
  trefferquote_prozent    null, solange es keinen abgeschlossenen Trade gibt
  profit_faktor           null ohne abgeschlossene Trades oder ohne Verlust-Trade
  kosten_gesamt, auftraege_gesamt
  klumpen_warnung         nur „staerkste5“, sonst null
  journal             Liste, neueste zuerst; jeder Eintrag hat tag, art, text – und je nach art eigene Felder
                      (nichts muss aus dem Text zerlegt werden):
    art "Kauf" / "Verkauf"   kuerzel, name, stueck, kurs, betrag (Stück × Kurs), kosten, grund
    art "Entscheidung"       entscheidung_vom (Entscheidungstag), uebernahme (false), schalter_an (true/false; null bei
                             „staerkste5“), ziel[] { kuerzel, name, anteil_prozent } (leer = alles Cash)
    art "Start"              erste Zeile: betrag (Startkapital). Zweite Zeile (Übernahme am ersten Handelstag danach):
                             dieselben Felder wie „Entscheidung“, mit uebernahme = true
    art "Hinweis"            nur text
```

Am Tag 0 hat jedes Depot genau einen Verlaufs-Punkt, keine Positionen, keine Trades, eine Journal-Zeile („Start“).
Am ersten Handelstag danach folgt eine zweite Journal-Zeile mit `art: "Start"`: „Start: Übernahme des Stands vom <Tag>: Ziel …“,
dazu die Käufe mit dem Grund „Start: Übernahme des Stands vom <Tag> – damals Platz n“ bzw. „… damals Trend-Schalter an“.

**Start-Regel:** Der Starttag ist kein eigener Entscheidungstag. Jedes Depot übernimmt zur ersten Eröffnung nach dem Start die
Ziel-Gewichte seines letzten regulären Entscheidungstags (letzter Wochenschluss bei „staerkste5“, letzter Monatsschluss bei
„hebel“ und „schutz“). Das kann heißen: Der Schalter steht heute auf „aus“, das Depot kauft trotzdem – weil die Regel seit dem
letzten Monatsschluss investiert ist und erst am nächsten Monatsschluss neu entscheidet.

Das Tagebuch selbst (`daten/bot_tagebuch/JJJJ-MM-TT.json`, liest die Seite nicht) hält dieselben Buchungen dauerhaft
maschinenlesbar: je Regel `auftraege[]` { art, kuerzel, name, kurs, stueck, betrag, kosten, grund }, `abgeschlossen[]`,
`entscheidung` { tag, ziel, schalter, uebernahme } und `hinweise[]` – ungerundet.

## `bot_rueckrechnung.json` (eingefroren)

```
eingefroren           true
erstellt              Tag der einmaligen Erzeugung
zeitraum              { von, bis }
startkapital, hinweis, ausfuehrung
vergleich.qqq / .spy  { name, kennzahlen { rendite_pa, max_rueckgang, sharpe, sortino, endwert }, jahre { "2017": %, … } }
regeln.<regel>
  name, familie, kurz, takt
  einstellung         die festgeschriebene Einstellung (wie in bot_festgelegt.json)
  urteil              "Hauptziel erreicht – nicht belastbar" / "Ziele verfehlt"
  kennzahlen          rendite_pa, max_rueckgang, sharpe, sortino, endwert, auftraege, abgeschlossene_trades,
                      trefferquote, profit_faktor (null ohne Verlust-Trade), aktienquote_mittel, kosten_prozent_start,
                      offene_positionen_am_ende, trades_hinweis
  stuetzpunkte        wöchentlich (517 Punkte), alle Listen gleich lang:
    t[]               Datum (letzter Handelstag der Woche)
    depot[], qqq[], spy[]   Wert in Modell-Kapital (Start 100000)
    cash_quote[]      Cash in %
    positionen[]      je Punkt eine Liste [kuerzel, anteil in %] – für den Zeitraffer
  investiert_phasen   nur „hebel“/„schutz“: Liste [von, bis] der Zeiten im Markt (bis = null: am Ende noch investiert)
  auftraege           Liste aller Aufträge: { t, art, kuerzel, kurs, betrag, grund }
  monatsrenditen      { "2017": [12 Werte in %, null wo kein Monat], … }
  jahre               { "2017": %, … }
  renditen_takt       Liste der Wochenrenditen („staerkste5“) bzw. Monatsrenditen („hebel“, „schutz“) in % – für den Fächer
  einschraenkungen    Liste { text, quelle } – bitte vollständig neben den Kennzahlen zeigen
```

`quelle` nennt, woher eine Einschränkung stammt: „Prüf-Lauf“, „Härtetest“, „Vorab-Festlegung“, „Datenlage“, „Regel“
oder „unabhängige Gegenprüfung“ (diese Zahlen sind von dort übernommen, nicht von mir nachgerechnet).

## `bot_makro.json`

```
erstellt
urteil                Pflichtsatz: Die Lagen haben in der Prüfung KEINE handelbare Regel ergeben
lesehilfe             Liste von Sätzen
markt, einheit        worauf sich die Zahlen beziehen
reihen                Liste; je Eintrag:
  schluessel          UNRATE, ICSA, PAYEMS, T10Y2Y, BAMLH0A0HYM2, DGS10, VIX
  name, einheit, quelle
  wert, datum         letzter Wert (null, wenn die Reihe fehlt)
  veraenderung_kurz, veraenderung_kurz_bezug   Änderung und Bezug („zum Vormonat“ / „gegenüber vor 4 Wochen“)
  veraenderung_jahr   Änderung gegenüber vor einem Jahr
  historie            { t[], v[] } – 60 Monate bzw. 104 Wochen für Mini-Linien
  sahm                nur bei UNRATE: { wert, schwelle, ausgeloest, erklaerung }
  fehler              nur wenn die Reihe nicht lesbar war
lagen                 15 Einträge; je Eintrag:
  schluessel          L1 … L15
  name, erklaerung
  gilt_heute          true / false / null
  gilt_heute_monat    Monat, auf den sich „heute“ bezieht (Makro-Daten kommen mit Verzug)
  seit, bis           Zeitraum der Geschichte
  monate, phasen      Zahl der Monate in der Lage und Zahl unabhängiger Phasen (die ehrlichere Fallzahl)
  rendite12_lage, rendite12_alle     mittlere 12-Monats-Rendite des S&P 500 in der Lage / in allen Monaten
  unterschied, spanne_90             Unterschied und seine 90-%-Spanne
  hoeher12_lage, hoeher12_alle       Anteil „nach 12 Monaten höher“ in %
  rueckgang20_lage, rueckgang20_alle Anteil mit Rückgang von mindestens 20 % binnen 12 Monaten in %
  davor6_lage, davor6_alle           Rendite der 6 Monate davor
  eintritt            { phasen, davor6, danach6, danach12 } – am ersten Monat jeder Phase
  haelften            { bis_1989, ab_1990 } – Unterschied in beiden Hälften der Geschichte
  verlaesslich        true nur, wenn die Spanne 0 ausschließt UND beide Hälften gleich zeigen (gilt nur für L8)
lagen_stand           jüngster Monat, für den „heute“ bestimmt wurde
lagen_hinweis         null oder Text, falls „heute“ nicht bestimmbar war
lagen_luecke          Text zur nie veröffentlichten Arbeitslosenquote/Inflation für Oktober 2025
pruefung              { stufe1[], stufe3 { zeitraum, zeilen[] }, quelle } – die Ergebnisse der Makro-Prüfung als Tabelle
```

## Nicht geliefert: `bot_news.json`

Geprüft am 30.11.2026, ehrlich nicht robust:

- **GDELT** (Tonalität, Schlagzeilen) antwortet ohne Schlüssel mit einer Sperre für alle Abrufer gemeinsam: 3 von 4
  Abrufen kamen mit „429 – bitte höchstens ein Abruf alle 5 Sekunden“ zurück, jeder brauchte 12 bis 15 Sekunden.
  Von den geteilten Adressen der GitHub-Läufe ist das eher schlechter.
- **Termine:** Die Arbeitsmarkt- und Inflations-Termine des US-Statistikamts sind für Programme gesperrt (403). Die
  Sitzungstermine der Notenbank ließen sich von deren Seite lesen (nur als Webseite, ohne feste Schnittstelle).
  Quartalszahlen-Termine gäbe es nur über Yahoo – unzuverlässig.

Ein halber Kalender wäre irreführend. Entschieden: ganz weglassen – keine Datei, kein Abruf in der Pipeline.

## Wo die Dateien lokal liegen (zum Bauen der Oberfläche)

- Echte Fassung „Tag 0“: `…/scratchpad/bot/ausgabe/` (Start am letzten lokalen Kursstand 20.11.2026, noch keine Positionen).
- Probe mit gefüllten Depots: `…/scratchpad/bot/ausgabe_probe/` (dieselbe Rechnung, Start 01.09.2026, `probe: true`).
- Die Ampel in den lokalen Dateien stammt aus der veröffentlichten Rangliste (nur gelesen). 10 der 177 Werte haben dort keine
  Ampel (junge Aktien: MRNA, SNDK, ALAB, ARM, NBIS, GEHC, CRWV, CEG, HONA, SPCX) – das Feld ist dann `null`.
