"""Small jobs besides slides, workbooks and checks. Each one is a module with read(), build() and act(), see base.py."""
from . import accounts, ask, back, balance, bank, bill, calc, contract, dates, digest, explain, find, form, hide, hours, invoices, join, language, letters, mail, match, minutes, names, nextyear, pages, paid, partners, pay, receipts, slips, stamp, swap, toword, write

KINDS = {"ask": ask, "invoices": invoices, "bank": bank, "paid": paid, "letters": letters, "proof": language, "write": write, "next": nextyear, "hide": hide, "back": back, "pages": pages, "dates": dates, "bill": bill, "match": match, "calc": calc, "pay": pay, "slips": slips, "balance": balance, "partners": partners, "receipts": receipts, "accounts": accounts, "explain": explain, "contract": contract, "form": form, "names": names, "mail": mail, "word": toword, "swap": swap, "digest": digest, "minutes": minutes, "hours": hours, "join": join, "stamp": stamp, "find": find}
SLOW = {("ask", "ask"), ("write", "change"), ("explain", "flow"), ("mail", "reply"), ("digest", "language"), ("partners", "online"), ("find", "wider"), ("find", "again"), ("find", "scans")}        # actions that ask the model, or the registers


def needs_model(mode: str, options) -> bool:
    """The others work without one, some of them do more with it. Typing mistakes are found with a dictionary."""
    return mode in ("ask", "write", "mail", "digest", "minutes") or mode == "proof" and options.task == "translate"


def talks(mode: str) -> bool:
    """Whether there is a chat beside this job. "Ask a file" is one itself, and a new file has a field for changes."""
    return mode in ("check", "compare") or hasattr(KINDS.get(mode), "talk")
