"""Files to try a job with. The company in them is invented. They lie beside the program, so a copy without them simply offers none."""
from pathlib import Path

FOLDER = Path(__file__).resolve().parent.parent / "examples"
_REPORT, _CONTRACT, _BILLS, _BANK = "Annual report 2025.docx", "Rental agreement.docx", ("Invoice HT-77.docx", "Invoice HT-81.docx"), "Bank statement.csv"
FOR = {
    "check": (_REPORT,), "compare": ("Annual report 2025 - draft.docx", _REPORT), "convert": (_REPORT,), "summarize": (_REPORT,),
    "explain": (_REPORT,), "next": (_REPORT,), "ask": (_CONTRACT,), "digest": (_CONTRACT,), "contract": (_CONTRACT,), "dates": (_CONTRACT,), "hide": (_CONTRACT,),
    "invoices": _BILLS, "bank": (_BANK,), "paid": (*_BILLS, _BANK), "accounts": (*_BILLS, _BANK), "receipts": ("Receipts.pdf",), "balance": ("Account card.xlsx",),
    "pay": ("Payments January 2027.xlsx",), "slips": ("Salaries January 2027.xlsx",), "calc": ("Salaries January 2027.xlsx",),
    "letters": ("Reminder letter.docx", "Customers.csv"), "form": ("Application form.docx", _CONTRACT), "names": (*_BILLS, "Receipts.pdf"), "swap": (_REPORT, _CONTRACT),
    "word": ("Price list - scan.pdf",), "pages": ("Receipts.pdf", "Door sensor.pdf"), "proof": ("Letter with typing mistakes.docx",), "mail": ("E-mail from a customer.eml",), "minutes": ("Notes of a meeting.txt",),
    "join": ("Sales October 2025.xlsx", "Sales November 2025.xlsx", "Sales December 2025.csv"), "stamp": ("Price list - scan.pdf",),
}


def there() -> dict:
    """{job: names of its files}, only those that are complete"""
    out = {job: list(names) for job, names in FOR.items() if all((FOLDER / n).is_file() for n in names)}
    return {**out, "find": [str(FOLDER)]} if out else {}                                    # the folder itself
