"""Small models slip into English in the middle of a Latvian report, invent words with Latvian endings, and find rules of accounting
worth ten slides. What can be seen without understanding the text is caught here."""
import os
import re

from ..content import Document
from ..convert.words import LATVIAN, RUSSIAN, of
from .verify import tokens

NAMES = {id(LATVIAN): "Latvian", id(RUSSIAN): "Russian"}
_ENGLISH = {"the", "of", "and", "is", "was", "were", "are", "to", "in", "for", "with", "by", "from", "has", "have", "had", "on", "at", "as", "its", "that", "this", "will", "be"}
# words of slide titles that need not stand in the report, by their beginnings
_USUAL = {"Latvian": """pieau palie samaz saruk krita augus auga augšu uzlab pasli stabi galve svarī nozīm lielā liela lieli mazāk mazin vairā gada gadā gadu gados salīd rezul rādīt plāni nākot kopsa pārsk ieņēm izdev izmak peļņa peļņu peļņas zaudē finan uzņēm
 sabie darbī klien tirgu tirgo pārdo apgro veido sasni sasta tikai puse trešd ceturt divas divi trīs četri pieci viens viena galve būtis notei ietek riski risks saist aktīv pasīv kapit naudas nauda krāju debit kredi nodok algas alga darbin persp turpi attīs noslē
 saglab uztur veicin ietekm risin uzlab nepiec svarīg būtisk spēcīg strauj lēnāk vislie augstā augstāk zemāk zemā papild palīd ļauj rada radīj izveid izaug izauga maina mainī maiņa bilanc pašu īster ilgter īpaš atšķir nemain paliek panāk sniedz notik iznāk virzīb daļa daļas vidēj summa skait
 kopā kopēj starp pirms pēc visi visas visa jauna jauns jaunā atbil nodro kontr vērtī vērtē uzska norād lēmum ieteik mērķi mērķa iespē līmen līmeņ tendē dinam pamat struk sadal avoti avots""",
          "Russian": """рост раст вырос увели сниз сокра упал упала улучш ухудш стаби главн важн больш меньш более менее года году годы сравн резул показ планы план будущ итоги итог отчет отчёт доход расхо затра прибы убыт финан компа общес деяте клиен рынок рынке продаж
 оборо соста дости тольк полов треть четве важны влиян риски риск обяза актив пасси капит деньг запас дебит креди налог зарпл сотру персп разви между перед после все всех новый новая новое контр стоим оценк решен рекоме цели цель возмож уровн тенде динам основ струк распр источ"""}
_USUAL = {k: tuple(v.split()) for k, v in _USUAL.items()}
POLICY = re.compile(r"grāmatvedības (?:princip|politik)|novērtē|atzīšan|pārvērtē|sagatavošanas|pamatnostād|pieņēmum\w* un|aplēs|saistītās puses|posteņ\w* (?:pār)?klasific|ilgtermiņa un īstermiņa|"
                    r"accounting polic|basis of (?:preparation|presentation)|\brecognition\b|\bmeasurement\b|estimates and|related parties|учётн\w+ политик|учетн\w+ политик|принцип\w* учёта|признани|оценк\w+ (?:актив|запас)|основ\w+ подготовки", re.I)
# signatures, stamps, a line that only opens a list, a sum without a word of what it is
_IDLE = re.compile(r"_{4,}|(?:elektronisk\w+|electronic\w*|электронн\w+) (?:parakst|sign|подпис)|laika zīmog|^\W*(?:kopā|total|итого|всего)\W*[\d\s.,()−-]+\s?\S{0,4}$|:\s*$|neatņemama|integral part of|неотъемлем|parakstīja\b", re.I)
_LOOSE = re.compile(r"(?<![\d.,/-])\d{4,9}(?=[ \u00a0]?(?:EUR|USD|GBP|€|eiro|евро|euro)\b)")


# the examples in prompts.py. A weak model takes them for its own title
_EXAMPLE = re.compile(r"electric vans?\b|elektrisk\w* (?:furgon|transportlīdzek|automaš|auto)|elektro(?:furgon|auto|mobi)|электрическ\w* (?:фургон|автомоб|машин)|электро(?:фургон|мобил)|"
                      r"(?:almost|nearly) half of (?:all |the )*sales|gandrīz pus\w* .{0,14}pārdoš|почти половин\w* .{0,14}продаж", re.I)


def copied(text: str, report: str) -> bool:
    return bool(_EXAMPLE.search(text)) and not _EXAMPLE.search(report)


def idle(text: str) -> bool:
    letters = [c for c in text if c.isalpha()]
    return bool(_IDLE.search(text)) or len(letters) > 25 and sum(c.isupper() for c in letters) > 0.8 * len(letters)


def spaced(text: str) -> str:
    """318452 EUR -> 318 452 EUR"""
    return _LOOSE.sub(lambda m: f"{int(m[0]):,}".replace(",", "\u00a0") if m[0][0] != "0" else m[0], text)


def language(doc: Document) -> str:
    """"Latvian" or "Russian" when the report is in one of them, otherwise empty: then the model is only told to keep the language."""
    return NAMES.get(id(of(doc.plain_text())), "")


def foreign(text: str, lang: str) -> bool:
    """A sentence that is clearly not in the language of the report."""
    words = re.findall(r"[^\W\d_]+", text.lower())
    if len(words) < 3 or not lang:
        return False
    if lang == "Russian":
        return sum(bool(re.search("[а-яё]", w)) for w in words) < 0.4 * len(words)
    if re.search("[а-яё]", text.lower()):
        return True
    english = sum(w in _ENGLISH for w in words)
    return english >= max(1 if len(words) <= 6 else 2, 0.18 * len(words)) and not re.search("[āčēģīķļņšūž]", text.lower())


class Vocabulary:
    """The words of the report by their beginnings, because endings change."""

    def __init__(self, doc: Document, lang: str):
        self.lang = lang if lang in _USUAL else ""
        self.usual, self.words = _USUAL.get(self.lang, ()), {}
        for t in set(tokens(doc.plain_text())) if self.lang else ():
            self.words.setdefault(t[:4], set()).add(t)

    def strange(self, title: str) -> list:
        """Words of a title that are neither in the report nor usual ones. Names and short words are left alone."""
        if not self.lang:
            return []
        return [w for i, w in enumerate(re.findall(r"[^\W\d_]+", title)) if len(w) > 4 and not self._known(w.lower()) and not (i and w[0].isupper())]

    def _known(self, word: str) -> bool:
        """An ending has four letters at most: "novērtējamība" is not a form of "novērtējums"."""
        if word.startswith(self.usual):
            return True
        near = self.words.get(word[:4], ())
        return any(len(word) - len(os.path.commonprefix([word, w])) <= min(4, len(word) - 4) for w in near)


def fewer_policies(points: list, most: int = 4) -> list:
    """How amounts are valued is in every annual report and rarely what a presentation is about: a few of these statements are enough."""
    own = [p for p in points if POLICY.search(p.heading)]
    if len(own) <= most or len(own) == len(points):
        return points
    best = sorted(own, key=lambda p: -len(re.findall(r"\d", p.text)))[:most]
    return [p for p in points if p not in own or p in best]
