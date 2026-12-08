---
name: embedded-c-standard
description: Verbindliche Architektur-, Dateistruktur- und C-Codierregeln für Mikrocontroller-Firmware in gewerblicher Qualität – geschichtete Architektur (app/services/drivers/hal/port/bsp), Modulvorlage, Benennung, MISRA-C:2012-Subset, HIS-Metriken, ISR- und Nebenläufigkeitsregeln, Fehlerbehandlung, Doxygen mit Requirement-Tags, Abweichungsprozess. Verwende ihn immer beim Entwerfen, Schreiben, Ändern oder Reviewen von C-Code, Headern, Modulen, Treibern, HAL-Schichten oder Architekturdokumenten – auch bei kleinen Änderungen.
---

# Embedded-C-Standard

Detailtiefe: Architektur → `references/architecture.md` · MISRA-Subset mit Werkzeugzuordnung → `references/misra-subset.md` · Vorlagen → `assets/` (`module_template.h/.c`, `ARCHITECTURE.template.md`, `ADR.template.md`).
Bei bestehenden Projekten haben dort etablierte Formatierungs- und Benennungskonventionen Vorrang. Regeln zu Speicher, Kontrollfluss, Nebenläufigkeit und Fehlerbehandlung gelten immer.

## 1 Verzeichnisstruktur (neue Projekte)
```
app/            Anwendungslogik, Zustandsautomaten (hardwarefrei)
services/       Protokolle, Scheduler, Logging, Filter, Ringpuffer (hardwarefrei)
drivers/        Treiber externer Bausteine (Sensor, Display) – nur über hal/*.h
hal/            hal_<peripherie>.h – nur Schnittstellen
hal/port/<mcu>/ hal_<peripherie>.c – Implementierung mit Vendor-SDK/CMSIS/Registern
bsp/            board.h/.c (Pinbelegung, Clock), startup, Linkerskript
third_party/    CMSIS, Vendor-SDK, RTOS – unverändert, von Gates ausgenommen
tests/unit/     test_<modul>.c (Host) · tests/fakes/ fake_hal_<peripherie>.c · tests/hil/
docs/           requirements/ · architecture/(adr/) · verification/
cmake/          toolchain-arm-none-eabi.cmake · CMakePresets.json mit Presets target und host-test
```

