""""Hide the names, then translate it to English": one sentence becomes a list of jobs that Klade carries out one after the other. Short and
clear wishes are understood by their words at once. For everything else the model picks from the same list of jobs. Which job can follow
which is decided here, never by the model, and nothing starts before the user has seen the steps."""
import re
from dataclasses import dataclass
from pathlib import Path

from . import config
from .convert.suit import EXTS as CONVERT
from .helpers import open_files, stamp
from .helpers.base import WORD, line, many, obj
from .helpers.swap import pairs_in

DOC, BOOK, TEXT, MAIL = {".docx"}, {".xlsx", ".xlsm", ".csv"}, {".txt", ".md"}, {".eml", ".msg"}
ANY, READS = set(CONVERT) | set(config.PICTURES), set(config.SOURCE_EXTS) | set(config.PICTURES)
MOST = 6
LANGUAGES = {"English": r"\benglish\b|angļu|angliski|английск", "Latvian": r"\blatvian\b|latviešu|latviski|латышск", "Russian": r"\brussian\b|krievu|krieviski|русск", "Lithuanian": r"\blithuanian\b|lietuviešu|lietuviski|литовск", "Estonian": r"\bestonian\b|igauņu|igauniski|эстонск",
             "German": r"\bgerman\b|vācu|vāciski|немецк", "Polish": r"\bpolish\b|poļu|poliski|польск", "Ukrainian": r"\bukrainian\b|ukraiņu|ukrainiski|украинск", "French": r"\bfrench\b|franču|franciski|французск", "Spanish": r"\bspanish\b|spāņu|spāniski|испанск"}


@dataclass(frozen=True)
class Job:
    text: str                       # for the model
    takes: frozenset                # endings of its files
    makes: str                      # ending of the result, "same" = as what went in
    least: int = 1                  # files
    most: int = 30
    words: str = ""                 # how people ask for it


def _job(text, takes, makes, words="", least=1, most=30) -> Job:
    return Job(text, frozenset(takes), makes, least, most, words)


