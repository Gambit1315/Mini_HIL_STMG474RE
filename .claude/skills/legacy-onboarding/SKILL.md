---
name: legacy-onboarding
description: Einarbeitung in eine bestehende Embedded-Codebasis, bevor Änderungen gemacht werden – Ist-Architektur (AS-IS.md) mit Abbildung auf die Schichten, Konventionen, Nebenläufigkeit, Build/Toolchain, Testinfrastruktur, Baseline der Quality-Gates („nur neue Befunde blockieren") und Charakterisierungstests. Verwende ihn immer, wenn in einem bestehenden Firmware-Projekt gearbeitet wird und docs/architecture/AS-IS.md fehlt oder veraltet ist, oder wenn der Nutzer fragt, wie ein vorhandenes Projekt aufgebaut ist (legacy, existing code, Bestandscode, brownfield).
---

# Legacy-Onboarding

Ziel: das Projekt verstehen und messbar machen, **ohne es umzubauen**. Umstrukturierung ist immer E-ARCH.

## 1 Erkunden (an `Explore` delegieren, Ergebnis kompakt zurück)
Delegation: „Erkunde das Firmware-Projekt read-only und liefere: Build-System und Toolchain (Dateien, Targets, Compilerflags); MCU/Board und Vendor-SDK-Version; Verzeichnisse mit Zweck; Modulliste mit Verantwortung; Include-Abhängigkeiten zwischen Verzeichnissen (Auffälligkeiten wie Zyklen oder Vendor-Header in Anwendungscode); alle ISRs und RTOS-Tasks mit Priorität und geteilten Daten; Fehlerbehandlungs-, Logging- und Benennungskonventionen; vorhandene Tests und Analysewerkzeuge. Pfade mit Zeilennummern angeben, keine Bewertungen."

## 2 AS-IS dokumentieren
`docs/architecture/AS-IS.md` mit:
1. Steckbrief: MCU, Takt, Toolchain, SDK/RTOS-Versionen, Build-Befehle (in `config/agent-config.json → commands` übernehmen).
2. Abbildung Verzeichnisse → Schichten (app/services/drivers/hal/port/bsp) inkl. Abweichungen (z. B. „Anwendungscode greift direkt auf Register zu in `src/main.c:120ff`").
3. Modul- und Abhängigkeitsübersicht (Mermaid), ISR/Task-Tabelle mit Prioritäten und Schutz geteilter Daten.
4. Erkannte Konventionen (Benennung, Formatierung, Fehlercodes, Logging) – **diese gelten für neuen Code in diesem Projekt**. Falls kein `.clang-format` existiert: eines erzeugen, das den vorhandenen Stil abbildet, und nur auf geänderte Zeilen anwenden.
5. Risiken und technische Schulden (nur auflisten, nicht beheben).
6. Grenzen, deren Änderung E-ARCH auslöst (konkret für dieses Projekt).

## 3 Baseline der Quality-Gates
1. Gates einmal auf dem gesamten Code: `bash .claude/skills/verify/scripts/quality_gates.sh --baseline`. Das Skript speichert die vorhandenen Befunde unter `.agent/baseline/`.
2. Ab jetzt blockieren nur **neue** Befunde in geänderten Dateien („clean as you code"). Befunde in angefassten Funktionen werden mitbehoben, wenn der Aufwand klein ist; sonst im Report notieren.
3. Fehlt eine Host-Testumgebung: minimale Host-Test-Konfiguration (CMake-Preset `host-test`, Unity oder GoogleTest) vorschlagen – das ist eine neue Infrastruktur und gehört in G1.

## 4 Charakterisierungstests vor Verhaltensänderungen
Bevor Verhalten von ungetestetem Code geändert wird: Tests schreiben, die das **heutige** Verhalten festhalten (auch wenn es seltsam ist). Erst wenn diese grün sind, ändern. Verhaltensänderungen zeigen sich dann als bewusst angepasste Tests mit Requirement-Bezug.

## 5 Ergebnis in G1 einbringen
Kurze Zusammenfassung von AS-IS (5–10 Zeilen), Auswirkungen der geplanten Aufgabe auf Module, Baseline-Zahlen und erkannte E-ARCH-Grenzen zusammen mit den Requirements dem Nutzer vorlegen – ein Freigabeschritt statt mehrerer.