## 2 Abhängigkeiten
- Nur nach unten: app → services → drivers → hal (Schnittstellen). Überspringen ist nur zu `hal/*.h` erlaubt, nie zu `port/` oder Vendor-Headern.
- `hal/port/<mcu>/` implementiert `hal/*.h`. `bsp/` verdrahtet Board und Ports und ruft die Inits in definierter Reihenfolge auf.
- Kein `#include` von oben nach unten umgekehrt (kein Treiber kennt `app/`). Rückmeldungen nach oben über Callbacks, die beim `init` registriert werden.
- Geprüft durch `tools/arch/arch_check.py` (Gate „architecture").

## 3 Modulaufbau
- Ein Modul = `<mod>.h` (öffentliche API) + `<mod>.c`; optional `<mod>_cfg.h` (Compile-Time-Konfiguration).
- Minimale API: `<mod>_init(const <mod>_config_t *cfg)`, Funktionen liefern `<mod>_status_t`.
- Zustand als `static` Struktur in der `.c`-Datei; nach außen ggf. opaker Typ (`typedef struct <mod>_ctx <mod>_ctx_t;`).
- Include-Reihenfolge: eigener Header, C-Standardheader, Projektheader tieferer Schichten, (nur port/bsp) Vendor-Header.
- Header-Guards `<SCHICHT>_<MOD>_H` (kein `#pragma once`), `extern "C"`-Block für C++-Testframeworks.
- Vorlage: `assets/module_template.h` / `assets/module_template.c`.

## 4 Benennung
| Element | Konvention | Beispiel |
|---|---|---|
| Datei | snake_case, Modulpräfix | `led_ctrl.c` |
| öffentliche Funktion | `<mod>_<verb>[_<objekt>]` | `led_ctrl_set_mode()` |
| Typ | `<mod>_<name>_t` | `led_ctrl_mode_t` |
| Enum-Konstante, Makro | `<MOD>_<NAME>` | `LED_CTRL_MODE_BLINK` |
| dateilokale Variable | `s_<name>` | `s_ctx` |
| Größen mit Einheit | Suffix `_ms _us _hz _mv _ma _bytes` | `period_ms` |
| Testfunktion | `test_<mod>_<verhalten>_<bedingung>` | `test_led_ctrl_toggles_at_250_ticks` |

## 5 Regeln (MISRA-C:2012-Bezug in Klammern; Durchsetzung siehe `references/misra-subset.md`)
**Typen & Arithmetik**
- Nur Typen mit fester Breite und `bool` (Dir 4.6). `char` nur für Zeichen.
- Keine impliziten verengenden oder vorzeichenwechselnden Zuweisungen (10.3, 10.4); Casts explizit, nie auf zusammengesetzte Ausdrücke (10.8).
- Vorzeichenlose Konstanten mit `U` (7.2). Shift-Weite kleiner als Operandenbreite (12.2). Klammern statt Präzedenzwissen (12.1).
- Kein Gleitkomma in ISRs; Gleitkomma nur, wenn die FPU vorhanden und im ADR entschieden ist. Vergleich nie mit `==`.
**Speicher**
- Keine dynamische Speicherverwaltung, keine VLAs (Dir 4.12, 18.8, 21.3). Puffergrößen als benannte Konstanten.
- Jede Variable vor dem Lesen initialisiert (9.1). Kleinster sinnvoller Gültigkeitsbereich (8.9).
- Zeigerarithmetik nur innerhalb desselben Arrays (18.1); Indexzugriffe mit Bereichsprüfung.
**Kontrollfluss**
- Blöcke immer mit `{}` (15.6); `else if` endet mit `else` (15.7); `switch` mit `default` und `break` je Zweig (16.1, 16.3, 16.4).
- Keine Rekursion (17.2), kein `goto` (15.1), keine `setjmp/longjmp`.
- Bedingungen sind wesentlich boolesch (14.4): `if (ptr != NULL)`, nicht `if (ptr)`.
- Jede Schleife hat eine nachweisbare Obergrenze. Endlosschleife nur als Hauptschleife oder Task-Körper.
- Ein Ausgang am Funktionsende (15.5, HIS RETURN ≤ 1): Ergebnis in einer Statusvariable sammeln, Parameterprüfung als umschließendes `if`.
**Funktionen**
- Prototypen mit benannten Parametern (8.2); Deklaration im Header sichtbar bei externer Bindung (8.4); sonst `static` (8.7).
- Rückgabewerte werden immer ausgewertet (17.7, Dir 4.7). Bewusstes Verwerfen: `(void)f();` mit Kommentar.
- Kein `<stdarg.h>` (17.1); keine Parameter verändern (17.8); Zeigerparameter `const`, wenn nur gelesen (8.13).
**Präprozessor**
- Funktionen statt funktionsartiger Makros (Dir 4.9). Makroparameter geklammert (20.7). In `#if` nur definierte Bezeichner (20.9).
- Kein auskommentierter Code (Dir 4.4) – dafür gibt es Git.
**Standardbibliothek**
- Kein `printf`-Familie im Produktivcode (21.6); Logging über `services/log` mit festen Puffern, im Release abschaltbar.
- Keine `atoi`, `strcpy`, `strcat`, `sprintf`; begrenzte Varianten mit Längenprüfung.

## 6 ISR & Nebenläufigkeit
- ISR in `hal/port/` macht nur: Flag quittieren, Daten in Ringpuffer/Variable, Event setzen, ggf. Callback. Kein Warten, keine Allokation, keine Ausgaben, keine langen Schleifen.
- Daten zwischen ISR und Hauptkontext: `volatile`, Zugriffe ≤ Wortbreite atomar; sonst kritischer Abschnitt (Interrupts kurz sperren) oder Lock-freier Einzelproduzent/-konsument-Ringpuffer.
- Read-modify-write auf Register, die auch eine ISR verändert, nur im kritischen Abschnitt oder über atomare Bit-Set/Reset-Register.
- Interrupt-Prioritäten zentral in `bsp/` und im ADR dokumentiert. RTOS: API-Aufrufe aus ISRs nur in `FromISR`-Varianten und nur aus erlaubten Prioritäten.
- Zeitverhalten: Wartezeiten über Hardware-Timer/Tick, nie über Zählschleifen. Jedes Warten auf ein Hardware-Flag hat ein Timeout und einen definierten Fehlerpfad.

## 7 Fehlerbehandlung & Robustheit
- Statuscodes: `<MOD>_OK = 0`, danach spezifische Fehler. Keine stillen Fehler: jeder Fehler wird behandelt, weitergegeben oder protokolliert.
- Parameterprüfung an jeder öffentlichen API (Dir 4.11) und Plausibilisierung aller externen Daten wie Bus, Sensor, Nutzer (Dir 4.14).
- `static_assert` für Annahmen zur Compile-Zeit (Puffergrößen, Struktur-Layout). Laufzeit-Asserts nur über ein Projektmakro, das im Release in einen definierten Fehlerzustand führt.
- Fault-Handler sichert Fehlerregister und Stack-Frame in `.noinit`-RAM; Watchdog wird nur im Hauptpfad bedient, nie in ISRs.
- Sicherer Zustand: nach Reset und bei Fehlern sind Ausgänge definiert (in `bsp/` dokumentiert).

## 8 Hardwarezugriff
- Registerzugriffe nur in `hal/port/` und `bsp/` über Vendor-/CMSIS-Strukturen. Die dafür nötige Ganzzahl-zu-Zeiger-Konvertierung (11.4) ist eine vorab genehmigte Abweichung nur für diese Verzeichnisse.
- Keine Annahmen über Reset-Werte: jedes benutzte Register wird explizit konfiguriert.
- Taktfreigabe vor Peripheriezugriff; Reihenfolge laut Referenzhandbuch und `board-knowledge`.

## 9 Dokumentation & Traceability
- Jede öffentliche Funktion: Doxygen mit `@brief`, `@param`, `@return`, `@pre`/`@post` falls relevant, `@req <ID>` (mehrere erlaubt).
- Jeder Test: `/** @verifies <ID> */` direkt über der Testfunktion.
- Einheiten und Wertebereiche in Kommentaren oder Namen; jede Konstante mit Herkunft (Datenblatt-Abschnitt, Requirement).

## 10 Metriken (an HIS angelehnt; Gate „complexity")
Zyklomatische Komplexität ≤ 10 · Funktionslänge ≤ 60 Zeilen · Parameter ≤ 5 · Verschachtelungstiefe ≤ 4 · Datei ≤ 500 Zeilen · `goto` = 0 · Rekursion = 0.
Überschreitung: aufteilen. Ausnahme nur bei tabellengetriebenen Zustandsautomaten mit Begründung im ADR.

## 11 Abweichungen
1. Nur wenn die Regel das Problem nachweislich nicht sinnvoll lösen lässt.
2. Im Code: `/* DEVIATION(MISRA-C:2012 Rule x.y | Projektregel n): <Begründung>, approved: <DEV-nnn> */` direkt an der Stelle.
3. Eintrag in `docs/deviations.md` (ID, Regel, Ort, Begründung, Risiko, Gegenmaßnahme, Freigabe).
4. Ohne bestehende Freigabe → Eskalation E-DEV. Vorab genehmigt: 11.4/11.6 für Registerzugriffe in `hal/port/` und `bsp/`.

## 12 Selbstprüfung vor Abschluss einer Datei
- [ ] Schicht- und Include-Regeln eingehalten, keine Vendor-Header außerhalb port/bsp
- [ ] Alle Rückgabewerte ausgewertet, alle Fehlerpfade erreichbar und getestet
- [ ] Jede Warteschleife mit Timeout, keine Rekursion, keine dynamischen Speicher
- [ ] ISR-geteilte Daten geschützt, ISRs kurz
- [ ] Doxygen mit `@req`, Einheiten benannt, keine magischen Zahlen
- [ ] Format (`clang-format`) und Hook-Befunde sauber