JOBS = {
    "hide": _job("hides names, codes, accounts and addresses in a copy", DOC | TEXT | {".pdf"} | set(config.PICTURES), "same", r"\bhide\b|anonymi[sz]|\bredact|(?:remove|delete|black out) (?:the |all )?(?:names|private|personal)|paslēp|noslēp|aizklāj|anonimiz|izdzēs\w* (?:vārdus|personas)|скр[ыо]\w*|спря[чт]|обезлич|убери имена", most=1),
    "back": _job("puts names back that Klade has hidden before", DOC | TEXT, "same", r"(?:names|vārdus|имена)[^.]{0,20}(?:\bback\b|atpakaļ|обратно)|(?:restore|atjauno|верни)[^.]{0,20}(?:names|vārd|имена)", most=1),
    "translate": _job("translates a Word file, needs a language", DOC, ".docx", r"translat|(?:pār)?tulko|перев[ео]д|перевест", most=1),
    "proof": _job("corrects spelling and grammar of a Word file", DOC, ".docx", r"proofread|spelling|grammar|typos|(?:correct|fix)\w*[^.]{0,20}(?:mistake|error|text|letter)|(?:izlabo|labo|salabo)\w*[^.]{0,20}(?:kļūd|tekst|vēstul)|(?:исправь|поправь)\w*[^.]{0,20}(?:ошиб|текст|письм)|pareizrakst|gramatik|drukas kļūd|орфограф|грамматик|опечат", most=1),
    "excel": _job("turns a document into an Excel workbook", ANY - BOOK, ".xlsx", r"\bexcel\b|\bxlsx?\b|эксель"),
    "pdf": _job("turns a file into a PDF", ANY, ".pdf", r"\bpdf\b|пдф"),
    "word": _job("turns a PDF, a scan or a photo into a Word file that can be changed", {".pdf"} | set(config.PICTURES), ".docx", r"(?:\binto|\bto|\bas) (?:an? )?(?:editable )?(?:word|docx)\b|(?:\buz|\bpar) (?:rediģējam\w+ )?(?:word|docx)|\bв (?:редактируем\w+ )?(?:word|docx|ворд)"),
    "digest": _job("sums a long file up on one page, with the numbers of the pages", READS, ".docx", r"\bsummar(?:y|i[sz]e)|\bsum\b[^.]{0,30}\bup\b|(?:main|key|most important) (?:points|things)|\btl;?dr\b|kopsavilk\w*|apkopo\w*|(?:galven\w+|svarīgāk\w+) (?:punkt|domas|lietas)|резюм\w+|кратк\w+ (?:содержан|излож)\w*|суммируй|главн\w+ (?:мысл|пункт)\w*"),
    "minutes": _job("writes the minutes of a meeting from rough notes: topics, decisions, tasks", READS, ".docx", r"\bminutes\b[^.]{0,30}(?:meeting|notes)|(?:meeting|notes)[^.]{0,30}\bminutes\b|\bprotokol\w*|\bпротокол\w*"),
    "swap": _job("changes the same words in all files: a new address, name or year. Write into wish what becomes what, one per line: old words -> new words", set(open_files.EXTS), "same"),
    "summarize": _job("makes slides (PowerPoint) from a report", READS, ".pptx", r"\bslides?\b|presentation|power ?point|pptx|prezentācij|slaid|презентац|слайд"),
    "check": _job("looks for wrong totals and amounts in a report. For sentences that contradict each other say so in wish", ANY, ".docx", r"contradict|pretrun|противореч|(?:check|audit|find)[^.]{0,40}(?:mistake|error|total|sum)|(?:pārbaud|atrod)\w*[^.]{0,40}(?:kļūd|summ)|провер\w*[^.]{0,40}(?:ошиб|сумм)|найди ошибки", most=1),
    "compare": _job("shows what changed between two files", ANY, ".xlsx", r"compar|differen\w+ between|salīdzin(?!āšanas akt)|atšķirīb|сравн|различи", 2, 2),
    "match": _job("matches two lists row by row, by number and amount", ANY, ".xlsx", r"match[^.]{0,20}lists?|reconcil(?!\w* statement)|saskaņo\w*[^.]{0,20}(?:sarakst|kontu)|(?<!акт )(?<!акты )(?<!акта )сверк|сверь", 1, 2),
    "pages": _job("joins, splits, turns, removes or reorders PDF pages. Say in wish what to do", {".pdf"} | set(config.PICTURES), ".pdf", r"(?:join|merge|combine|split|rotate|turn(?![^.]{0,40}\binto\b)|remove|delete|reorder)[^.]{0,30}(?:pages?|pdfs?)|(?:apvieno|sadal|pagriez|izņem|izdzēs)\w*[^.]{0,30}(?:lap|pdf)|(?:объедин|раздел|поверн|удал)\w*[^.]{0,30}(?:страниц|pdf)"),
    "dates": _job("puts dates and deadlines into a calendar file", ANY, ".ics", r"calendar|deadlines?|\bdates\b|kalendār|termiņ|календар|сроки"),
    "contract": _job("explains a contract in plain words: costs, notice, unusual terms", ANY, ".docx", r"(?:read|explain|understand|unusual|plain)[^.]{0,40}contract|contract[^.]{0,40}(?:plain|explain|mean|unusual)|līgum\w*[^.]{0,40}(?:vienkārš|nozīm|paskaidro|izskaidro)|(?:izlasi|paskaidro|izskaidro)[^.]{0,30}līgum|договор\w*[^.]{0,40}(?:прост|объясн|значит)|(?:объясни|прочитай)[^.]{0,30}договор"),
    "explain": _job("explains why the profit changed and drafts the management report of an annual report", ANY, ".docx", r"management report|vadības ziņojum|отч[её]т руководства|(?:why|kāpēc|почему)[^.]{0,60}(?:profit|result|sales|peļņ|rezultāt|apgrozījum|прибыл|выручк)|explain[^.]{0,20}numbers|(?:paskaidro|izskaidro)[^.]{0,20}skaitļ|объясни[^.]{0,20}(?:цифр|числ)", most=1),
    "next": _job("turns this year's report into an empty one for next year", DOC | BOOK, ".docx", r"next year.?s? report|nākam\w+ gada pārskat|отч[её]т на следующий год", most=2),
    "ask": _job("answers a question about the files, put the question into wish", READS, "", r""),
    "write": _job("writes a new file: a letter, a plan, a summary. Put the whole wish into wish. Only when no other job fits", READS, ".docx", r"^(?:please )?(?:write|draft|compose)\b|^(?:lūdzu )?(?:uzraksti|sagatavo|sacer)\w*|^(?:пожалуйста )?(?:напиши|составь|подготовь)", 0, 1),
    "letters": _job("writes one letter for each row of a table, from a Word letter and an Excel table", DOC | BOOK, ".docx", r"(?:letters?|vēstul|письм)[^.]{0,40}(?:each|every|table|katr|tabul|кажд|таблиц)", 2, 2),
    "form": _job("fills in an empty Word form from the other files", READS, ".docx", r"\bfill\b|aizpild|заполн"),
    "bill": _job("opens a new invoice the user writes to a customer. Buyer, goods and prices go into wish", set(), ".pdf", r"(?:make|write|create|issue)[^.]{0,15}(?:an? )?invoice (?:for|to)|(?:izraksti|uztaisi|sagatavo)\w*[^.]{0,15}rēķinu (?!tabul)|(?:выпиши|создай|сделай)[^.]{0,15}сч[её]т (?:для|на)", 0, 0),
    "calc": _job("calculates with the columns of a table: net salary and taxes, vacation and sick pay, VAT, late interest, exchange rates, depreciation, totals by group. What to calculate goes into wish", ANY, ".xlsx",
                 r"\bcalculat|\bcompute\b|payroll|(?:aprēķin|izrēķin|sarēķin)\w*|рассчита|посчита|вычисли", most=1),
    "pay": _job("makes a payment file for the internet bank from a list of salaries or bills with account numbers", ANY, ".xml", r"payment files?|bank files?|\bsepa\b|pain\.001|maksājumu fail\w*|файл\w* платеж\w*|платёжн\w+ файл\w*", most=1),
    "slips": _job("makes a payslip for each employee from a list of salaries or hours", ANY, ".pdf", r"pay ?slips?|algas? lapiņ\w*|расч[её]тн\w+ лист\w*", most=1),
    "balance": _job("makes reconciliation statements: invoices, payments and the balance of each partner, to be signed", ANY | {".xml"}, ".pdf", r"reconciliation statements?|statements? of account|salīdzināšanas akt\w*|акт\w* сверки"),
    "partners": _job("checks VAT numbers and companies of partners in the public registers", ANY, ".xlsx", r"\bvies\b|check[^.]{0,25}(?:partners?|vat (?:numbers?|no))|pārbaud\w*[^.]{0,25}(?:partner|pvn nu)|провер\w*[^.]{0,25}(?:партн[её]р|номер\w* ндс)"),
    "invoices": _job("puts invoices into one Excel table", ANY | {".xml"}, ".xlsx", r"invoices?[^.]{0,30}(?:table|list|excel)|(?:table|list)[^.]{0,20}invoices|rēķin\w*[^.]{0,30}(?:tabul|sarakst)|(?:tabul|sarakst)\w*[^.]{0,20}rēķin|счет\w*[^.]{0,30}таблиц|таблиц\w*[^.]{0,20}счет"),
    "receipts": _job("puts receipts and photos of receipts into a table of expenses", ANY, ".xlsx", r"receipts?|expenses?|\bček\w*|kvīt\w*|izdevumu tabul|\bчек\w*|расход"),
    "bank": _job("sorts the payments of a bank statement into categories", ANY | {".xml"}, ".xlsx", r"(?:sort|categor|kārto|šķiro|sakārto|рассорт|отсорт)[^.]{0,40}(?:payment|statement|maksājum|izrakst|платеж|выписк)|bank statement|konta izrakst|банковск\w+ выписк"),
    "accounts": _job("proposes bookkeeping accounts (debit, credit) for invoices and payments", ANY | {".xml"}, ".xlsx", r"bookkeeping|\bentries\b|\bdebit|grāmatojum|kontē|iegrāmato|debet|проводк|дебет"),
    "paid": _job("shows which invoices are paid, needs invoices and a bank statement", ANY | {".xml"}, ".xlsx", r"which[^.]{0,30}(?:paid|unpaid)|\bunpaid\b|(?:kuri|kas)[^.]{0,30}apmaksāt|neapmaksāt|какие[^.]{0,30}оплачен|неоплачен", 2),
    "join": _job("puts the rows of many tables under each other in one Excel table, with sums by file", ANY, ".xlsx", r"(?:\bjoin|merge|combine|consolidate|put together)\w*[^.]{0,30}(?:tables?|excel|sheets?|months?|lists?)|one table (?:out )?of|(?:apvieno|saliec|savieno)\w*[^.]{0,30}(?:tabul|excel|mēneš|sarakst)|(?:объедин|свед|слей)\w*[^.]{0,30}(?:таблиц|excel|эксель|месяц|списк)"),
    "stamp": _job("puts a stamp (true copy, paid, received, approved), the signature of the user, page numbers or a watermark on pages. Say in wish what", set(stamp.EXTS), ".pdf",
                  r"\bstamp|\bsign(?:ed|ature)?\b|watermark|page numbers?|true copy|zīmog\w*|\bparakst(?:i|ī|u|s)\w*|ūdenszīm\w*|kopija pareiza|(?:numurē|lapu numur|lappušu numur)\w*|штамп\w*|печат[ьи]\b|подпи[шс]\w*|водян\w*|номера страниц|пронумер\w*"),
    "hours": _job("makes the timesheet of a month: hours of every employee, holidays, vacations, sick leave. Month and absences go into wish", ANY, ".xlsx", r"time ?sheets?|working hours|darba laika uzskait\w*|(?:stundu|darba laika) tabel\w*|\bтабел\w*|уч[её]т рабочего времени", least=0),
    "names": _job("gives files names that say what is in them, and sorts them into folders", READS | {".xml"} | ANY | MAIL, "", r"renam|(?:sort|name|organi[sz]e)[^.]{0,20}files|pārsauc|pārdēvē|(?:sakārto|nosauc)[^.]{0,20}failus|переимен|(?:рассортируй|назови)[^.]{0,20}файлы"),
    "mail": _job("sums an e-mail up and drafts an answer. What the answer should say goes into wish", MAIL, "", r"\breply\b|\banswer (?:this|the|to)|e-?mail|atbild\w*|e-?past|ответь|ответ на|письмо", most=1),
}
MANY = {"word", "swap", "stamp"}                                         # one result for each file, so the next step would get them in a zip
LAST = {"ask", "names", "mail", "dates", "bill", "pay"}               # nothing can follow, their result is no document
_THEN = re.compile(r"\s*(?:[,;.]\s*)?(?:\band then\b|\bafter that\b|\bthen\b|\bun (?:tad|pēc tam)\b|\bpēc tam\b|\btad\b|\bи (?:потом|затем)\b|\bпотом\b|\bзатем\b)\s*|\s*;\s*|\s*[,.]\s+(?=[^\W\d_])|\s+(?:and|un|и)\s+", re.I)
_CLASH = re.compile(r"contradict|pretrun|противореч", re.I)
_BUT = re.compile(r"\bbut\b|except|without|\bonly\b|\bnot\b|leave|keep|with (?:a|the)|\bbet\b|izņemot|\bbez\b|\btikai\b|atstāj|кроме|только|\bбез\b|\bно\b|\bоставь|\d", re.I)

