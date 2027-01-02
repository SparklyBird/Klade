# Guide

What every part of Klade does, and what it cannot do. Start and examples are in the [README](../README.md).

## Excel as a report

Drop an `.xlsx`, `.xlsm` or `.csv` file like any other report. Every visible sheet is read. A list with hundreds of rows fits no slide, so Klade sums it up: by month, quarter or year, by group, the largest ones. Each view becomes a slide with a chart and up to four sentences.

**Klade calculates every number itself, the model only writes the titles.** Columns are added up, but percentages, prices and ratings are averaged. Rows called "Total" are not counted twice. Up to 20,000 rows per sheet are counted. The window marks such statements as calculated from the sheet, because there is no sentence to quote.

It helps when the first row of a table names the columns, and when dates are real dates. Formulas need a saved result: a file that a script wrote has to be opened and saved in Excel once.

## Start with a file

Drop a file anywhere on the first page, or paste it with Ctrl + V, then pick a job. Or pick the job first. Jobs that cannot use the file turn grey. Klade looks into the file for a moment, says what it is (annual report, invoice, bank statement, contract) and marks the jobs that fit. Most start at once, the others ask for what is missing. Rest the mouse on a job for half a second, and a card says what it does, what goes in, what comes out, and whether it needs AI. The name Klade in the corner leads back to this page, with the file still there.

**Ctrl + K** opens a search over all jobs and the last files. A few letters are enough, in the language of the window.

The jobs stand in four groups: turn it into something else, read and check, write and change, office work. A report and one PowerPoint file together mean slides in the look of that file.

**Just say it.** The field under the file takes a whole sentence, in English, Latvian or Russian: "hide the names, but leave the companies, then translate it into Latvian". Klade answers with a list of steps, and you can leave one out or change what is special about it. Nothing starts before **Start**. Every step works with the file the step before has made, and none of them replaces your own file. The steps stay at the top. A click opens a finished one again with all its lists, and after a change there "Do the next steps again" repeats the rest. Which job can follow which is decided by Klade, not by the model. Short and clear wishes work without AI, for example "correct the mistakes and make a PDF".

**Several files at once** (up to 30):

- **Excel, PDF and the check** give one result for each file. Look at any of them, change the look of all in one go, and save them together into one folder.
- **Slides** become one presentation with the main points of all files. The list of sources says which file a statement is from.
- **Pictures** are read as the pages of one document, in the order of their names. You can also treat them as separate documents.

## Scans and photos

A scanned PDF or a photo (`.jpg`, `.png`, `.tif`, `.bmp`, `.webp`) works like any other file. The first one asks for the language files of the text recognition: Latvian, English and Russian, 36 MB, downloaded once from the Tesseract project. The recognition runs on your computer. A page takes about 5 seconds.

- The sheet is cut out of a photo, put straight, and shadows are taken away. Pages that lie sideways or on their head are turned.
- Tables become tables, also those without lines between their columns.
- "PDF, same as the original" gives the scan back as a PDF you can search and copy from.
- **Letters and numbers can be misread.** Klade says so with every result. Totals that do not add up are marked, and "Check for mistakes" finds most wrong digits in tables. Compare important numbers with the paper. Handwriting is not read.

## Check for mistakes

No AI takes part in this list. Every finding is a comparison of things the report says itself, or with a dictionary:

- **Totals** that are not the sum of their rows, also subtotals inside subtotals, and rows that do not add up like the other rows of the same table.
- **Balance sheet:** assets against liabilities for every year, the profit of the year in the balance sheet and in the profit statement, and the profit carried over from the year before.
- **Notes:** an amount in a statement has to stand in the note it refers to. Notes that do not exist are found too.
- **Sentences:** an amount that the tables have for another year, and a number that differs from the tables in one digit.
- **Rose or fell:** "Turnover fell in 2025", but the table shows growth. Only plain sentences are compared: one item of the tables, this year against the last. What is said about one country, one month or a plan is left alone.
- **Circuit diagrams:** the notes against the lines, see below.
- **Pages:** the page numbers of the contents, and "16 pages (from 4 to 16)". The contents are compared with the pages as Word prints them.
- **Small things:** dates that do not exist, a word twice, something not filled in, two registration numbers that differ in one digit.
- **Typing mistakes:** words that are not in the dictionary (Latvian, English, Russian) but look like one that is. Names and rare words are left out.

The list shows every finding with its page, and the whole page beside it with the place colored and framed, in a table the whole cells. "Larger" shows it closer. "This is right, leave it out" removes a finding from the list and its comment from the file. It can be brought back. For a Word file the result is your document with a comment at each place, nothing else in it is changed. For other files it is a list in Word. The comments are in Latvian, Russian or English, like the report. Klade cannot know whether a number is true, only whether the numbers agree.

**Read the text.** Sentences can contradict each other without a number: "The company has no loans", and three pages later "The bank loan is repaid every month". Press "Read the text", or write "do any sentences contradict each other?" in the chat. The model gets what speaks about the same thing together, also from far pages and from the tables, and names two places. Klade throws out what cannot be a contradiction, such as two sentences about different years, and lets the model look at every pair once more. What is left stands below the sure findings as "Hints of the AI", with both places side by side. Click one of them to see it on its page. A small model is wrong sometimes and misses some, so read both places yourself. "This is right, leave it out" works here too, and a hint goes away by itself when one of its sentences is corrected. It takes a while, Klade shows which part is being read. It runs only when you ask for it. With a cloud API key the text of the document is sent.

