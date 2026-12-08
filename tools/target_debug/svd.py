"""Kleiner SVD-Parser: Peripherie/Register/Bitfelder für lesbare Registerausgaben."""
import xml.etree.ElementTree as ET


def _int(text, default=None):
    if text is None:
        return default
    t = text.strip().lower().replace("_", "")
    if t.startswith("#"):
        return int(t[1:].replace("x", "0"), 2)
    return int(t, 16) if t.startswith("0x") else int(t, 0)


class Svd:
    def __init__(self, path: str):
        root = ET.parse(path).getroot()
        self.default_size = _int(root.findtext("size"), 32)
        raw = {p.findtext("name"): p for p in root.iter("peripheral")}
        self.peripherals = {}
        for name, p in raw.items():
            base = raw.get(p.get("derivedFrom")) if p.get("derivedFrom") else None
            regs_src = p.find("registers") if p.find("registers") is not None else (base.find("registers") if base is not None else None)
            regs = {}
            for r in (regs_src.iter("register") if regs_src is not None else []):
                fields = []
                for f in r.iter("field"):
                    if f.findtext("bitOffset") is not None:
                        lsb, width = _int(f.findtext("bitOffset")), _int(f.findtext("bitWidth"), 1)
                    elif f.findtext("lsb") is not None:
                        lsb = _int(f.findtext("lsb")); width = _int(f.findtext("msb")) - lsb + 1
                    elif f.findtext("bitRange"):
                        msb, lsb = [int(x) for x in f.findtext("bitRange").strip("[]").split(":")]
                        width = msb - lsb + 1
                    else:
                        continue
                    fields.append({"name": f.findtext("name"), "lsb": lsb, "width": width,
                                   "read_action": f.findtext("readAction")})
                regs[r.findtext("name").upper()] = {
                    "name": r.findtext("name"), "offset": _int(r.findtext("addressOffset"), 0),
                    "size": _int(r.findtext("size"), self.default_size), "fields": fields,
                    "read_action": r.findtext("readAction"), "description": (r.findtext("description") or "").strip()[:80]}
            self.peripherals[name.upper()] = {"name": name, "base": _int(p.findtext("baseAddress"), 0), "registers": regs}

    def find(self, peripheral: str, register: str = None):
        p = self.peripherals.get(peripheral.upper())
        if p is None:
            raise KeyError(f"Peripherie '{peripheral}' nicht in SVD; z. B.: {sorted(self.peripherals)[:15]}")
        if register is None:
            return p, list(p["registers"].values())
        r = p["registers"].get(register.upper())
        if r is None:
            raise KeyError(f"Register '{register}' nicht in {peripheral}; vorhanden: {sorted(p['registers'])[:30]}")
        return p, [r]

    @staticmethod
    def decode(reg: dict, value: int) -> dict:
        return {f["name"]: (value >> f["lsb"]) & ((1 << f["width"]) - 1) for f in reg["fields"]}