SYSTEM = """You plan which jobs of an office program do what the user wants. The program carries them out one after the other.
Rules:
- Use as few steps as possible, usually one or two, in the right order. Each step gets the result of the one before.
- "wish": what is special about this step, in the words of the user, for example "leave the name of the director". "" when the job alone does it.
- "language": only for translate, summarize, digest and minutes, otherwise "".
- "kind": what a new file becomes, only for write, otherwise "".
- For a question about the files use ask.
- When none of the jobs does it, answer with an empty list and say in "cannot" why, one short sentence in the language of the user.
- Reply with ONE JSON object only."""


def _language(text: str) -> str:
    return next((k for k, find in LANGUAGES.items() if re.search(find, text, re.I)), "")


def step(job: str, wish: str = "", language: str = "", kind: str = "") -> dict:
    return {"job": job, "wish": line(wish, 1000), "language": language if language in LANGUAGES else "", "kind": kind if kind in ("docx", "pdf", "xlsx", "pptx") else ""}


def _rest(text: str, pairs: list) -> str:
    """What the wish says besides the words that are changed. "A -> B, then make a PDF of it" is more than one job."""
    for p in pairs:
        text = text.replace(p["old"], " ", 1)
    return re.sub(r"[\"“”„«»][^\"“”„«»]*[\"“”„«»]", " ", text)


