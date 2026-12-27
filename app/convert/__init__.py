"""Word, PDF or another document as an Excel workbook or a PDF file. No AI: every word and number is copied.

pieces.py   what stands in the document, in its order
dress.py    what the Word file looks like: letters, borders, indents
values.py   which cells are numbers, dates or codes
tables.py   tables for Excel: headers, column types, totals that can be calculated
grid.py     one set of columns for all tables of a sheet
sheets.py   lays the tables out: cells, colors, formulas, the overview
words.py    the few words Klade adds, in the language of the document
looks.py    how the result looks: built in, copied from an example workbook, changed in the chat
workbook.py writes the .xlsx file
paper.py    writes the .pdf file
suit.py     one conversion: kind of file, look and options
wishes.py   turns a wish from the chat into changes of the look
"""
