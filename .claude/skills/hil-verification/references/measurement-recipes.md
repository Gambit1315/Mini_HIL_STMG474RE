# Mess-Rezepte für Logic Analyzer + Debugger

## Inhalt
1. GPIO-Frequenz, Periode, Duty, Jitter
2. PWM
3. UART
4. SPI
5. I2C
6. Latenz Ereignis → Reaktion
7. ISR-/Task-Laufzeit über Testpunkte
8. Startzeit nach Reset
9. Entprellung / Eingangsfilter
10. Timeout- und Fehlerpfade

## 1 GPIO-Frequenz, Periode, Duty, Jitter
- fs ≥ 10 × f_signal und 1/fs ≤ Toleranz/5. Beispiel: 2 Hz Blinken, Toleranz 1 % von 500 ms = 5 ms → fs ≥ 1 kHz genügt; 1 MHz ist komfortabel.
- Dauer: ≥ 20 Perioden (hier ≥ 10 s) nach Einschwingzeit.
- Auswertung: Periode = Abstand gleichsinniger Flanken; Duty = High-Zeit/Periode; Jitter = max − min der Perioden.
- Bewertung über alle Perioden (min und max gegen Toleranz), nicht nur den Mittelwert.

## 2 PWM
- Wie 1, zusätzlich Prüfung der Auflösung: Duty-Schritte bei mehreren Sollwerten messen.
- fs ≥ 20 × f_PWM, damit Duty-Auflösung 5 % besser als die Anforderung ist; sonst Toleranz vs. Unsicherheit prüfen.

## 3 UART
- fs ≥ 10 × Baudrate (115 200 Bd → ≥ 1,2 MHz; besser 4–8 MHz).
- Decoder: Baudrate, Datenbits, Parität, Stoppbits, Polarität (idle high) explizit setzen.
- Baudratenprüfung: Breite eines Einzelbits (z. B. Startbit) messen; Abweichung ≤ ±2 % für sicheren Empfang.
- Inhalt: dekodierte Bytes gegen erwartete Sequenz; Framing-/Paritätsfehler des Decoders sind FAIL.
- Zwischen-Byte-Abstände und Antwortlatenz bei Protokollen mit Timeout prüfen.

## 4 SPI
- Kanäle: SCK, MOSI, MISO, CS. fs ≥ 4 × f_SCK minimal, besser 10 ×.
- Mode (CPOL/CPHA) aus dem Datenblatt des Slaves; Decoder darauf einstellen; Bitreihenfolge (MSB first üblich).
- Prüfen: SCK-Frequenz ≤ Maximum des Slaves; CS-Setup- und Hold-Zeiten; keine SCK-Flanken bei inaktivem CS; Byteanzahl pro Transaktion.

## 5 I2C
- Kanäle: SCL, SDA. fs ≥ 10 × f_SCL (400 kHz → ≥ 4 MHz).
- Prüfen: Start/Stop, 7-/10-Bit-Adresse, R/W-Bit, ACK/NACK je Byte, Registeradresse, Daten, Clock-Stretching, Wiederholungen bei NACK, SCL-Frequenz.
- Langsame Anstiegsflanken (Pull-up zu groß) zeigen sich als verschobene Abtastung – bei Zweifel E-HW (Pull-up, Leitungslänge), nicht am Code drehen.

## 6 Latenz Ereignis → Reaktion
- Auslöser- und Reaktionssignal auf zwei Kanäle; Trigger auf Auslöserflanke.
- Latenz = Zeit von Auslöserflanke bis Reaktionsflanke, über ≥ 10 Ereignisse; Bewertung des Maximums.
- Kein externer Stimulus verfügbar → freien MCU-Pin als Stimulus nutzen (Brücke zum Eingang, in `board-knowledge` dokumentiert) oder Nutzer um physische Betätigung bitten (E-HW, Ablauf genau beschreiben).

## 7 ISR-/Task-Laufzeit über Testpunkte
- Im Debug-Build `TP_SET(n)` am Anfang, `TP_CLR(n)` am Ende der ISR/Funktion (eine Registerschreiboperation, wenige Takte Overhead).
- Pulsbreite = Laufzeit; Maximum über viele Ereignisse = WCET-Schätzung; Abstand zwischen Pulsen = Periode/Jitter.
- Testpunkte nach der Messung per Build-Flag deaktivieren; Release-Build ohne Testpunkte erneut gegen Requirements prüfen, falls Timing kritisch ist.

## 8 Startzeit nach Reset
- Reset-Leitung (NRST) oder Versorgung auf einen Kanal, erstes Lebenszeichen (Pin, UART-Byte) auf einen zweiten.
- Reset über Debugger auslösen; Trigger auf steigende NRST-Flanke.

## 9 Entprellung / Eingangsfilter
- Prellen per Stimulus-Pin nachbilden (Pulsfolge kürzer als Entprellzeit), Ausgang darf nicht reagieren; danach stabiler Pegel länger als Entprellzeit → genau eine Reaktion.
- Ohne Stimulus-Pin: Nutzer betätigt Taster mehrfach (E-HW), Auswertung: Anzahl Reaktionen = Anzahl Betätigungen.

## 10 Timeout- und Fehlerpfade
- Fehler gezielt herbeiführen: Slave per Debugger/Testmodus ausschalten, Leitung durch Nutzer trennen (E-HW), falsche Adresse in Test-Build.
- Prüfen: Anzahl Wiederholungen, Timeout-Dauer, Fehlerreaktion (Fehler-LED, Fehlercode per UART), Rückkehr in Normalbetrieb nach Wegfall des Fehlers.