def by_words(text: str, exts: list) -> list:
    """The steps of a short, clear wish, or an empty list when that is not sure"""
    if (pairs := pairs_in(text)) and not any(j.words and re.search(j.words, _rest(text, pairs), re.I) for j in JOBS.values()):
        return [step("swap", "; ".join(f"{p['old']} -> {p['new']}" for p in pairs))]
    text = line(text, 600)
    if re.match(JOBS["write"].words, text, re.I) and not any(re.search(JOBS[k].words, text, re.I) for k in ("explain", "bill", "mail", "form", "pay", "slips", "balance", "hours", *(("digest", "minutes") if exts else ()))):
        kind = "pptx" if re.search(JOBS["summarize"].words, text, re.I) else "xlsx" if re.search(r"\bexcel\b", text, re.I) else "pdf" if re.search(r"\bpdf\b", text, re.I) else "docx"
        return [step("write", text, kind=kind)] if len(exts) < 2 else []
    if exts and text.endswith("?") and not any(re.search(JOBS[k].words, text, re.I) for k in ("explain", "compare", "paid")):
        return [step("ask", text)] if set(exts) <= JOBS["ask"].takes else []
    out = []
    for part in (p for p in _THEN.split(text) if p and p.strip()):
        found = [k for k, j in JOBS.items() if j.words and k != "write" and re.search(j.words, part, re.I)]
        if len(found) > 1:                                      # "a table of the invoices in Excel" is one job
            found = [k for k in found if k not in ("excel", "pdf")] or found
        if len(found) > 1:
            found = [k for k in found if k not in ("word", "write")] or found
        if len(found) > 1 and exts:
            found = [k for k in found if any(e in JOBS[k].takes for e in exts)] or found
        if "calc" in found:                                     # "calculate the VAT of the invoices"
            from .helpers.calc import heard
            calc, _, all_ = heard(part)
            if not calc or not all_:
                return []
            out.append(step("calc", part))
            continue
        if len(found) != 1 or len(part.split()) > 9 or _BUT.search(part):
            return []
        language = _language(part)
        if found[0] == "translate" and not language:
            return []
        out.append(step(found[0], part if found[0] in ("stamp", "hours") or found[0] == "check" and _CLASH.search(part) else "", language=language if found[0] in ("translate", "summarize", "digest", "minutes") else ""))
    return out if 0 < len(out) <= MOST else []