**Correct it there.** Open a finding, type the right number and press "Correct in the Word file". The result is a copy of your document with that number changed and everything else as it was. The check runs again at once, so you see whether it agrees now. A number is written like the old one: `915` over `(3 450)` becomes `(915)`. Undo takes a correction back, and "With comments" gives the corrected file with the remaining findings. Where one number would make a sum right Klade offers it. It cannot know which number is the wrong one, so look at the original. This works for `.docx` files.

**Choose what to look for.** On the page **Check** every group of rules has a tick: sums and totals, balance sheet and notes, amounts in sentences, dates and gaps, typing mistakes. The ticks and the rounding are remembered for the next time.

- **Last year's report:** last year's amounts in the new report have to be the ones of last year's own report, and sentences that still name the old year are listed. In a Word file the right amount is offered. Klade says so when the second file is not about an earlier year.
- **Must not be in it any more:** the name of an old auditor, an old address, the old name of the company. Klade also reads headers, footers, footnotes and text boxes. Capital letters make no difference, other endings do: "Annas Kalnas" is not found by "Anna Kalna".
- **Has to be in it:** a registration number, a date, a name. Klade says when it is nowhere.
- **Rounding:** reports in full euros are often off by one. Differences up to the number you choose are left out, and Klade says how many.
- **Contradictions:** with this tick the model reads the text as soon as the rules are done, the same as "Read the text".

A file from the first page is checked with the same ticks, but without the words, because those belong to one report. **Look for something else** opens the choices on the finished result and checks the same file again.

## Compare two files

On the page **Compare** the older file goes to the left and the newer one to the right. Or drop two files on the first page. Klade sees by the years in them what kind of comparison it is:

- **Two years:** last year's amounts in the new report are checked against last year's own report. Sentences that still name the old year are listed. All amounts stand side by side with their difference in percent.
- **A draft and the final version:** every number and every sentence that changed, with the changed words marked.

You can say it yourself: two years, or two versions of one file. You can also compare only amounts or only sentences, leave out sentences in which only a number or a date changed, and leave out differences up to 1, 10, 1 %, 5 % or 10 %. New rows and rows that are gone always stay in the list. A small percentage is never left out when last year's amounts are checked against last year's report, because those have to be the same. **Compare something else** changes this on the finished result, and the arrows beside the names swap the files.

Rows are matched by their names, so it does not matter when a table got new rows or moved. The result is an Excel workbook. Word, PDF, Excel and scans can be mixed. No AI is used.

## Convert to Excel or PDF

Drop a Word file, or a PDF, PowerPoint, HTML, Markdown or text file. Excel and CSV files can become a PDF. The conversion runs on your computer without AI, so nothing is invented and nothing leaves the PC.

**Excel.** Everything goes on one sheet, in the order of the document. All tables share the same columns and are as wide as the text, so the years stand below each other. Names reach over several columns, every number has its own cell. It prints on A4 with all columns on the page and without cutting tables. If the document has a contents page, chapters begin on the printed pages it names, where that is possible. Or every table gets its own sheet: then an overview comes first, and the text around the tables is on the last sheet.

- Numbers become real numbers with their unit and decimals, dates become dates. Codes like `007`, phone numbers and IBANs stay text.
- Totals become formulas where the rows above add up, also subtotals inside subtotals as in a balance sheet, and quantity times price. The result is saved with the formula.
- A total that does not add up stays as written. It is marked in red, with a note on the cell, and Klade lists it above the preview.
- The few words Klade adds, like "Overview", are in Latvian, Russian or English, like the document.

**PDF.** "Same as the original" lets Word, Excel or PowerPoint save the file (LibreOffice without them). Wide Excel sheets are made to fit the width of the page, unless you set a print size yourself. "Klade style" writes the content in one of the looks and needs no Office. It keeps the title page, the page breaks, the header and signatures next to each other. If the document has a contents page, chapters begin on the pages it names. Where that is not possible, Klade says so.

**Look.** "Original" is the usual one: the fonts, sizes, borders, indents, colors and empty lines of the Word file. Files that do not say these things, like a PDF or a photo, get plain tables with black lines. Or pick one of six other looks, and an own main color. Or drop an Excel file you like: Klade copies its colors, font and lines, not its content. Or write in the chat: "make it dark green", "mark amounts above 1000 in red", "lines around every cell", "justify the text, but not the tables". Text stands as in the document (left, centered or justified) unless you choose otherwise. Words and numbers of the document never change here.

**New sheets.** The chat can add to a workbook, always on sheets of their own behind the others:

- **Charts:** "a chart of turnover and profit", "a pie of the costs", "a chart for each table". They are real Excel charts (columns, bars, lines or a pie), made of the numbers that stand beside them. Totals stay out, because they would make the other bars small. A pie with numbers below zero becomes bars.
- **Tables:** "a table of all people and what they do". The model reads the document part by part and copies. Klade looks up every cell in that part, and what does not stand there stays empty.
- **Calculated columns:** "how many percent more than last year", "add VAT to the price". The model only writes which columns are meant, Klade calculates and puts a formula into every cell. The table is repeated on a new sheet with these columns.
- **Pins:** the ICs of a circuit diagram get them at once, see below. "The pins of the connectors too", "U1 and U4" or "all parts" adds others.

"Take the new sheets away" and Undo remove them. They keep their place when you choose another look. For anything else that is new, like a letter or a summary, a button opens **Write a new file** with the same document and the same words.

