# Architektur – <Projektname>

## 1 Kontext
Zweck des Geräts, externe Schnittstellen (Pins, Busse, Nutzer), Randbedingungen (MCU, Takt, Speicher, Normen).

## 2 Schichten und Module
```mermaid
flowchart TB
  app[app: Betriebsmodi, led_ctrl] --> services[services: log, scheduler]
  app --> drivers[drivers: tmp117]
  services --> hal[hal: Schnittstellen]
  drivers --> hal
  port[hal/port/&lt;mcu&gt;] -.implementiert.-> hal
  bsp[bsp: Pins, Clock, Startup] --> port
```
| Modul | Schicht | Verantwortung | Requirements |
|---|---|---|---|
| led_ctrl | app | Statusanzeige | SYS-001, SWE-001 |

## 3 Schnittstellen
Wichtige öffentliche APIs (Header-Pfad, Kurzbeschreibung), Callbacks nach oben.

## 4 Nebenläufigkeit
Modell (Superloop/Event/RTOS, siehe ADR). Tabelle: ISR/Task | Auslöser | Priorität | Periode | WCET | geteilte Daten | Schutz.

## 5 Zeit- und Ressourcenbudget
| Funktion/ISR | Periode | Deadline | WCET (gemessen) |
|---|---|---|---|
Flash: … / … Bytes · RAM: … / … Bytes · Stack (schlimmster Pfad): … / … Bytes · CPU-Last: … %

## 6 Fehlerkonzept und sicherer Zustand
Fehlerklassen, Reaktion, Watchdog, Fault-Handler, Ausgangszustände nach Reset/Fehler.

## 7 Zustandsautomaten
```mermaid
stateDiagram-v2
  [*] --> INIT
  INIT --> RUN: init ok
  INIT --> ERROR: init failed
  RUN --> ERROR: sensor timeout
  ERROR --> INIT: reset
```

## 8 Entscheidungen
Liste der ADRs mit Status.
