# Klade

[![Tests](https://github.com/SparklyBird/Klade/actions/workflows/tests.yml/badge.svg)](https://github.com/SparklyBird/Klade/actions/workflows/tests.yml)

**Paperwork on your own computer.** Klade turns reports into slides, Word files into Excel and scans into Word, finds mistakes in annual reports, explains contracts and numbers, corrects and translates letters, and sorts invoices, receipts and bank statements. The AI is a model on your PC, so no document has to leave it.

*Klade* is Latvian for notebook.

![The first page of Klade](docs/start.png)

- **40 jobs in one window.** Drop a file, and Klade says what it is and which jobs fit. Or just say what you want.
- **A chat beside the result.** "A chart of turnover and costs", "all Rimi payments are groceries", "how much was spent on fuel?", "take out the second invoice".
- **Numbers are checked, not trusted.** A small model invents things. Every statement on a slide needs a sentence of the report behind it, with the same numbers. What does not fit is thrown away.
- **Most jobs need no AI at all:** checking, comparing, converting, the same change in many files, finding words in a whole folder, joining tables, timesheets, stamps, calculating salaries and VAT, payslips, payment files for the bank, matching lists, PDF pages, invoices.
- **English, Latvian and Russian** window, 12 color themes.
- **Real Office files come out:** PowerPoint with editable charts, Excel with formulas, Word with tracked changes.

## Examples

All files are in the [examples](examples) folder, so you can try each one. The page of almost every job also has a button that takes them: **Try it with an example** or **Take an example file**. The company in them is invented. The pictures are taken by a script, and the answers of the model in them are scripted too: real ones differ a little each time.

### Just say it

Drop `Rental agreement.docx` and write **hide the names, then translate it into Latvian**. Klade shows the steps first, and nothing starts before you click. The second step works with the file of the first one, and every step can be opened and changed afterwards.

![Two steps made from one sentence](docs/say.png)

Clear wishes are understood without AI. For the others the model picks from the list of jobs.

### A report becomes slides

Drop `Annual report 2025.docx` and choose **Slides**. Three pages of text and tables become eight slides. The key numbers, the profit statement and the balance sheet get their own, the growth in percent is calculated by Klade.

![Slides made from an annual report](docs/slides.png)

Then write in the chat what should be different:

| You write | What happens |
|---|---|
| Make all titles dark blue | All titles change at once |
| Shorten slide 6 | The model rewrites the lines, the numbers stay |
| Add a slide about the new pier | Facts are looked up in the report, each with its sentence |
| Put this on slide 3 (with a picture from the clipboard) | The picture stands on slide 3 |
| How many boats were rented out? | "412 boats", with the sentence it is from |

Drop a PowerPoint file of your company beside the report, and the slides get its look.

### Mistakes in an annual report

Drop `Annual report 2025.docx` and choose **Check for mistakes**. It has six mistakes on purpose, and no AI is needed to find them:

| Klade says | Why |
|---|---|
| A total does not add up | The rows above *Total current assets* give 77,450, the report says 74,750 |
| A total does not add up | *Total assets* is wrong because of it |
| An amount differs from its note | *Trade receivables* are 21,430 in the balance sheet and 20,980 in note 2 |
| It did not fall | The text says "Selling expenses fell in 2025.", the table has 20,700 for 2024 and 24,100 for 2025 |
| This date does not exist | 31.02.2026 |
| A typing mistake? | "aproved", maybe "approved" |

![Mistakes in an annual report](docs/check.png)

Type the right number and press **Correct in the Word file**. You get a copy with only that number changed, or your document with a comment at every place.

Open **Check** in the header first, and you choose what to look for:

![Before a check](docs/check_start.png)

- Add last year's report, and last year's amounts in the new one are checked against it.
- Write "Anna Miller" under **Must not be in it any more**, and Klade also looks through headers, footers and footnotes for the name.
- Write a registration number under **Has to be in it**, and Klade says when it is missing.

**Look for something else** changes all of this on the finished result.

**Read the text** asks the model for what no rule can find: sentences that contradict each other. The example has "The company has no loans." beside loans of 38,000 in the balance sheet, and "All 8 employees live in Northport." beside "On average 6 people worked for the company". Klade shows both places side by side, in a list of their own, because a model is wrong sometimes:

![Two places that contradict each other](docs/contradictions.png)

### Why the profit changed

Drop `Annual report 2025.docx` and choose **Explain the numbers**. Klade calculates what every line did to the result. The model puts it into words and looks for the reasons in your report. A sentence with a number of its own is thrown away, and so is one that says a cost fell when it grew.

![What raised and lowered the profit](docs/explain.png)

Below it stands a draft of the management report:

> In 2025 turnover came to 286,400 EUR, 13.7% more than in 2024 (251,800 EUR). The gross profit was 115,200 EUR (95,500 EUR in 2024), and the gross margin 40.2% (37.9% in 2024).

The business, the risks and the plans are taken from the report when they stand in it. What only you can know stays a yellow gap: `[What the board proposes to do with the profit of 31,900 EUR]`. The draft comes in Latvian, Russian or English, like the report.

### Word becomes Excel

Drop `Annual report 2025.docx` and choose **Excel**. Everything stands on one sheet and looks like the Word file. Amounts are real numbers, and totals are formulas:

| | A | B | C | D |
|---|---|---|---|---|
| 32 | Turnover | 3 | 286,400 | 251,800 |
| 33 | Cost of sales | | (171,200) | (156,300) |
| 34 | **Gross profit** | | `=SUM(C32:C33)` | `=SUM(D32:D33)` |

![A Word report as Excel](docs/excel.png)

### A scan becomes a Word file

Drop `Price list - scan.pdf` and choose **Word**. The text is read from the picture, and Klade builds the page again with real paragraphs, headings, lists and tables. PDFs work the same way, and there the fonts, colors and pictures come along too.

![A scan and the Word file made from it](docs/word.png)

"Plain, easy to change" leaves only text, headings and tables. When a word of the PDF is missing in the Word file, Klade names it.

### Charts, tables and circuit diagrams

The chat beside a workbook adds sheets to it:

| You write | What happens |
|---|---|
| A chart of turnover and profit | A real Excel chart, with its numbers beside it. Change a number, and the chart follows |
| A chart for each table | One for every table that has numbers |
| How many percent more than last year? | A new column with a formula in every cell |
| A table of all people and what they do | The model copies from the text, Klade looks up every cell. What the document does not say stays empty |
| Make it dark green, mark amounts above 1000 | Only the look changes |

It reads circuit diagrams too. Drop `Door sensor.pdf` and choose **Excel**. The notes, a list of all parts with their values and the pins of every IC come at once, without AI:

![Pins of a circuit diagram](docs/pins.png)

Klade follows the lines of the drawing itself, from pin to pin and from page to page, so nothing about the pins is guessed. A pin that cannot be followed is marked. This needs a PDF with drawn lines, as EasyEDA or KiCad save it, not a scan. For other parts write in the chat: "the pins of J1 and J2 too".

**Check for mistakes** compares the notes of a drawing with its lines: "SW1 is the reset button", but the pin RST goes to SW2. "R1 is 22k", but the drawing has 10k. That needs no AI either. **Read the text** lets the model compare the other notes.

### Notes become minutes

Drop `Notes of a meeting.txt` and choose **Meeting minutes**. The model puts the notes in order. A name, a date or a number that is not in the notes is thrown away, and what is missing stays yellow:

![Minutes made from rough notes](docs/minutes.png)

The result is a Word file with a table of tasks and lines to sign, and a calendar file with the days of the tasks.

### Typing mistakes

Drop `Letter with typing mistakes.docx` and choose **Proofread**. The result is a Word file with tracked changes.

> Before: Teh harbour is open evry day from April to October. Please book your berth at least two days bevore you arrive.
>
> After: **The** harbour is open **every** day from April to October. Please book your berth at least two days **before** you arrive.

![Corrections with tracked changes](docs/proofread.png)

What may have been right is only suggested, for example "short-term" instead of "long-term". Without a model Klade looks the words up in a dictionary.

### Where the money went

Drop `Bank statement.csv` and choose **Sort a bank statement**. Every payment gets a category, and the balance at the start plus all payments has to give the balance at the end.

![A bank statement by category](docs/bank.png)

Drop both invoices and the statement together and choose **Paid or not**:

| Invoice | Supplier | Total | State |
|---|---|---|---|
| HT-77 | Harbour Tools Ltd | 242.00 | paid on 10.10.2025 |
| HT-81 | Harbour Tools Ltd | 423.50 | not paid, overdue |

### Receipts become a table

Drop `Receipts.pdf`, or photos from your phone, and choose **Receipts**. Shop, date, VAT and total are read, and every total is marked on the picture.

![Three receipts in a table](docs/receipts.png)

Then say in the chat: "Put everything from Northport Market into shopping", or "How much was paid in cash?". Klade does the sum itself: 25.50.

### Salaries, VAT and what else an accountant calculates

Drop `Salaries January 2027.xlsx` and choose **Calculate**. Klade finds the columns by their names and calculates with the rates of that month in Latvia. The AI takes no part in it.

![Net pay and taxes from a list of salaries](docs/calculate.png)

The result is Excel with live formulas, and the rates stand on a sheet of their own. Change one there, and everything follows.

| Calculation | What it gives |
|---|---|
| Salary, from gross to net or from net to gross | Social contributions, income tax, net pay, cost for the employer |
| Pay by hours, vacation pay, sick pay, unused vacation | With overtime, night and holiday extra, average pay and public holidays |
| VAT, late interest, debts by age, currency to euro, dividends | At the rate of the day, for every invoice |
| Plan and actual, share, split a cost, markup, depreciation, loan, business trip, fuel | A new column for each |
| Totals by group, own formula | By department or month, and any column like `[Price] * [Quantity]` |

**The rates are checked once a day** against the official sources: VAT at the European Commission, interest and exchange rates at the ECB, the exempt minimum at VID, social contributions and the minimum wage at likumi.lv. Every rate shows its source, and you can type another one. Klade only downloads, your file stays on the computer.

### Payday: payslips and the payment file

Drop `Salaries January 2027.xlsx` and choose **Payslips**. Every employee gets a page with pay, taxes, social contributions and hours, as one PDF, as one file each, and in Word.

Then drop `Payments January 2027.xlsx` and choose **Payment file**. Fill in once who pays. Klade checks every account number, so the payment to Mary Baker stays out until her account is corrected:

![A payment with a typing mistake in the account number](docs/payments.png)

The file is ISO 20022 XML (pain.001), which the internet banks in Latvia take. You upload and sign it there. Klade itself pays nothing.

### The timesheet of a month

Choose **Timesheet** and type the names once. Klade knows the public holidays of Latvia, and that the day before one is an hour shorter for everybody who works full time. You only write what was different, in the table or in words:

> Anna on vacation 8.-12.03.
> Peter worked 10 hours on 17.03.

![A timesheet with vacation, sick leave and overtime](docs/timesheet.png)

Hours, overtime, night hours, hours on days off and on public holidays are added up separately, as the Labour Law asks. The result is Excel with formulas and a PDF to sign. Next month starts with the same people. The second sheet has one row for each employee. Add a column with the pay, and **Payslips** takes the hours, overtime and night hours from it.

### A true copy with a signature

Drop `Price list - scan.pdf` and choose **Stamp and sign**. Klade looks for a place where nothing stands, and you can pull the stamp somewhere else. The signature is a photo of your own on white paper: Klade keeps only the ink.

![A stamp and a signature on a scan](docs/stamp.png)

"Paid", "Received", "Approved", page numbers and a watermark work the same way, also on 30 files at once. A picture of a signature is not an electronic signature. For that, sign the finished file with eParaksts.

### Who owes whom

Drop `Account card.xlsx` and choose **Reconciliation statements**. Morning Ltd owes 121.00, Evening Ltd has paid 39.50 too much, and Noon Ltd owes nothing. Each partner gets a page both sides can sign:

![Balances of the partners and the statement for one of them](docs/statements.png)

Invoices and a bank statement work too. **Check partners** looks through a list of customers or suppliers: typing mistakes in VAT and registration numbers at once, and when you press the button also VIES of the European Union and the Latvian registers.

### Which account

Drop `Bank statement.csv` and both invoices and choose **Accounts**. Every row gets debit and credit from the usual accounts in Latvia, or from your own list of accounts:

| Partner | What | Amount | Account |
|---|---|---|---|
| Harbour Tools Ltd | Invoice HT-77, paid | 242.00 | 5310 Suppliers |
| Anna Miller | Salary for September | 1,420.00 | 5610 Wages to pay |
| Northport Bank | Account fee | 4.50 | 7750 Bank fees |

These three need no AI. For the others the model proposes one. You confirm, and Klade remembers it for this partner.

### What changed since the draft

Drop `Annual report 2025 - draft.docx` and `Annual report 2025.docx` and choose **Compare**. Three amounts and nine sentences are different. Leave out what you do not need: only amounts, only sentences, no differences up to 1 or up to 5 %.

![Two versions side by side](docs/compare.png)

### More to try

| Files | Job | What comes out |
|---|---|---|
| `Rental agreement.docx` | Ask questions: "What is the monthly rent?" | "1,450.00 euro", with the sentence marked on the page |
| `Rental agreement.docx` | Dates and deadlines | A calendar file: pay by the 5th, end on 07.03.2027 |
| `Rental agreement.docx` | Read a contract | Rent, deposit and notice in plain words, and what the agreement does not say anything about: penalties, liability, disputes |
| `Application form.docx` and `Rental agreement.docx` | Fill in a form | Company, registration number, address, e-mail and phone are filled in, each with the sentence it is from |
| `E-mail from a customer.eml` | Answer an e-mail | What it asks for, and a draft of the answer for your mail program |
| Any of these files | Name and sort files | `Invoice HT-77.docx` becomes `2025-10-01 Harbour Tools 242 EUR.docx` |
| `Annual report 2025.docx` | Summary | The most important points on one page. A click on a point shows its sentence in the report |
| `Annual report 2025.docx` and `Rental agreement.docx` | Change in many files: "Northport" becomes "Southport" | Changed copies of both, and a list of every place |
| `Sales October 2025.xlsx`, `Sales November 2025.xlsx` and `Sales December 2025.csv` | Join tables | One table with 8 rows, though the columns have other names in every file. Sums by file and by month are formulas, and one row that stands there twice is found |
| The folder `examples` | Find in files: "Blue Harbour" | 7 files, each with the lines where it stands, also in the scan |
| `Rental agreement.docx` | Hide private data | "Signed by director [Person 1] for [Company 1]" |
| `Reminder letter.docx` and `Customers.csv` | Letters from a table | Three letters, one for each customer |
| `Invoice HT-77.docx` and `Invoice HT-81.docx` | Invoice table | Excel with number, dates, net, VAT and total |
| `Annual report 2025.docx` | Next year's report | The same report for 2026 with an empty column for the new amounts |
| none | Write a new file: "how to make an apple pie with cinnamon, for 8 people" | A recipe as Word, PDF, Excel or slides |

Every job is described in the [guide](docs/guide.md).

## Start

You need Windows, macOS or Linux and Python 3.10 or newer. Klade is made for Windows: slide pictures and "same as the original" come from PowerPoint, Word and Excel there, or from LibreOffice.

```
git clone https://github.com/SparklyBird/Klade.git
cd Klade
Klade.bat
```

1. `Klade.bat` (`./klade.sh` on Mac and Linux) creates `.venv`, installs packages and opens the window. A small window with a percentage bar says how far that is, in the colors and the language you use. Closing the window of Klade stops it.
2. For a model on your PC, run `install-local-model.bat` once.
3. In Klade open **Settings**, choose **Local model**, paste the path to your `.gguf` file, save. Or choose **Cloud API** and paste a key of OpenAI, Claude, Gemini, OpenRouter, xAI or Groq. Or use a [server of your own](#a-server-of-your-own).

Without any of them everything works that needs no AI.

**On a Mac** install [LibreOffice](https://www.libreoffice.org), it is free. Without it there are no pictures of slides and pages. A PDF of a Word file works anyway: Klade asks Pages, or sets the pages itself. A PDF of slides needs Keynote or LibreOffice.

The window is Microsoft Edge without tabs, with its own profile. If neither Edge nor Chrome is found, Klade opens as a normal browser tab.

## Local models

Klade opens the `.gguf` file directly with `llama-cpp-python`. No LM Studio, no Ollama, no extra server.

`install-local-model.bat` picks a ready-made GPU build and checks that it works. It needs only the normal NVIDIA driver, no Visual Studio and no CUDA Toolkit. It downloads about 0.6 GB of NVIDIA libraries plus the runtime. Running it again updates.

`test-model.bat` tries a model without the app: drag a `.gguf` file onto it. It loads the model, makes `test-result.pptx` from a built-in sample report, and prints the speed. `test-result.txt` holds what the model was asked and what it answered.

**Which model.** Any `.gguf` that llama.cpp supports. Speed depends on one thing: does it fit in graphics memory? On a 10 GB card, files up to roughly 7.5 GB run fully or almost fully on the GPU. A 13 GB file runs partly on the CPU and is many times slower. `test-everything.bat --only model` shows how a model does with files whose right answers are known.

**A second model for Latvian.** Most small models understand Latvian but invent words when they write it. A model made for the languages of the EU, like EuroLLM 9B Instruct, writes real Latvian, but it calculates and answers worse. So Settings has a second field, "Model for Latvian texts". Klade uses it to translate into Latvian, to correct Latvian and to write new Latvian files. Slides, questions, invoices, the chat and everything that needs facts from a file stay with the first model. Only one of them is in the graphics memory at a time, so a change takes as long as loading it. The field can stay empty.

**GPU layers.** `-1` is automatic: everything if it fits, otherwise as many layers as your free graphics memory holds. If loading fails, Klade retries with fewer. Any other number is used as given. `0` is CPU only. When a game was closed in the meantime, the next question loads the model again with more layers on the GPU.

**Context size** is how much text the model reads per step. The default is 8192.

**Speed.** The model can only write JSON of the right shape. Checking that against a vocabulary of 262,000 entries for every token would take longer than the model itself, so Klade checks the most likely tokens first.

**Thinking models** run with thinking off. It would cost thousands of extra tokens per step.

<details>
<summary>Installing the runtime by hand</summary>

`install-local-model.bat cuda`, `vulkan` or `cpu` forces one build. The CUDA option runs:

```
.venv\Scripts\python -m pip install numpy typing-extensions diskcache jinja2 nvidia-cublas-cu12 nvidia-cuda-runtime-cu12
.venv\Scripts\python -m pip install --upgrade --force-reinstall --no-deps --only-binary=:all: --index-url https://abetlen.github.io/llama-cpp-python/whl/cu125 llama-cpp-python
```

To compile it yourself you need the CUDA Toolkit and Visual Studio Build Tools:

```
$env:CMAKE_ARGS = "-DGGML_CUDA=on"        # PowerShell
.venv\Scripts\python -m pip install --force-reinstall --no-cache-dir --no-binary=llama-cpp-python llama-cpp-python
```

</details>

## A server of your own

If a model already runs in LM Studio, Ollama, llama.cpp or vLLM, Klade can use it:

1. **Settings**, **Cloud API**, **Advanced**, provider **Own server**.
2. Base URL: the address of the server, for example `http://127.0.0.1:1234/v1` (LM Studio), `http://127.0.0.1:11434/v1` (Ollama), `http://127.0.0.1:8080/v1` (llama.cpp).
3. Press **Check server**, save. A key is not needed, and the model can stay empty: Klade takes the one that runs.

Klade asks the server how much text the model can hold and cuts files into fitting parts. 8192 tokens or more is good. Ollama often starts with 4096, `OLLAMA_CONTEXT_LENGTH=16384` changes that. Thinking is switched off where the server allows it.

## Privacy

- With a local model, or a server on your own computer, nothing leaves it. With a cloud key the text of your file goes to that company.
- **Check partners** asks public registers online, but only when you press the button, and only with VAT and registration numbers.
- The server listens on 127.0.0.1 only. There is no account and no statistics.
- **Find in files** remembers the words of the files it has read, in `.klade/found.db` on your computer. **Forget what was read** deletes them. The picture of your signature is only there too.
- Settings, last files and learned words are in `.klade` in your user folder. An API key is stored there in plain text.

Read the results before you use them. Klade can see whether numbers agree, not whether they are true.

## Project

```
app/desktop.py     starts the server and the window
app/loading/       the small window that says how far the start is
app/server.py      settings, uploads, jobs
app/chat.py        requests in plain words -> actions
app/plan.py        one sentence -> the jobs it needs
app/attach.py      files for the chat: clipboard, paths, pictures
app/recent.py      the last files
app/examples.py    which example belongs to which job
app/readers/       PDF, Word, PowerPoint, Excel, text -> blocks
app/llm/           local .gguf models, cloud APIs
app/summarize/     extract, check, plan, pictures
app/convert/       Word and other documents -> .xlsx and .pdf
  extra.py           charts, pins and new tables for the chat
app/readers/circuit.py   which pin of a circuit diagram is connected to what
app/check/         mistakes in a report and their correction, two files side by side
app/helpers/       the office jobs, one file for each
app/pdf.py         everything about PDF files, on top of PDFium
app/spelling.py    dictionaries: which words exist, and the usual words of reports
app/dictionaries/  Latvian (LGPL 2.1), English (MIT and BSD), Russian (BSD), each with its license, and terms.csv to add words of your own
app/ocr.py         text recognition for scans and photos
app/styles.py      looks the user gave a name
app/render/        .pptx and .docx writers
  look.py            learns the look of an example deck
  designs.py         the built-in designs
  pptx_builder.py    composes the slides
  logo.py            finds the free corner for a logo
app/tools/         runtime installer, model test, file for pictures
app/static/        built UI (source in frontend/, React)
frontend/src/texts.json   the window in Latvian and Russian
docs/              the guide and the pictures
examples/          files to try, made by tests/make_examples.py
tests/
```

```
.venv/Scripts/python -m pip install pytest
.venv/Scripts/python -m pytest tests -q
.venv/Scripts/python -m app.ocr                     # language files, then set KLADE_TESSDATA to their folder to test scans too
.venv/Scripts/python tests/demo_server.py 8765      # UI with a fake model, no key needed
cd frontend && npm install && npm run build         # only after UI changes
```

**`test-everything.bat`** tests the whole app on your computer without you, in about an hour, and shows how far it is. Close Klade first, because the model needs the graphics memory. Only invented files are used, your last files and settings stay as they are, and nothing is sent anywhere. The answer is `test-report.zip` with a list, what the model wrote, and small pictures of the pages.

| Part | What it does |
|---|---|
| `model` | Gives the model from Settings files whose right answers are known: slides, chat, questions, invoices, receipts, accounts, contracts, forms, e-mails, corrections, translation, private data |
| `office` | Opens everything Klade makes in Word, Excel and PowerPoint, and compares every formula with what Excel gets |
| `window` | Opens every page in three languages, 12 themes and five window sizes. Looks for things that stick out, words that are cut off, weak contrast, missing translations, and buttons that were there before and are gone. Then presses the buttons and checks what they did: change a slide, undo, present, stop a job. In the end it clicks 600 times at random |
| `rules` | All other tests, with new random reports, lists and invoices each time |

`test-everything.bat --only office` runs one part, `test-everything.bat --only model --steps contradictions` one step with your model. "LOOK" in the list means that the model answered differently than expected, which can still be right.

**`test-my-files.bat`** does the same with your own files. A double-click takes the files that lie beside the folder of Klade, or drop files onto it. Every job gets every file it takes, in the real window and with your model, and everything it makes is opened and compared with the file it came from. It also makes mistakes on purpose, in a copy, and looks whether Klade finds them. Your files are only read, and nothing is sent anywhere. With a model it takes an hour or two, so start it before you go to sleep. `test-my-files.bat --no-model` is ready in about 15 minutes, `--jobs digest,hide` runs only some jobs. The report is `my-files-report.zip`. It holds texts and pictures of your files, so give it only to somebody who may see them.

`tests/test_everything.py` gives every job every kind of file, about 80 of them: damaged, locked, renamed, empty, huge. It also plays a model that answers nonsense or stops in the middle. A longer run: set `KLADE_ALL=1` and `KLADE_SEEDS=100`. `KLADE_FIRST` is the number of the first random file, so a failure can be repeated.

After a wanted change of the window: `python tests/walk.py en --remember` writes down what every page has now, and `python tests/make_pictures.py` takes the pictures of this page again.

## Troubleshooting

- **"The local model runtime is not installed" or "too old for this model".** Close Klade, run `install-local-model.bat`.
- **"It works, but only on the CPU".** Same fix. If it falls back to CPU again, update the NVIDIA driver.
- **Local model is very slow.** Close games and other programs that use graphics memory, or use a smaller model.
- **Many statements removed.** The model is too weak for this report. Try a stronger one.
- **No slide pictures.** They need PowerPoint or LibreOffice on this computer.
- **Word or PowerPoint hangs while Klade draws pages.** Set `KLADE_OFFICE=0`, then only LibreOffice is used.
- **Window does not open.** Set `KLADE_BROWSER_TAB=1` to use your normal browser. `KLADE_PORT` changes the port (default 8137). `KLADE_NO_LOADING=1` starts without the small loading window.

## Built with

[llama.cpp](https://github.com/ggml-org/llama.cpp), [PDFium](https://pdfium.googlesource.com/pdfium/) with [pypdfium2](https://github.com/pypdfium2-team/pypdfium2), [python-docx](https://github.com/python-openxml/python-docx), [python-pptx](https://github.com/scanny/python-pptx), [openpyxl](https://openpyxl.readthedocs.io), [XlsxWriter](https://github.com/jmcnamara/XlsxWriter), [ReportLab](https://www.reportlab.com), [FastAPI](https://github.com/fastapi/fastapi), [React](https://react.dev), [Tesseract](https://github.com/tesseract-ocr/tesseract) with [tesserocr](https://github.com/sirfz/tesserocr), and [spylls](https://github.com/zverok/spylls) with the dictionaries of LibreOffice.

## License

[Personal Use License](LICENSE). Klade is free for personal use at home. You may read, run, change and share it for that.

Not allowed: using it in or for a company, selling it, or making a changed version and selling that. For anything else ask the author first: [github.com/SparklyBird](https://github.com/SparklyBird). This is source-available software, not open source.

Files you make with Klade are yours. Fonts, dictionaries and libraries keep their own licenses, see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