**Circuit diagrams.** A PDF with a circuit diagram becomes a workbook with four sheets: the title and the notes of the drawing (**Notes**), a list of all parts with their values, every IC as a box with its pins on both sides and what each of them is connected to, and a list of all pins that can be filtered. Klade follows the drawn lines itself: wires, junction dots, supply and ground signs, names on wires, also from page to page. Lines that only cross are not connected. The model has no part in it. Drawings of EasyEDA are read nearly completely, those of KiCad and other programs with more gaps. Where the drawing is not clear, for example two names on one wire, the pin says so and nothing is guessed. When a resistor or a switch could be followed on one side only, Klade names it above the preview. Single words that belong to no part stay in the drawing. A scan or a photo of a diagram has no lines to follow. Check what matters against the drawing before you solder. **Ask questions** knows the connections too: "What is pin 13 of U5 connected to?"

"Check for mistakes" reads the notes of such a drawing and compares them with the lines. Without AI it finds a part that is not in the drawing, a value that differs ("R1 is 22k"), one pin of a list that is in use while the others are free, and a note that names the wrong part for something with a usual name: reset, boot, input current limit, charge current, output voltage, charge status. "R3 sets the charge current" is wrong when the pin ICHG goes to R2. Both places are marked on the page, the note and the part. "Read the text" gives the other notes to the model, each with the connections of the parts it names. The workbook says above its preview when notes do not fit.

**What is sent.** With a cloud API key the chat sends your request, the names of the tables and the column headings, not the cells and not the text. For a circuit diagram the names of its parts go along. Only a wish for a new table sends the text of the document, because the model has to read it.

**Annual reports.** When the report has a profit statement and a balance sheet, the first slide shows the key numbers: turnover, profit, assets, equity and cash, each with its growth in percent and the year before. Klade calculates the percent. From a loss to a profit it shows none. The statements get slides of their own after it, and so do the ratios. All other numbers are the report's. A long balance sheet is cut to its totals. This can be turned off in the options.

## Office jobs

They are on the first page, and in the header under **More**. The page of a job says what goes in and what comes out, takes an example file when you press the button, and lists what you did there before. All of them can be opened again from the list of last files, with everything that was changed.

| Job | What goes in | What comes out | AI |
|---|---|---|---|
| **Ask questions** | One file or several | Answers, each with the sentence it is from, marked on the page. Can be saved as Word | needed |
| **Proofread** | Word, pasted text | The same file with tracked changes, and one without marks | finds more |
| **Translate** | Word, pasted text | The same file in another language, with its layout | needed |
| **Invoice table** | Up to 30 PDFs, scans, photos, Word files | Excel: supplier, number, dates, net, VAT, total, and the sums by supplier | helps |
| **Receipts** | Up to 30 photos, scans, PDFs | Excel: shop, date, what, VAT, total, how it was paid, and the sums by category | helps |
| **Accounts** | Invoices, the bank statement, and once your own list of accounts | Excel and CSV: debit and credit for every row, and the turnover of each account | helps |
| **Sort a bank statement** | Excel, CSV, XML (camt.053), PDF | Excel: every payment with its category, and what each month cost | helps |
| **Paid or not** | Invoices or one list of them, and the bank statement | Excel: paid, paid in part, not paid, overdue, with the payment of each | helps |
| **Explain the numbers** | An annual report, or any table with two years or two months | Word: a draft of the management report. Excel: what each line did to the result | words it |
| **Next year's report** | This year's Word file, and if you like the new amounts as Excel | The same report with new years, last year's amounts in their column, and an empty one | no |
| **Hide private data** | Word, PDF, text | A copy without names, codes, accounts, phones, addresses | helps |
| **Names back** | The hidden file after somebody worked on it, with [Person 1] or black bars, or an answer from a chat | The same with the real names | no |
| **Read a contract** | A contract with its annexes: Word, PDF, photos | A summary in plain words as Word, each point with its sentence | helps |
| **Word** | PDFs, scans, photos | A Word file laid out like the pages, that can be changed | no |
| **Summary** | One file or several | Word and PDF: the most important points on one page, each with its page | needed |
| **Meeting minutes** | Rough notes: text, Word, PDF, a photo | Word with topics, decisions and a table of tasks, PDF, and a calendar file | needed |
| **Change in many files** | Up to 30 Word, Excel, PowerPoint and text files, and which words become which | Changed copies, and an Excel list of all changes | no |
| **Join tables** | Up to 30 tables, or one Excel file with many sheets | One Excel table with all rows, and sums by file, by month or by any column | no |
| **Find in files** | A folder on this computer | The files with the words, amounts or dates you look for, each with its lines. Also as Excel | helps |
| **Stamp and sign** | PDFs, scans, photos, Word, Excel, slides | PDF with a stamp, your signature, page numbers or a watermark | no |
| **Timesheet** | The names of your employees, typed or from a file | Excel with the hours of every day and formulas, and a PDF to sign | no |
| **Fill in a form** | An empty Word form, and the files the answers stand in | The form filled in. The window says where each answer is from | helps |
| **Answer an e-mail** | `.msg`, `.eml` or pasted text | What it says, what it asks for, and a draft for your mail program | needed |
| **Name and sort files** | Up to 30 files of any kind | Copies with names like `2026-03-12 Harbour Tools 242 EUR.pdf`, in folders if you like | helps |
| **Dates and deadlines** | Contracts, letters, decisions | A calendar file with reminders, and an Excel list | helps |
| **PDF pages** | Up to 30 PDFs and photos | One PDF, or several: turned, reordered, split, numbered | no |
| **Calculate** | One table: Excel, CSV, Word or PDF | Excel with live formulas: salaries, VAT, late interest, exchange rates, depreciation, totals by group, your own formula | no |
| **Payment file** | A list with names, accounts and amounts | A payment file for the internet bank (pain.001), and Excel | no |
| **Payslips** | A list of salaries or hours | PDF with a page for each employee, one file each, Word, and the calculation as Excel | no |
| **Reconciliation statements** | An account card with debit and credit, or invoices and the bank statement | PDF with a page for each partner, one file each, Word, and Excel with all balances | helps |
| **Check partners** | A list with VAT or registration numbers, or pasted text | Excel: valid or not, the names in the registers, and what to look at | no |
| **Match two lists** | Two Excel or CSV lists, also tables in Word and PDF | What is only in one of them, and where the amounts differ, as Excel | no |
| **Make an invoice** | Nothing, you fill in a form | PDF, Word and an e-invoice in XML | no |
| **Letters from a table** | A Word letter and an Excel or CSV table | All letters in one file, and each one on its own | no |
| **Write a new file** | A wish: "how to make an apple pie with cinnamon", or a file and a wish: "letter to the owners, how the year went" | Word, PDF, Excel or slides | needed |

