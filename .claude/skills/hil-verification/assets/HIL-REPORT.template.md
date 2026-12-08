# HIL-Report <REQ-ID> – Lauf <n>

Requirement: SYS-001
Verdict: PASS
<!-- Verdict: PASS | FAIL | INCONCLUSIVE  – Zeile exakt so belassen (trace_check.py) -->

| Feld | Wert |
|---|---|
| Datum (UTC) | 2026-11-25T14:00:00Z |
| Git | a1b2c3d (clean / dirty) |
| Firmware SHA-256 | … |
| Spezifikation | docs/verification/<task-id>/hil-spec.md#hil-1 |
| Agent | hil-verifier |
| Abtastrate / Dauer / Trigger | 1 MHz / 12 s / CH0 ↑ |
| Messunsicherheit | ± 1 µs |
| Rohdaten | docs/verification/<task-id>/captures/SYS-001_run1.csv |

## Ergebnis
| Kennwert | Soll | Toleranz | gemessen (min / mittel / max) | n | Urteil |
|---|---|---|---|---|---|
| Periode | 500 ms | ± 1 % | 499.8 / 500.0 / 500.2 ms | 22 | PASS |
| Duty | 50 % | ± 2 % | 49.9 / 50.0 / 50.1 % | 22 | PASS |

## Beobachtungen
Auffälligkeiten, Abweichungen vom Setup, bei FAIL die Fakten (keine Code-Fixes).
