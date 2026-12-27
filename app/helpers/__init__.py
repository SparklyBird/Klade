"""Small jobs besides slides, workbooks and checks. Each one is a module with read(), build() and act(), see base.py."""
from . import ask, back, bank, bill, dates, hide, invoices, language, letters, match, nextyear, pages, paid, write

KINDS = {"ask": ask, "invoices": invoices, "bank": bank, "paid": paid, "letters": letters, "proof": language, "write": write, "next": nextyear, "hide": hide, "back": back, "pages": pages, "dates": dates, "bill": bill, "match": match}
SLOW = {("ask", "ask"), ("write", "change")}        # actions that ask the model


def needs_model(mode: str, options) -> bool:
    """The others work without one, some of them do more with it. Typing mistakes are found with a dictionary."""
    return mode in ("ask", "write") or mode == "proof" and options.task == "translate"
