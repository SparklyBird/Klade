"""Small jobs besides slides, workbooks and checks. Each one is a module with read(), build() and act(), see base.py."""
from . import accounts, ask, back, bank, bill, calc, contract, dates, explain, form, hide, invoices, language, letters, mail, match, names, nextyear, pages, paid, receipts, write

KINDS = {"ask": ask, "invoices": invoices, "bank": bank, "paid": paid, "letters": letters, "proof": language, "write": write, "next": nextyear, "hide": hide, "back": back, "pages": pages, "dates": dates, "bill": bill, "match": match, "calc": calc, "receipts": receipts, "accounts": accounts, "explain": explain, "contract": contract, "form": form, "names": names, "mail": mail}
SLOW = {("ask", "ask"), ("write", "change"), ("explain", "flow"), ("mail", "reply")}        # actions that ask the model


def needs_model(mode: str, options) -> bool:
    """The others work without one, some of them do more with it. Typing mistakes are found with a dictionary."""
    return mode in ("ask", "write", "mail") or mode == "proof" and options.task == "translate"


def talks(mode: str) -> bool:
    """Whether there is a chat beside this job. "Ask a file" is one itself, and a new file has a field for changes."""
    return mode in ("check", "compare") or hasattr(KINDS.get(mode), "talk")
