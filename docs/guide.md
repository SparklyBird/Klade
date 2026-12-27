# Guide

What every part of Klade does, and what it cannot do. Start and examples are in the [README](../README.md).

## Excel as a report

Drop an `.xlsx`, `.xlsm` or `.csv` file like any other report. Every visible sheet is read. A list with hundreds of rows fits no slide, so Klade sums it up: by month, quarter or year, by group, the largest ones. Each view becomes a slide with a chart and up to four sentences.

**Klade calculates every number itself, the model only writes the titles.** Columns are added up, but percentages, prices and ratings are averaged. Rows called "Total" are not counted twice. Up to 20,000 rows per sheet are counted. The window marks such statements as calculated from the sheet, because there is no sentence to quote.

It helps when the first row of a table names the columns, and when dates are real dates. Formulas need a saved result: a file that a script wrote has to be opened and saved in Excel once.

## Start with a file

Drop a file anywhere on the first page, or paste it with Ctrl + V, then pick a job. Or pick the job first. Jobs that cannot use the file turn grey. Klade looks into the file for a moment, says what it is (annual report, invoice, bank statement, contract) and marks the jobs that fit. Most start at once, the others ask for what is missing. The name Klade in the corner leads back to this page, with the file still there.

**Ctrl + K** opens a search over all jobs and the last files. A few letters are enough, in the language of the window.

The jobs stand in four groups: turn it into something else, read and check, write and change, office work. A report and one PowerPoint file together mean slides in the look of that file.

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

No AI takes part. Every finding is a comparison of things the report says itself, or with a dictionary:

- **Totals** that are not the sum of their rows, also subtotals inside subtotals, and rows that do not add up like the other rows of the same table.
- **Balance sheet:** assets against liabilities for every year, the profit of the year in the balance sheet and in the profit statement, and the profit carried over from the year before.
- **Notes:** an amount in a statement has to stand in the note it refers to. Notes that do not exist are found too.
- **Sentences:** an amount that the tables have for another year, and a number that differs from the tables in one digit.
- **Pages:** the page numbers of the contents, and "16 pages (from 4 to 16)". The contents are compared with the pages as Word prints them.
- **Small things:** dates that do not exist, a word twice, something not filled in, two registration numbers that differ in one digit.
- **Typing mistakes:** words that are not in the dictionary (Latvian, English, Russian) but look like one that is. Names and rare words are left out.

The list shows every finding with its page, and the whole page beside it with the place colored and framed, in a table the whole cells. "Larger" shows it closer. "This is right, leave it out" removes a finding from the list and its comment from the file. It can be brought back. For a Word file the result is your document with a comment at each place, nothing else in it is changed. For other files it is a list in Word. The comments are in Latvian, Russian or English, like the report. Klade cannot know whether a number is true, only whether the numbers agree.

**Correct it there.** Open a finding, type the right number and press "Correct in the Word file". The result is a copy of your document with that number changed and everything else as it was. The check runs again at once, so you see whether it agrees now. A number is written like the old one: `915` over `(3 450)` becomes `(915)`. Undo takes a correction back, and "With comments" gives the corrected file with the remaining findings. Where one number would make a sum right Klade offers it. It cannot know which number is the wrong one, so look at the original. This works for `.docx` files.

## Compare two files

Drop two files, or choose "Compare" for one and pick the second. Klade sees by the years in them what kind of comparison it is:

- **Two years:** last year's amounts in the new report are checked against last year's own report. Sentences that still name the old year are listed. All amounts stand side by side with their difference in percent.
- **A draft and the final version:** every number and every sentence that changed, with the changed words marked.

Rows are matched by their names, so it does not matter when a table got new rows or moved. The result is an Excel workbook. Word, PDF, Excel and scans can be mixed. No AI is used.

## Convert to Excel or PDF

Drop a Word file, or a PDF, PowerPoint, HTML, Markdown or text file. Excel and CSV files can become a PDF. The conversion runs on your computer without AI, so nothing is invented and nothing leaves the PC.

**Excel.** Everything goes on one sheet, in the order of the document. All tables share the same columns and are as wide as the text, so the years stand below each other. Names reach over several columns, every number has its own cell. It prints on A4 with all columns on the page and without cutting tables. If the document has a contents page, chapters begin on the printed pages it names, where that is possible. Or every table gets its own sheet: then an overview comes first, and the text around the tables is on the last sheet.

