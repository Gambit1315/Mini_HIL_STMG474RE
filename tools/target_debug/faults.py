"""Dekodierung der Cortex-M-Fault-Register (ARMv7-M, STM32G4)."""
CFSR, HFSR, MMFAR, BFAR = 0xE000ED28, 0xE000ED2C, 0xE000ED34, 0xE000ED38
CFSR_BITS = {0: "IACCVIOL", 1: "DACCVIOL", 3: "MUNSTKERR", 4: "MSTKERR", 5: "MLSPERR", 7: "MMARVALID",
             8: "IBUSERR", 9: "PRECISERR", 10: "IMPRECISERR", 11: "UNSTKERR", 12: "STKERR", 13: "LSPERR",
             15: "BFARVALID", 16: "UNDEFINSTR", 17: "INVSTATE", 18: "INVPC", 19: "NOCP", 24: "UNALIGNED",
             25: "DIVBYZERO"}
HFSR_BITS = {1: "VECTTBL", 30: "FORCED", 31: "DEBUGEVT"}
EXC_NAMES = {0: "Thread", 2: "NMI", 3: "HardFault", 4: "MemManage", 5: "BusFault", 6: "UsageFault",
             11: "SVCall", 12: "DebugMon", 14: "PendSV", 15: "SysTick"}


def bits(value: int, table: dict) -> list:
    return [name for bit, name in table.items() if value & (1 << bit)]


def decode_cortex_m(cfsr: int, hfsr: int, mmfar: int, bfar: int, xpsr: int) -> dict:
    exc = xpsr & 0x1FF
    flags = bits(cfsr, CFSR_BITS)
    hints = []
    if "PRECISERR" in flags and "BFARVALID" in flags:
        hints.append(f"präziser Busfehler beim Zugriff auf 0x{bfar:08X} (ungültige Adresse, Peripherie ohne Takt?)")
    if "IMPRECISERR" in flags:
        hints.append("unpräziser Busfehler: gepufferter Schreibzugriff – Ursache liegt kurz vor dem gestapelten PC")
    if "DACCVIOL" in flags and "MMARVALID" in flags:
        hints.append(f"MPU-Verletzung bei 0x{mmfar:08X}")
    if "UNDEFINSTR" in flags or "INVSTATE" in flags:
        hints.append("ungültige Instruktion/Thumb-Bit fehlt (Funktionszeiger ohne |1, Sprung in Daten?)")
    if "DIVBYZERO" in flags:
        hints.append("Division durch 0 (DIV_0_TRP aktiv)")
    if "STKERR" in flags or "MSTKERR" in flags:
        hints.append("Fehler beim Stapeln des Ausnahmerahmens – Stacküberlauf?")
    if "FORCED" in bits(hfsr, HFSR_BITS):
        hints.append("HardFault eskaliert aus konfigurierbarem Fault (siehe CFSR)")
    return {"exception": EXC_NAMES.get(exc, f"IRQ{exc - 16}" if exc >= 16 else str(exc)),
            "CFSR": f"0x{cfsr:08X}", "CFSR_flags": flags, "HFSR": f"0x{hfsr:08X}", "HFSR_flags": bits(hfsr, HFSR_BITS),
            "MMFAR": f"0x{mmfar:08X}" if "MMARVALID" in flags else None,
            "BFAR": f"0x{bfar:08X}" if "BFARVALID" in flags else None, "hints": hints}