**The chat beside a job.** Every job with a list has it on the right: bank statement, invoices, receipts, accounts, corrections, hidden names, PDF pages, dates, contracts, forms, summaries, minutes and the others. Say what should change, in any language.

| You write | What happens |
|---|---|
| All Rimi payments are groceries | The category of that partner changes, also for the next statement |
| How much was spent on fuel in March? | Klade adds up the rows. The model only says which rows are meant |
| Take out the second invoice, sort them by date | The list and the Excel file change |
| Leave the names of companies visible, use black bars | The hidden file is made again |
| Put the last page first, split it after every 2 pages | The PDF is made again |
| Write "customer" instead of "client" everywhere | All corrected or translated texts |
| Take the rates of January 2027, add a column with 5% more | The calculation changes. The model only says which columns are meant |
| New task: Anna calls the carpenter by 20 January | One more row in the minutes, and one more day in the calendar file |
| Peter worked 10 hours on 15 January | His day changes in the timesheet, and all sums with it |
| The stamp on all pages, make it red | The PDF is made again |
| Remind me two weeks before | All dates in the calendar file |
| What happens when I miss a deadline? | An answer from the file, with its sentence |

The model gets the list and the actions that are possible for this job, and picks from them. It cannot do anything else, and it never calculates: sums, averages, the largest one and the count come from Klade. "Undo" in the chat or the button takes the last request back. When a request fits nothing, Klade says so and changes nothing. With a cloud key the request and the list go to that company.

**What is checked.** An answer is only shown when its sentence stands in the file and every number of it does too. Corrected and translated texts have to keep all numbers, otherwise the old text stays and is listed. Amounts and dates of invoices are looked up in the invoice, and net plus VAT has to be the total. The payments of a statement have to lead from the first balance to the last one. What does not fit is marked, and every value can be changed with a click.

**Doubtful corrections.** Small models also "correct" what was right. Klade sorts the corrections: a missing accent or letter is used, another word ("long-term" for "short-term"), a changed ending in a short label, a changed capital letter or a phrase that stands the same way elsewhere in the file is only shown. A click uses it. Every corrected word gets a second look by the model. Spaces and punctuation are a group of their own. Words are looked up in a dictionary (Latvian, English, Russian). Latvian words typed without their marks are corrected without the model, a correction that makes up a word is not used, and words that no dictionary has are listed. So this job works without a model too, but then commas and endings are not checked. "Never suggest this again" keeps a correction away from all later files. Names and words with capital letters are then never touched, a usual word only stays safe from that one correction. The list is where you choose the file, and in `.klade/words.json`.

**What cannot be checked.** A new file is written from what the model knows. There is no source to compare it with, so the window says that it has to be read first. When it is written from a file of yours, numbers that do not stand in that file are marked. A percent has to be a percent there too, or the growth between two amounts of a table. With an annual report Klade also marks a sentence that says something fell when it rose. The file is written in the language of the wish: a question in English about a Latvian report gets an English answer, unless you write "in Latvian". The words of a translation are looked up in a dictionary, no more than that. Small models make words up in languages they saw little of: Klade gives them the usual words of reports ("net profit = neto peļņa"), asks once more when a word does not exist, and names those that remain beside the text. A reply that repeats itself again and again is stopped and asked for once more.

**Letters.** Write the name of a column where its value belongs: `{Name}`, `{{Name}}`, `[Name]`, `«Name»` or a merge field of Word. A letter that is already filled in for one row of the table works as a pattern too.

**Paid or not.** An invoice belongs to a payment when its number stands in the text of the payment, or when the name and the amount fit. One payment can cover several invoices, and one invoice can be paid in parts. Where only the amount fits Klade asks you. Overdue is counted from the last day of the statement.

**Receipts.** Every photo or page is one receipt, and a long one can go over two pages. The total has to stand on the receipt, and the VAT has to fit to it, otherwise the value is marked. The rule for a shop comes first (Rimi is groceries, Circle K is fuel), then the model. What you choose for a shop is remembered together with the categories of the bank statement. A crumpled or blurred receipt is read badly: the picture stands beside the table, so compare the marked total.

**Accounts.** Klade knows the usual accounts in Latvia (class 1 to 8) and proposes one for every invoice and payment. An invoice gets two entries, one for the net amount and one for the VAT. A payment for an invoice in the same files goes against suppliers or customers. The proposal comes from what you confirmed before, then from rules (salary, bank fees, taxes), then from the model. Nothing counts as right before you confirm it. Your own list of accounts is taken from an Excel, CSV or Word table with numbers and names. Add it once together with the other files. The list and what you confirmed are in `.klade/accounts.json`. The CSV can be read by most accounting programs. Klade does not know the rules of your company, so an accountant has to look at it.

