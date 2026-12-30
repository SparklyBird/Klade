"""The payment file itself: ISO 20022, "customer credit transfer", as the banks in Latvia describe it. Klade only writes the file. It is uploaded
and signed in the internet bank by the person who may do that."""
import datetime
import re
import unicodedata
from decimal import Decimal
from pathlib import Path
from xml.etree import ElementTree as ET

SEPA = set("AD AL AT BE BG CH CY CZ DE DK EE ES FI FR GB GI GR HR HU IE IS IT LI LT LU LV MC MD ME MK MT NL NO PL PT RO RS SE SI SK SM VA".split())
LENGTH = {"LV": 21, "LT": 20, "EE": 20, "DE": 22, "PL": 28, "FI": 18, "SE": 24, "NO": 15, "DK": 18, "GB": 22, "IE": 22, "NL": 18, "BE": 16, "FR": 27, "ES": 24, "IT": 27, "AT": 20, "CZ": 24, "SK": 24, "PT": 25, "CH": 21, "HU": 28, "RO": 24, "BG": 22, "GR": 27, "HR": 21, "SI": 19, "LU": 20, "MT": 31, "CY": 28, "IS": 26}
BANKS = {"HABA": ("Swedbank", "HABALV22"), "UNLA": ("SEB banka", "UNLALV2X"), "PARX": ("Citadele banka", "PARXLV22"), "RIKO": ("Luminor Bank", "RIKOLV2X"), "RTMB": ("Rietumu Banka", "RTMBLV2X"), "TREL": ("Valsts kase", "TRELLV22")}
LATVIAN = "āčēģīķļņšūžĀČĒĢĪĶĻŅŠŪŽ"
_FINE = re.compile(r"[^A-Za-z0-9/\-?:().,'+ ]")
_CYRILLIC = dict(zip("абвгдеёжзийклмнопрстуфхцчшщъыьэюя", "a b v g d e e zh z i y k l m n o p r s t u f h c ch sh sch  y  e yu ya".split(" ")))


def account(text) -> str:
    return re.sub(r"[\s\u00a0\-.]", "", str(text or "")).upper()


def wrong_account(iban: str) -> str:
    """"" when it can be right, otherwise what is the matter: none | typo | country"""
    if not iban:
        return "none"
    if not re.fullmatch(r"[A-Z]{2}\d{2}[A-Z0-9]{11,30}", iban) or len(iban) != LENGTH.get(iban[:2], len(iban)):
        return "typo"
    if int("".join(str(int(c, 36)) for c in iban[4:] + iban[:4])) % 97 != 1:
        return "typo"
    return "" if iban[:2] in SEPA else "country"


def bank_of(iban: str) -> tuple:
    """(name, BIC) of a Latvian account, as far as Klade knows them"""
    return BANKS.get(iban[4:8], ("", "")) if iban[:2] == "LV" else ("", "")


def clean(text: str, most: int, local: bool = False) -> str:
    """The letters a bank takes. local: Latvian letters may stay, they get through between accounts in Latvia only"""
    out = []
    for c in " ".join(str(text or "").split()):
        if c in LATVIAN and local or not _FINE.match(c):
            out.append(c)
        elif c.lower() in _CYRILLIC:
            new = _CYRILLIC[c.lower()]
            out.append(new.capitalize() if c.isupper() else new)
        elif c in "–—‑_":
            out.append("-")
        elif c == "&":
            out.append("+")
        elif c in "ßøØłŁđĐæÆœŒ":
            out.append({"ß": "ss", "ø": "o", "Ø": "O", "ł": "l", "Ł": "L", "đ": "d", "Đ": "D", "æ": "ae", "Æ": "AE", "œ": "oe", "Œ": "OE"}[c])
        else:                                                   # ä is a, and a sign nobody knows goes
            out.append("".join(x for x in unicodedata.normalize("NFKD", c) if not _FINE.match(x)))
    return " ".join("".join(out).split())[:most].strip()


def write(out: Path, payer: dict, rows: list, day: datetime.date, now: datetime.datetime, ident: str, salary: bool = False, one: bool = False, old: bool = False):
    """payer: name, iban, bic, city, country. rows: name, iban, bic, amount (Decimal), text, ref. one: a single amount on the statement of the payer.
    old: version 3 of the format instead of version 9."""
    space = f"urn:iso:std:iso:20022:tech:xsd:pain.001.001.{'03' if old else '09'}"
    ET.register_namespace("", space)
    local = payer["iban"][:2] == "LV"
    bic = "BIC" if old else "BICFI"

    def put(parent, path: str, text=None, **more):
        for tag in path.split("/"):
            parent = ET.SubElement(parent, f"{{{space}}}{tag}")
        if text is not None:
            parent.text = str(text)
        for k, v in more.items():
            parent.set(k, v)
        return parent
    whole = f"{sum((r['amount'] for r in rows), Decimal(0)):.2f}"
    root = ET.Element(f"{{{space}}}Document")
    top = put(root, "CstmrCdtTrfInitn")
    head = put(top, "GrpHdr")
    put(head, "MsgId", ident)
    put(head, "CreDtTm", now.replace(microsecond=0).isoformat())
    put(head, "NbOfTxs", len(rows))
    put(head, "CtrlSum", whole)
    put(head, "InitgPty/Nm", clean(payer["name"], 70, local))
    info = put(top, "PmtInf")
    put(info, "PmtInfId", ident)
    put(info, "PmtMtd", "TRF")
    put(info, "BtchBookg", "true" if one else "false")
    put(info, "NbOfTxs", len(rows))
    put(info, "CtrlSum", whole)
    kind = put(info, "PmtTpInf")
    put(kind, "SvcLvl/Cd", "SEPA")
    if salary:
        put(kind, "CtgyPurp/Cd", "SALA")
    put(info, "ReqdExctnDt" if old else "ReqdExctnDt/Dt", day.isoformat())
    who = put(info, "Dbtr")
    put(who, "Nm", clean(payer["name"], 70, local))
    if payer.get("city"):
        where = put(who, "PstlAdr")
        put(where, "TwnNm", clean(payer["city"], 35, local))
        put(where, "Ctry", payer.get("country") or "LV")
    put(info, "DbtrAcct/Id/IBAN", payer["iban"])
    if payer.get("bic"):
        put(info, f"DbtrAgt/FinInstnId/{bic}", payer["bic"])
    else:
        put(info, "DbtrAgt/FinInstnId/Othr/Id", "NOTPROVIDED")
    put(info, "ChrgBr", "SLEV")
    for n, r in enumerate(rows, 1):
        near = local and r["iban"][:2] == "LV"
        one_ = put(info, "CdtTrfTxInf")
        put(one_, "PmtId/EndToEndId", clean(r.get("ref"), 35) or f"{ident}-{n}"[:35])
        put(one_, "Amt/InstdAmt", f"{r['amount']:.2f}", Ccy="EUR")
        if r.get("bic"):
            put(one_, f"CdtrAgt/FinInstnId/{bic}", r["bic"])
        put(one_, "Cdtr/Nm", clean(r["name"], 70, near))
        put(one_, "CdtrAcct/Id/IBAN", r["iban"])
        put(one_, "RmtInf/Ustrd", clean(r["text"], 140, near))
    ET.indent(root)
    ET.ElementTree(root).write(out, encoding="UTF-8", xml_declaration=True)