- Numbers become real numbers with their unit and decimals, dates become dates. Codes like `007`, phone numbers and IBANs stay text.
- Totals become formulas where the rows above add up, also subtotals inside subtotals as in a balance sheet, and quantity times price. The result is saved with the formula.
- A total that does not add up stays as written. It is marked in red, with a note on the cell, and Klade lists it above the preview.
- The few words Klade adds, like "Overview", are in Latvian, Russian or English, like the document.

**PDF.** "Same as the original" lets Word, Excel or PowerPoint save the file (LibreOffice without them). Wide Excel sheets are made to fit the width of the page, unless you set a print size yourself. "Klade style" writes the content in one of the looks and needs no Office. It keeps the title page, the page breaks, the header and signatures next to each other. If the document has a contents page, chapters begin on the pages it names. Where that is not possible, Klade says so.

**Look.** "Original" is the usual one: the fonts, sizes, borders, indents, colors and empty lines of the Word file. Files that do not say these things, like a PDF or a photo, get plain tables with black lines. Or pick one of six other looks, and an own main color. Or drop an Excel file you like: Klade copies its colors, font and lines, not its content. Or write in the chat: "make it dark green", "mark amounts above 1000 in red", "lines around every cell", "justify the text, but not the tables". Text stands as in the document (left, centered or justified) unless you choose otherwise. The chat changes only the look. With a cloud API key it sends your request, the names of the tables and the column headings, not the cells and not the text.

**Annual reports.** When the report has a profit statement and a balance sheet, the first slide shows the key numbers: turnover, profit, assets, equity and cash, each with its growth in percent and the year before. Klade calculates the percent. From a loss to a profit it shows none. The statements get slides of their own after it, and so do the ratios. All other numbers are the report's. A long balance sheet is cut to its totals. This can be turned off in the options.

## Office jobs

They are on the first page, and in the header under **More**. All of them can be opened again from the list of last files, with everything that was changed.

| Job | What goes in | What comes out | AI |
|---|---|---|---|
| **Ask questions** | One file or several | Answers, each with the sentence it is from, marked on the page. Can be saved as Word | needed |
| **Proofread** | Word, pasted text | The same file with tracked changes, and one without marks | finds more |
| **Translate** | Word, pasted text | The same file in another language, with its layout | needed |
| **Invoice table** | Up to 30 PDFs, scans, photos, Word files | Excel: supplier, number, dates, net, VAT, total, and the sums by supplier | helps |
| **Sort a bank statement** | Excel, CSV, XML (camt.053), PDF | Excel: every payment with its category, and what each month cost | helps |
| **Paid or not** | Invoices or one list of them, and the bank statement | Excel: paid, paid in part, not paid, overdue, with the payment of each | helps |
| **Next year's report** | This year's Word file, and if you like the new amounts as Excel | The same report with new years, last year's amounts in their column, and an empty one | no |
| **Hide private data** | Word, PDF, text | A copy without names, codes, accounts, phones, addresses | helps |
| **Names back** | The hidden file after somebody worked on it, with [Person 1] or black bars, or an answer from a chat | The same with the real names | no |
| **Dates and deadlines** | Contracts, letters, decisions | A calendar file with reminders, and an Excel list | helps |
| **PDF pages** | Up to 30 PDFs and photos | One PDF, or several: turned, reordered, split, numbered | no |
| **Match two lists** | Two Excel or CSV lists, also tables in Word and PDF | What is only in one of them, and where the amounts differ, as Excel | no |
| **Make an invoice** | Nothing, you fill in a form | PDF, Word and an e-invoice in XML | no |
| **Letters from a table** | A Word letter and an Excel or CSV table | All letters in one file, and each one on its own | no |
| **Write a new file** | A wish: "how to make an apple pie with cinnamon", or a file and a wish: "letter to the owners, how the year went" | Word, PDF, Excel or slides | needed |

**What is checked.** An answer is only shown when its sentence stands in the file and every number of it does too. Corrected and translated texts have to keep all numbers, otherwise the old text stays and is listed. Amounts and dates of invoices are looked up in the invoice, and net plus VAT has to be the total. The payments of a statement have to lead from the first balance to the last one. What does not fit is marked, and every value can be changed with a click.