**Explain the numbers.** Klade reads the profit statement and the balance sheet of both years. It calculates what each line did to the result, and the steps have to add up to the difference, otherwise they are not shown. It also calculates margins, liquidity and the share of equity. The sentences with numbers are written by Klade itself, not by the model. The model puts the reason into words, and every sentence of it is compared with the numbers: one with another amount is thrown away, and so is one that says the costs fell when they grew. When nothing is left, Klade says it in its own words. What the report writes about the business, risks, plans, later events and the use of the profit is found by its headings and taken over word for word, also without a model. So is a sentence that gives a reason, like "higher fuel prices raised the costs". The rest are yellow gaps that only you can fill. "Let the AI word it" writes one part more fluently, and that is refused when a number changes or a change is turned around.

**Read a contract.** The clauses are found by their words and by the model, and sorted: term, price, deposit, penalty, changes, renewal, notice, liability and so on. Klade itself points at what costs money later: a daily penalty with its rate for a whole year, a renewal that comes by itself, a long notice period, money that does not come back, terms one side may change alone. It also lists what the contract says nothing about. A click shows the sentence on the page. This is no legal advice.

**Word.** Klade puts lines together to paragraphs again, and finds headings, lists, columns, tables with and without lines, headers and footers, and pictures. The result has no text boxes: type something, and the rest moves along. Fonts and colors are those of the PDF. Drawings and circuit diagrams stay pictures. Of a scan the text, the tables and the sizes are kept, but no logos and no photos. The window shows both files side by side. For a PDF Klade also compares the words of both files and names those that are missing.

**Summary.** The model reads the file part by part, to its end. Every point needs a sentence of the file with the same numbers, otherwise it is thrown away. "Short", "Normal" and "Long" show 5, 10 or 20 points and do not ask the model again. A tick takes a point out or puts one back that did not fit in. The points stand in the order of the file, under its headings. More than about 150 pages are too much, then Klade says that it read only the first part.

**Meeting minutes.** Notes can be as short as "peter calls carpenter until 20.01". The model writes sentences and sorts them into topics, decisions and tasks. Names, dates, amounts and other numbers have to stand in the notes. What is missing is a yellow gap in the file and a marked field in the window. "By Friday" stays as it is, a day like 20.01. goes into the calendar file. The minutes are in the language of the notes, unless you choose another one.

**Change in many files.** Write the old and the new words, or say it on the first page: `Harbour Street 5 -> Pier Street 12`. Klade finds them also when a part of them is bold, and in headers, footers, tables, text boxes, notes of slides, titles of charts and names of files. Only these words change. Every place is listed, and a tick leaves it as it was. The same words with another ending ("Jūras ielā" for "Jūras iela") are listed too, but they change only when you tick them, because the new words need the right ending. The same goes for a cell with the number 2025: it can be a year or an amount. Names of sheets, dates and formulas stay as they are.

**Join tables.** Rows of all files stand under each other. Columns belong together when their names are the same or mean the same: "Amount", "Amount EUR" and "Sum". When Klade is wrong, the arrow beside a column shows where it comes from, and you choose another one or put two columns together. Files named by months are put in the order of the year. Total rows of the files are left out, and the new table gets its own. Rows that stand there twice are counted, and one tick takes them once. The sheets "By file" and "Sums by" are formulas, so they follow when you change a number. A table can have 5000 rows, the new one 20,000.

**Find in files.** Klade reads Word, Excel, PowerPoint, PDF, e-mails, text, scans and photos in a folder and all folders inside. The first time takes a while, mostly because of scans. After that only new and changed files are read. All words have to be in one file, in any order. Other endings are found too ("contract", "contracts"), also without Latvian letters ("rekins" finds "Rēķins"). `1234,50` finds `1 234.50`, `12.01.2027` finds `2027-01-12` and "12 January 2027". Words in quotation marks have to stand exactly so. **Search for similar words too** asks the model for words that mean the same in Latvian, English and Russian. It gets only your words, never your files. Hidden folders, programs, files that are only in the cloud and files above 80 MB are left out. Old `.doc` and `.xls` files are counted but not read.

**Stamp and sign.** The usual stamps are written in Latvian, English or Russian: true copy (organisation, position, signature, name, place and date, as the rules for documents in Latvia ask), paid, received, approved, entered in the books. You can change every word. Without a place of your own Klade looks for one where nothing stands, and says when there is none. The arrow keys move a stamp too. Your file stays as it is, the stamp lies on top of a copy, and text in it can still be copied. A file with an electronic signature loses it in the copy, so Klade warns you. The signature is kept as `.klade/signature.png` on this computer until you press **Delete it**.

**Timesheet.** Every working day has the usual hours, 8 or what you type in for somebody who works part of the time. The day before a public holiday is an hour shorter for full time (Labour Law, section 135). Type hours or a letter into a day: vacation, sick leave, business trip, unpaid leave, other absence. Enter goes down, Tab to the right. A click on a day in the head makes it free or a working day, for days that were moved. Or write it in words: "Peter worked 10 hours on 15.01.", "Anna slimo no 12. līdz 14. janvārim". What Klade does not understand is listed. The sums are those of section 137: all hours, and apart from them overtime, night, days off and public holidays. Overtime is what is above the plan of a day. Klade cannot know night hours, so type them in. The law does not say how the table has to look.

