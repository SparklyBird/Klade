from typing import Annotated, Literal, Optional

from pydantic import BaseModel, Field


class ProviderConfig(BaseModel):
    mode: Literal["api", "local"] = "api"
    api_key: str = ""
    provider: Optional[str] = None          # override auto-detection
    model: Optional[str] = None
    base_url: Optional[str] = None          # OpenAI-compatible endpoint (Ollama, LM Studio, ...)
    model_path: str = ""                    # local .gguf file
    writer_path: str = ""                   # another one for texts in Latvian. Few small models write it well, and those understand less
    n_ctx: int = Field(8192, ge=2048, le=262144)
    n_gpu_layers: int = Field(-1, ge=-1, le=1000)


class Format(BaseModel):
    """How one kind of text is set. What is left empty stays as in the example deck or design."""
    font: str = Field("", max_length=64, pattern=r"^[^\x00-\x1f<>&\"+]*$")
    size: Optional[float] = Field(None, ge=6, le=96)
    color: str = Field("", pattern=r"^(|[0-9A-F]{6})$")
    bold: Optional[bool] = None
    italic: Optional[bool] = None
    underline: Optional[bool] = None
    align: Literal["", "l", "ctr", "r"] = ""
    fill: str = Field("", pattern=r"^(|[0-9A-F]{6})$")            # bars of a chart, header of a table

    def over(self, other: "Format") -> "Format":
        """This one, with its gaps filled from another."""
        return other.model_copy(update={k: v for k, v in self if v not in ("", None)})


Part = Literal["title", "text", "number", "caption", "table", "chart"]
# "all", "cover", or the number of a section in the plan
Formats = dict[Annotated[str, Field(pattern=r"^(all|cover|\d{1,3})$")], dict[Part, Format]]


DESIGN = r"^[a-z]{0,12}(#[0-9A-Fa-f]{6})?$"


class SheetOptions(BaseModel):
    """How a document becomes an Excel workbook or a PDF."""
    look: str = Field("word", pattern=DESIGN)             # a built-in look, with an own main color behind "#"
    paper: Literal["same", "own"] = "same"                 # of a PDF: as in Word or Excel, or in the look
    layout: Literal["tables", "one"] = "one"               # everything on one sheet, or each table on its own
    live: bool = True                                      # totals as formulas
    text: Literal["", "left", "justify", "center", "right"] = ""       # the text between the tables, "" = as in the document
    saved: str = Field("", pattern=r"^(|[0-9a-f]{12})$")   # one of the user's own styles, for what the chat changed in it


class HelperOptions(BaseModel):
    """What the user says to one of the helpers before it starts."""
    request: str = Field("", max_length=4000)              # a question, or what the new file should be about
    task: Literal["", "proof", "translate", "short", "normal", "long"] = ""
    language: str = Field("", max_length=40)
    output: Literal["docx", "pdf", "xlsx", "pptx"] = "docx"
    folder: str = Field("", max_length=1000)               # to look for words in, a path on this computer
    scans: bool = True                                     # read pictures and scans in it too, that takes longer
    window: Literal["en", "lv", "ru"] = "en"               # the language Klade speaks: names of columns and categories


RULES = ("sums", "statements", "text", "small", "typing")
Said = Annotated[str, Field(max_length=120)]


class CheckOptions(BaseModel):
    """What a check looks for."""
    rules: list[Literal["sums", "statements", "text", "small", "typing"]] = Field(list(RULES), max_length=5)
    rounding: int = Field(0, ge=0, le=100)                 # a sum that is off by no more is only rounded
    gone: list[Said] = Field([], max_length=20)            # words that must not be in the file any more: the old name, the old board
    there: list[Said] = Field([], max_length=20)           # and words that have to be
    closer: bool = False                                   # the model reads the text afterwards


class CompareOptions(BaseModel):
    """How two files are compared, and what of it is shown."""
    how: Literal["", "years", "versions"] = ""             # "" = the years in the tables say it
    numbers: bool = True
    texts: bool = True
    digits: bool = True                                    # also sentences in which only a number or a date is another one
    skip: Literal["", "1", "10", "1%", "5%", "10%"] = ""   # differences up to this are left out


class JobOptions(BaseModel):
    mode: Literal["summarize", "restyle", "convert", "check", "compare", "ask", "invoices", "bank", "letters", "proof", "write", "paid", "next", "hide", "back", "pages", "dates", "bill", "match", "calc", "pay", "slips", "balance", "partners", "receipts", "accounts", "explain", "contract", "form", "names", "mail", "word", "swap", "digest", "minutes", "hours", "join", "stamp", "find"] = "summarize"
    helper: HelperOptions = HelperOptions()
    output: Literal["auto", "pptx", "docx", "xlsx", "pdf"] = "auto"
    sheet: SheetOptions = SheetOptions()
    slides: Optional[int] = Field(None, ge=3, le=60)
    language: str = Field("", max_length=40)
    audience: str = Field("", max_length=120)
    strict_numbers: bool = True
    follow: str = Field("", pattern=r"^(|mix|\d{1,4})$")   # slide of the example deck to copy, "mix" = all in turn, "" = the typical one
    design: str = Field("", pattern=DESIGN)  # built-in design when no example deck is given, "" = automatic, "tide#1F4E79" = with an own main color
    formats: Formats = {}                   # fonts, sizes and colors chosen in the window
    joined: bool = False                    # several photos are the pages of one document
    swap: bool = False                      # of two files to compare, the second one is the older
    check: CheckOptions = CheckOptions()
    compare: CompareOptions = CompareOptions()
    pictures: bool = True                   # reuse pictures from the report
    finance: bool = True                    # profit statement, balance sheet and ratios of an annual report get slides of their own
