"""An amount in words, as it stands on Latvian invoices: "Viens tūkstotis divi simti trīsdesmit četri eiro un 56 centi"."""
from decimal import Decimal

_LV = "nulle viens divi trīs četri pieci seši septiņi astoņi deviņi desmit vienpadsmit divpadsmit trīspadsmit četrpadsmit piecpadsmit sešpadsmit septiņpadsmit astoņpadsmit deviņpadsmit".split()
_LV_TENS = "divdesmit trīsdesmit četrdesmit piecdesmit sešdesmit septiņdesmit astoņdesmit deviņdesmit".split()
_EN = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
_EN_TENS = "twenty thirty forty fifty sixty seventy eighty ninety".split()
_RU = "ноль один два три четыре пять шесть семь восемь девять десять одиннадцать двенадцать тринадцать четырнадцать пятнадцать шестнадцать семнадцать восемнадцать девятнадцать".split()
_RU_TENS = "двадцать тридцать сорок пятьдесят шестьдесят семьдесят восемьдесят девяносто".split()
_RU_HUNDREDS = "сто двести триста четыреста пятьсот шестьсот семьсот восемьсот девятьсот".split()


def _one(n: int) -> bool:
    """1, 21, 101, but not 11"""
    return n % 10 == 1 and n % 100 != 11


def _ru(n: int, one: str, few: str, many: str) -> str:
    return one if _one(n) else few if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14) else many


def _small(n: int, lang: str, she: bool = False) -> str:
    """1 to 999. she: Russian thousands are feminine"""
    words, tens = {"lv": (_LV, _LV_TENS), "ru": (_RU, _RU_TENS)}.get(lang, (_EN, _EN_TENS))
    out, hundreds, rest = [], n // 100, n % 100
    if hundreds:
        out.append(_RU_HUNDREDS[hundreds - 1] if lang == "ru" else f"{words[hundreds]} {'simts' if hundreds == 1 else 'simti'}" if lang == "lv" else f"{words[hundreds]} hundred")
    if rest:
        ones = ["", "одна", "две"][rest % 10] if she and rest % 10 in (1, 2) and rest // 10 != 1 else words[rest % 10]
        out.append((ones if rest < 10 else words[rest]) if rest < 20 else tens[rest // 10 - 2] + ("" if not rest % 10 else ("-" if lang == "en" else " ") + ones))
    return " ".join(out)


def whole(n: int, lang: str) -> str:
    """0 to 999 999 999"""
    if not n:
        return {"lv": _LV, "ru": _RU}.get(lang, _EN)[0]
    millions, thousands, rest = n // 1_000_000, n // 1000 % 1000, n % 1000
    out = []
    if millions:
        out.append(f"{_small(millions, lang)} " + {"lv": "miljons" if _one(millions) else "miljoni", "ru": _ru(millions, "миллион", "миллиона", "миллионов")}.get(lang, "million"))
    if thousands:
        out.append(_small(thousands, lang, lang == "ru") + " " + {"lv": "tūkstotis" if _one(thousands) else "tūkstoši", "ru": _ru(thousands, "тысяча", "тысячи", "тысяч")}.get(lang, "thousand"))
    if rest:
        out.append(_small(rest, lang))
    return " ".join(out)


def spoken(amount: Decimal, lang: str) -> str:
    total = int((abs(amount) * 100).to_integral_value())
    euros, cents = total // 100, total % 100
    if lang == "lv":
        text = f"{whole(euros, lang)} eiro un {cents:02d} {'cents' if _one(cents) else 'centi'}"
    elif lang == "ru":
        text = f"{whole(euros, lang)} евро {cents:02d} {_ru(cents, 'цент', 'цента', 'центов')}"
    else:
        text = f"{whole(euros, lang)} {'euro' if euros == 1 else 'euros'} and {cents:02d} {'cent' if cents == 1 else 'cents'}"
    text = {"lv": "mīnus ", "ru": "минус "}.get(lang, "minus ") * (amount < 0) + text
    return text[0].upper() + text[1:]