def asked(llm, text: str, files: list) -> tuple:
    """(steps, why it cannot be done) from the model. files: [(name, kind)]"""
    exts = [Path(n).suffix.lower() for n, _ in files]
    use = [k for k, j in JOBS.items() if j.least == 0 or not files or any(e in j.takes for e in exts) or not any(e in j.takes for e in exts) and k in ("translate", "proof", "letters", "pages", "back", "next")]
    told = "\n".join(f"- {k}: {JOBS[k].text}" for k in use)
    listed = "\n".join(f"- {line(n, 80)}{f' ({k})' if k else ''}" for n, k in files[:30]) or "(none yet)"
    data = llm.complete_json(SYSTEM, f"JOBS\n{told}\n\nFILES\n{listed}\n\nREQUEST: {line(text, 2000)}\n\nJSON shape: {{\"steps\":[{{\"job\":\"hide\",\"wish\":\"\",\"language\":\"\",\"kind\":\"\"}}],\"cannot\":\"\"}}", 700,
                             obj(steps=many(obj(job={"enum": use}, wish=WORD, language={"enum": ["", *LANGUAGES]}, kind={"enum": ["", "docx", "pdf", "xlsx", "pptx"]}), MOST), cannot=WORD))
    steps = []
    for x in data.get("steps", []) if isinstance(data, dict) else []:
        if isinstance(x, dict) and x.get("job") in JOBS:
            s = step(x["job"], x.get("wish", ""), x.get("language", ""), x.get("kind", ""))
            if s["job"] in ("write", "ask") and not s["wish"]:
                s["wish"] = line(text, 1000)
            if s["job"] == "translate" and not s["language"]:
                s["language"] = _language(text)
            if not steps or steps[-1]["job"] != s["job"]:
                steps.append(s)
    return steps, line(data.get("cannot"), 300) if isinstance(data, dict) and not steps else ""