**Fill in a form.** Places are lines like `______`, names in braces, fields of Word, boxes to tick and empty cells beside a label. An answer needs a sentence in your files. First come pairs like "Phone: ..." and what exists only once in all files, for example the only e-mail address, then the model. What cannot be found stays empty. Signatures are never filled in, and boxes only by you. Empty cells between amounts are no places, and an annual report or an invoice is not taken for a form. What the files do not say can be written in the field on the first page: "Contact person: Anna Miller".

**Name and sort files.** The name is made of date, partner, what it is and amount, and you choose the parts. Dates and amounts come from the file, not from the model. Words like "Annual report" are in the language of the file. Your files stay where they are and as they are: **Open** puts copies into `Documents\Klade`, and **Download** gives them as a `.zip`. Two files with the same content are pointed out. A file Klade cannot read keeps its name.

**Answer an e-mail.** Drag a message out of Outlook onto the desktop to get a `.msg` file, or save it in another program as `.eml`. Klade shows the main points, what is asked of you with the sentence, and the files that hang on it. The draft can be polite, short or friendly, and "What should the answer say?" takes your own words. What the model cannot know is a gap in brackets. A number that is not in the e-mail and not in your words is pointed out. Klade sends nothing: **Open** puts the draft into your mail program.

**Electronic invoices.** XML invoices (Peppol, UBL, CII) and PDFs with such a file inside are read without AI, so nothing can be misread.

**Next year's report.** In every table with two years this year's amounts move into last year's column. The column of the new year is empty. "2025" becomes "2026" in headings and sentences. An amount of the old year inside a sentence becomes a yellow gap. Single days, like the end of a contract, stay and are listed, because only you know whether they changed. Rows of the Excel file with the new amounts are matched by name, and totals are added up.

**Hide private data.** Codes, accounts, phones and mail addresses are found by their form, names by the words around them and by the model. "Person 1" is the same person everywhere in the file. A PDF page with something to hide becomes a picture with black bars. The other words stay behind it, so they can still be searched and copied, and under the bars there is nothing left. Notes, properties and attached files are not taken over. The finished file is searched once more, also its headers, comments and properties. A name can still be missed, and text inside of pictures is not read, so look through the file before you send it. The first company in the file is "Company 1", and a number never moves to another name. Public offices and the central bank stay.

**With an AI in the cloud.** Hide the names, press "Copy the text" and paste it into the chat. Put the answer into **Names back**: "[Person 1]" becomes the name again. Where the sentence is as before, the name has the same ending as before. The names are kept only in the list of last files on this computer. They are gone when the hidden file is removed there.

Black bars work too, for Word files and text. A bar does not say who was under it, so Klade compares its length and the words around it with the file it was made from. A bar in a sentence that was written anew stays black and is listed.

**Match two lists.** For example your ledger and the statement of a supplier. Klade finds the column that names each row and the column with the amount by comparing the values. Both can be changed. "R-2026011" and "r 2026 011" are the same. Several rows with the same number are added up. When one list writes plus where the other writes minus, that is taken into account. The difference of the two totals is explained: how much comes from different amounts, and how much from rows that are only in one list.

**Calculate.** Klade looks at the names of the columns and proposes the calculation that fits. Every part of it comes from a column, or has one value for all rows. The new columns are blue, and each cell has a real formula. A cell that should hold a number and does not is marked, and its row is left out. Up to 5000 rows.

- *Salary.* Social contributions, exempt minimum, relief for dependants and disability, income tax, net pay, and the cost for the employer with the risk duty. A column that says "yes", "jā" or "x" is understood, also "vecuma pensija" or "II grupa". The employer withholds the usual rate, the higher one for large incomes comes with the yearly declaration.
- *Vacation and sick pay.* The average is the pay of six months divided by the days worked. For sheet A days 2 and 3 count 75% and days 4 to 9 count 80%, as far as they are working days from Monday to Friday and no public holidays.
- *Late interest.* By law it is the ECB rate before each half-year and 8 points, for private persons 6%. For a contract enter the percent a day and, if there is one, the limit.
- *Currency.* The ECB rate that was in force when the day began, so the one published on the working day before.
- *Own columns.* Like in Excel, but with names: `[Price] * [Quantity]`, `ROUND([Net] * 21%; 2)`, `[Sales] / TOTAL([Sales])`. Click a name to put it in. There are + - * / ^ and ROUND, IF, MAX, MIN, SUM, ABS, YEAR, MONTH, NETWORKDAYS and a few more.

The rates are those of Latvia from 2025 on, and the ones of the chosen month count. Klade compares them with the official sources once a day, and with **Check now**. There is no official service for the tax rates, so Klade reads the pages of VID and likumi.lv and takes a number only when it fits to the others on the page: twelve months have to give the year, both parts the whole. What cannot be reached stays as Klade knows it, and the window says of which day that is. Nothing of your file is sent, only the currency and the days are asked for. Please check a result before you pay by it.

**Payment file.** Klade finds the columns with the receiver, the account, the amount and the details. For salaries the details are "Salary 01.2027", for bills "Invoice" with the number of each one. A payment stays out of the file when its account number has a typing mistake, when there is no amount, or when the country does not take part in SEPA. The window also points at the same payment twice, one account for several people, and your own account. Everything can be corrected in the table.

The file is ISO 20022, version pain.001.001.09. **Older file format** writes pain.001.001.03 for a bank that still asks for it, SEB takes only the new one since November 2026. With **One amount on the bank statement** the bank books all payments together, which is usual for salaries. Letters a bank does not take are replaced, Latvian ones stay between accounts in Latvia. Only euro is possible. Klade never sends the file: you upload it, look at the total there, and sign it.

