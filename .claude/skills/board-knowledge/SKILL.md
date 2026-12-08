---
name: board-knowledge
description: Board- und MCU-spezifisches Expertenwissen für NUCLEO-G474RE (STM32G474RE) und SPC584B-DIS (SPC584B70E1) – Pinbelegung mit Saleae-Kanälen, Clock, Debug-/Flash-Besonderheiten, irreversible Schutzmechanismen (Option Bytes, OTP, UTEST/DCF, Life Cycle), Errata und elektrische Grenzen. Verwende ihn immer, bevor Peripherie konfiguriert, Pins verwendet, geflasht, gemessen oder ein Hardwarefehler diagnostiziert wird.
---

# Board-Wissen  ← VON EINER FACHPERSON ZU PFLEGEN

> Kuratierte, kompakte Expertenskills helfen Agenten nachweislich; vom Modell selbst erzeugte Skills kaum oder
> negativ. Die Referenzdateien sind daher als Gerüst vorbefüllt und jede nicht belegte Angabe ist mit
> **[PRÜFEN]** markiert. Erst nach Prüfung gegen Datenblatt/Board-Handbuch die Markierung entfernen.
> Der Agent schreibt nie hier hinein, sondern nur nach `references/learned.md` (Status UNVERIFIED).

Aktives Target: `config/protected-targets.json → project_target`. Danach genau eine Datei lesen:
- STM32G474RE / NUCLEO-G474RE → `references/stm32g474re.md`
- SPC584B70E1 / SPC584B-DIS → `references/spc584b.md`

Gemeinsam für beide:
- Saleae Logic 2 über MCP-Server `logic2`. Kanalbelegung steht in der jeweiligen Board-Datei; Masse von LA und Board immer verbunden.
- Irreversible/produktionsrelevante Bereiche sind gesperrt (`config/protected-targets.json`). Nie versuchen, sie zu lesen-ändern-schreiben, auch nicht „zum Testen".
