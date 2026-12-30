"""The own company, as it stands on payslips, statements and in payment files. It is written once and kept on this computer."""
import json

from .. import config
from ..util import swap
from . import bill, payfile
from .base import line

FIELDS = ("name", "reg", "iban", "bic", "city", "street")


def _store():
    return config.HOME / "firm.json"


def kept() -> dict:
    """What was written last, or the seller of the own invoices"""
    try:
        d = json.loads(_store().read_text("utf-8"))
    except (OSError, ValueError):
        d = None
    d = d if isinstance(d, dict) else bill._kept().get("seller") or {}
    return {k: line(d[k], 70) if isinstance(d.get(k), str) else "" for k in FIELDS}


def keep(firm: dict):
    if firm == kept() and _store().is_file():
        return
    config.HOME.mkdir(parents=True, exist_ok=True)
    (new := _store().with_suffix(".new")).write_text(json.dumps({k: firm.get(k, "") for k in FIELDS}, ensure_ascii=False, indent=1), "utf-8")
    swap(new, _store())


def changed(firm: dict, field: str, text: str) -> dict:
    """One field was typed in"""
    value = payfile.account(text) if field in ("iban", "bic") else line(text, 70)
    new = {**firm, field: value}
    if field == "iban":                                         # another bank has another BIC
        new["bic"] = payfile.bank_of(value)[1] or ("" if payfile.bank_of(firm["iban"])[1] == firm["bic"] else firm["bic"])
    return new