**Payslips.** The amounts are those of **Calculate**, for salaries, pay by hours, or a net pay that is known. Section 71 of the Latvian Labour Law wants the pay, the taxes withheld, the social contributions and the hours worked, with overtime, night and holiday hours. When your table has no hours, the window says so. A payslip can be in Latvian, English or Russian. The company is filled in once and also used for payment files and statements, it is kept in `.klade/firm.json`.

**Reconciliation statements.** An account card of your bookkeeping has debit and credit for every entry. From invoices and a bank statement Klade makes the same: a payment belongs to a partner when it names one of the invoices or has the same name. Payments that belong to nobody are listed below, and you can give them to a partner. Entries before the first day make up the opening balance, and you can type what was open before your files begin. For suppliers the sides are the other way round. The balance is written in words, and there is an option for empty columns the partner fills in.

**Check partners.** Klade knows how VAT numbers look in every country of the EU, and sees typing mistakes in Latvian numbers by their last digit. **Check online** asks VIES of the European Commission whether a VAT number is valid, the open data of the Register of Enterprises whether the company exists, is closed or insolvent, and the open data of VID whether its business is stopped. Only the numbers are sent. When a register does not answer, the row says "Not checked", never "not valid". A company that is in liquidation but not closed yet is not marked, look that up at info.ur.gov.lv when much depends on it.

**Make an invoice.** The form is on the left, the finished page on the right. Your own company is filled in once. Buyers, their last rows and the prices are remembered in `.klade/invoices.json`, and the number counts on. Klade adds up the VAT for each rate, writes the amount in words in Latvian, English or Russian, and marks registration, VAT and account numbers with a typing mistake. The XML is UBL 2.1 as Peppol BIS Billing 3.0, the European standard EN 16931. Test invoices of every kind passed the official rules of both. Klade does not send it, and only euro is possible. Which VAT rate is right you have to know yourself.

**Categories** come from the names of shops and companies. What you choose for a partner is kept in `.klade/categories.json` and used for the next statement.

## Style

- **Example given** (`.pptx`, `.potx`): Klade looks at the example's own slides, not only at its masters. The most typical slide is the pattern: its background, title, text formatting, and everything that repeats from slide to slide, like logos, bands and footers. That also works for decks where everything was drawn on blank slides. Its content is dropped. Chart colors are the colors the deck really uses.
- **Example with different slides:** when no look is typical, the window shows its slides small. Pick the one to follow, or "All in turn". The title slide is made in the same look: a band grows, a card moves to the middle. With "All in turn", or when the first slide has the same colors, it comes from the first slide of the example.
- **Fonts and sizes:** headings and body text show the font and size they will get. Click the name to pick any font of your computer, change the size next to it. A chosen size is kept: what does not fit moves to another slide. Only a title that is too long for its place gets smaller, and the window says so.
- **Example given** (`.docx`, `.dotx`): the output is a Word document with its styles, headers and footers.
- **No example:** six built-in designs. "Match topic" lets the model pick by the mood of the report. They are real layouts with theme colors and fonts, so the file can be changed in PowerPoint like any other.
- **Own main color:** works with every built-in design. Backgrounds and the other colors follow it. A color that is too light or too dark for bars and headers is adjusted for them, the exact one is then used beside it.

Numbers, short statements and longer lists get different layouts: big figures, cards, rows. Text is measured with the real fonts, so it fits before the file is written.

The look can be changed after the slides are made. Pick another design or drop another example, and the same slides are built again in a second. The model is not needed for that.

**Your styles.** The star next to the looks keeps the present one under a name: design, colors, fonts, the example file, and for workbooks also what you changed in the chat. Pick it again for the next file. Slides have their own list, workbooks and PDFs share one. They are stored in `.klade/styles`.

## Changing finished slides

After generating, the three sheets shrink to one row so the slides get the space. **All settings** brings them back, **Compact view** shrinks them again. Drag the border of the chat to make it wider or narrower, or hide it.

**By hand.** Click a slide. It opens large, with its texts marked. Click a title, a text, a chart, a table or a caption and choose font, size, color, bold, italic, underline and alignment. For charts and tables also the color of the bars or the header. "This slide" and "All slides" say how far a change goes. A color for all slides is left out where it could not be read. Under **Words**, or after a double-click on a text, you can rewrite the title and every line, add lines and remove them. Drag a slide to another place, or delete it with the bin.

**Picture.** Point at a picture, chart or table on the open slide and click "Swap this". The panel shows every picture and table of the report, one click puts it there. A chart can become bars, a line, a pie or a table. A picture from your computer works too.

**Versions.** The open slide in other arrangements: cards, rows, two columns, text left, right or below, a larger picture. Point at one to see it large, click to take it. The model can also write the text shorter, simpler or more formal. A version with a number that was not there before is thrown away.

**With words.** The chat on the right takes requests in any language. In a narrow window it hides behind the Chat button.

| You write | What happens |
| --- | --- |
| Make all titles dark blue | Format, no model text involved |
| Title here bigger and italic | "Here" is the slide that is open |
| Shorten slide 4, translate everything to Latvian | The model rewrites the lines. A line that gets a new number keeps its old text |
| Add a slide about staff after slide 3 | Facts are looked up in the report, each with a quote |
| Move slide 5 to the end, delete slide 7, merge 8 and 9 | |
| Show slide 6 as a table, put figure 4 on slide 2 | |
| Text of slide 5 in two columns, picture on the left | |
| Main color dark green | Only with a built-in design |
| How much did the project cost? | Answer from the report with its sentence |