**Doubtful corrections.** Small models also "correct" what was right. Klade sorts the corrections: a missing accent or letter is used, another word ("long-term" for "short-term"), a changed ending in a short label, a changed capital letter or a phrase that stands the same way elsewhere in the file is only shown. A click uses it. Every corrected word gets a second look by the model. Spaces and punctuation are a group of their own. Words are looked up in a dictionary (Latvian, English, Russian). Latvian words typed without their marks are corrected without the model, a correction that makes up a word is not used, and words that no dictionary has are listed. So this job works without a model too, but then commas and endings are not checked. "Never suggest this again" keeps a correction away from all later files. Names and words with capital letters are then never touched, a usual word only stays safe from that one correction. The list is where you choose the file, and in `.klade/words.json`.

**What cannot be checked.** A new file is written from what the model knows. There is no source to compare it with, so the window says that it has to be read first. When it is written from a file of yours, numbers that do not stand in that file are marked. The words of a translation are looked up in a dictionary, no more than that. Small models make words up in languages they saw little of: Klade gives them the usual words of reports ("net profit = neto peļņa"), asks once more when a word does not exist, and names those that remain beside the text. A reply that repeats itself again and again is stopped and asked for once more.

**Letters.** Write the name of a column where its value belongs: `{Name}`, `{{Name}}`, `[Name]`, `«Name»` or a merge field of Word. A letter that is already filled in for one row of the table works as a pattern too.

**Paid or not.** An invoice belongs to a payment when its number stands in the text of the payment, or when the name and the amount fit. One payment can cover several invoices, and one invoice can be paid in parts. Where only the amount fits Klade asks you. Overdue is counted from the last day of the statement.

**Electronic invoices.** XML invoices (Peppol, UBL, CII) and PDFs with such a file inside are read without AI, so nothing can be misread.

**Next year's report.** In every table with two years this year's amounts move into last year's column. The column of the new year is empty. "2025" becomes "2026" in headings and sentences. An amount of the old year inside a sentence becomes a yellow gap. Single days, like the end of a contract, stay and are listed, because only you know whether they changed. Rows of the Excel file with the new amounts are matched by name, and totals are added up.

**Hide private data.** Codes, accounts, phones and mail addresses are found by their form, names by the words around them and by the model. "Person 1" is the same person everywhere in the file. A PDF page with something to hide becomes a picture with black bars. The other words stay behind it, so they can still be searched and copied, and under the bars there is nothing left. Notes, properties and attached files are not taken over. The finished file is searched once more, also its headers, comments and properties. A name can still be missed, and text inside of pictures is not read, so look through the file before you send it. The first company in the file is "Company 1", and a number never moves to another name. Public offices and the central bank stay.

**With an AI in the cloud.** Hide the names, press "Copy the text" and paste it into the chat. Put the answer into **Names back**: "[Person 1]" becomes the name again. The names are kept only in the list of last files on this computer. They are gone when the hidden file is removed there.

Black bars work too, for Word files and text. A bar does not say who was under it, so Klade compares its length and the words around it with the file it was made from. A bar in a sentence that was written anew stays black and is listed.

**Match two lists.** For example your ledger and the statement of a supplier. Klade finds the column that names each row and the column with the amount by comparing the values. Both can be changed. "R-2026011" and "r 2026 011" are the same. Several rows with the same number are added up. When one list writes plus where the other writes minus, that is taken into account. The difference of the two totals is explained: how much comes from different amounts, and how much from rows that are only in one list.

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
- Handwriting is not read, and a blurred photo gives wrong letters.
- Drawn (vector) charts in a PDF are taken only when a caption like "Figure 3" stands next to them.
- Animations, videos and SmartArt of an example deck are not copied. Photos on its content slides are not either, only what repeats.

## Settings and security

Settings live in `.klade/settings.json` in your user folder (`KLADE_HOME` changes that). **An API key is stored there in plain text.** The window only ever sees a masked form.

The server listens on 127.0.0.1 only and rejects requests from other sites. Uploads are checked for type and size. Jinja2 runs in a sandbox. Uploaded files are deleted after an hour or when Klade closes. What stands under "Last files" stays in `.klade/recent` until you remove it. The page never gets to know your folders: only Klade's own window may ask for the clipboard or a path.