def problem(steps: list, exts: list) -> str:
    """Why these steps cannot be carried out with these files, or nothing. exts: endings of the files"""
    now = list(exts)
    for i, s in enumerate(steps):
        j = JOBS[s["job"]]
        if i and steps[i - 1]["job"] in LAST:
            return "Nothing can follow after a step that makes no document."
        if s["job"] == "translate" and not s["language"]:
            return "Say into which language."
        if j.most == 0 or not now and j.least == 0:
            now = [j.makes] if j.makes else []
            continue
        if not now:
            return "Add a file first."
        if len(now) < j.least:
            return "Two files are needed for this."
        if len(now) > j.most:
            return "This works with one file at a time." if j.most == 1 else "This works with two files."
        wrong = next((e for e in now if e not in j.takes), None)
        if wrong is not None:
            if s["job"] in ("translate", "proof"):
                return "Klade translates and corrects Word files only."
            return f"This job cannot read {wrong} files."
        if s["job"] in MANY and len(now) > 1 and i + 1 < len(steps):
            return "This works with one file at a time."
        if s["job"] == "form" and ".docx" not in now:
            return "Add the form as a Word file."
        now = [now[0] if j.makes == "same" else f".{s['kind']}" if s["job"] == "write" and s["kind"] else j.makes] if j.makes else []
    return ""


def plan(text: str, files: list, model) -> dict:
    """{"steps", "cannot", "problem", "by"}. files: [{"name", "kind"}], model: () -> LLM or None"""
    given = [(line(f.get("name"), 200), line(f.get("kind"), 20)) for f in files if isinstance(f, dict)]
    exts = [Path(n).suffix.lower() for n, _ in given]
    steps, cannot, by = by_words(text, exts), "", "words"
    if not steps or problem(steps, exts) and exts:
        llm = model()
        if llm is not None:
            more, cannot = asked(llm, text, given)
            if more or not steps:
                steps, by = more, "ai"
        elif not steps:
            cannot = "no model"
    return {"steps": steps, "cannot": cannot, "problem": problem(steps, exts) if steps else "", "by": by}