**With files.** Paste them into the chat with Ctrl + V, drop them there, or use the paper clip.

| You attach | What you can ask |
| --- | --- |
| A picture or screenshot | Put it on slide 3, use it as logo on every slide, use its colors, tell what it shows |
| PDF, Word, text | Add a slide with its main points, what does it say about costs? Facts need a quote from that file |
| Excel, CSV, or cells copied in Excel | Make a slide with this table. It becomes a chart when it is one clean comparison |
| A PowerPoint file | Give the slides its look |

Files copied in Explorer, chosen with the paper clip or given as a path are read where they are. Nothing is copied or uploaded, Klade only remembers the path. Screenshots and dropped files have no path. They get a temporary copy on this computer that is deleted when Klade closes. If it was not closed properly, the next start clears temporary copies that are older than two days. A presentation used as look is copied into Klade's working folder.

To let a local Gemma 4 12B see pictures, run `let-ai-see-pictures.bat` once. It downloads one more file (122 MB) next to the model and tries it out. Everything about pictures that needs no eyes works without it. What the model reads from a picture cannot be compared with a text, so Klade tells you to check it.

The model never touches the file. It turns a request into actions from a fixed list, and Klade carries them out. **Undo** or Ctrl + Z takes back changes one by one, by hand or by chat. Ctrl + Y brings them back.

What was asked and what the model answered is kept in `.klade/chat-log.txt` in your user folder, to find out why something went wrong. It stays on your computer.

## Look of the app

The palette button at the top changes the colors of the window: like Windows, or Light, Soft white, Sand, Gray, Dim, Graphite, Dark, Black, Violet, Forest and High contrast. It is remembered. The slides do not change with it.

The globe beside it switches the window between English, Latvian and Russian. The slides, workbooks and comments follow the language of the report, not of the window. What the model answers in the chat is not translated.

## How it avoids made-up content

The model never writes slide text freely.

1. The report is read in parts. For each part the model extracts short statements, each with a **word-for-word quote**.
2. Klade checks every statement: the quote must exist in the report, and every number must appear in that quote, also when it is written another way (1 240, 1,240). Statements that fail are removed. When the quote is a row of a table, the year may come from the top of the table, and the amount has to stand in the column of that year.
   In a Latvian or Russian report a statement in English is replaced by the sentence it quotes, a title with words that do not exist in the report or in everyday language by the heading of that part. Rules of how amounts are valued get four statements at most, and rows of a balance sheet that has its own slide are not told again.
3. The model then plans slides by choosing statement, figure and picture **numbers from a list**. Bullets are the checked statements. Small models plan badly, so the plan is tidied afterwards: single facts are put together, forgotten ones come back in short reports, and comparisons become charts.
4. Titles are the only free text. A title with a number that its slide does not support is replaced.
5. Charts use only checked values. Missing values stay empty. Mixed units or conflicting values become a table.
6. Tables of the report are used with their original numbers, as a chart when they are one clean comparison.
7. Pictures and captions are copied from the report. The model does not see the picture itself, only its caption and the text around it.

**Open in PowerPoint** saves the file into `Documents\Klade` and opens it. Slide pictures in the window come from PowerPoint, or from LibreOffice when that is installed instead. Without either only the pictures are missing.

**Present** shows the slides on the whole screen, without PowerPoint. F5 starts with the first slide, Shift + F5 with the open one. Arrows, space or a click go on, a number and Enter jumps, G shows all slides, B makes the screen black, W white, L turns the mouse into a pointer, Esc ends it. The slides are pictures: no animations, no links.

**Download** asks where to save. It starts in the folder you used last, also after a restart. **PDF** does the same with a PDF file, saved by PowerPoint or LibreOffice.

**Last files** on the first page keeps what you made, so you can go on after a restart: the newest 12 presentations with their report and chat, and the newest 30 workbooks, PDFs, checks, comparisons and office jobs with their settings and corrections. For those the files that went in are copied (up to 60 MB each time), and the result is made again when you open it. All of it is in `.klade/recent` in your user folder. The cross removes one from the list and from that folder, "Remove all" removes everything. Files you saved elsewhere stay.

**Check the sources** on the result page lists every statement with its quote and page. The file itself contains no speaker notes and no extra slides.

This is a mechanical check, not understanding. A quote can be real and still not fully support a statement, and the model chooses what to leave out. Look through the sources before you present.

## Limits

- `.ppt` and `.doc` are not supported. Save as `.pptx` or `.docx`.
- Circuit diagrams are read from PDF files with drawn lines, not from scans or photos.
- Handwriting is not read, and a blurred photo gives wrong letters.
- Drawn (vector) charts in a PDF are taken only when a caption like "Figure 3" stands next to them.
- Animations, videos and SmartArt of an example deck are not copied. Photos on its content slides are not either, only what repeats.

## Settings and security

Settings live in `.klade/settings.json` in your user folder (`KLADE_HOME` changes that). **An API key is stored there in plain text.** The window only ever sees a masked form.

The server listens on 127.0.0.1 only and rejects requests from other sites. Uploads are checked for type and size. Jinja2 runs in a sandbox. For **Calculate** the rates are downloaded once a day from official pages and kept in `.klade/rates.json` (`KLADE_RATES=off` turns that off, and **Check partners** too). Uploaded files are deleted after an hour or when Klade closes. What stands under "Last files" stays in `.klade/recent` until you remove it. The page never gets to know your folders: only Klade's own window may ask for the clipboard or a path.
