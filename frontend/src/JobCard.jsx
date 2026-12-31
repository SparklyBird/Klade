import { useLayoutEffect, useRef, useState } from 'react'

const AI = { no: 'Not needed', helps: 'Helps, but it works without', both: 'Needed to translate, helps to correct', yes: 'Needed' }

/** What every job does, for somebody who sees it for the first time: [what, what goes in, what comes out, AI]. */
export const ABOUT = {
  summarize: ['Picks the main points of a report and puts them on slides. Every statement needs a sentence of the report behind it. What has none is thrown away.', 'Word, PDF, Excel, text or a scan', 'PowerPoint, with charts you can change', 'yes'],
  excel: ['Puts everything from a file on one sheet that looks like the original. Amounts become real numbers, and totals become formulas.', 'Word, PDF, PowerPoint or a scan', 'Excel', 'no'],
  pdf: ['Saves a file as a PDF that looks the same, or in another style.', 'Word, Excel, PowerPoint, text or photos', 'PDF', 'no'],
  restyle: ['Takes the content of one file and puts it into the design of another, for example of your company.', 'Your file, and an example in PowerPoint or Word', 'PowerPoint or Word', 'no'],
  pages: ['Joins several PDFs and photos, takes pages out, turns them or changes their order. It can also split a long PDF.', 'Up to 30 PDFs and photos', 'One PDF, or several', 'no'],
  names: ['Looks into every file and gives it a name that says what it is. For example, scan0042.pdf becomes 2026-03-12 Harbour Tools 242 EUR.pdf. Your own files stay as they are.', 'Up to 30 files of any kind', 'Copies with new names, in folders if you like', 'helps'],
  check: ['Adds up every total, compares the balance sheet with the notes, and finds wrong years, dates and page numbers. You can correct a number right there.', 'Word, PDF, Excel or a scan', 'Word, with a comment at each mistake', 'no'],
  compare: ['Shows two files side by side and marks every number and sentence that changed. With reports of two years it also checks the amounts of last year.', 'Two files: this year and last year, or a draft and the final one', 'Excel, with all differences', 'no'],
  ask: ['Answers questions about your files. Each answer comes with the sentence it is from, marked on the page. When the files do not say it, Klade tells you so.', 'One file or several', 'Answers on the screen, also as Word', 'yes'],
  dates: ['Finds payment days, ends of contracts and other deadlines, and puts them into a calendar with reminders.', 'Contracts, letters or decisions', 'A calendar file, and Excel', 'helps'],
  calc: ['Calculates like an accountant: net pay and taxes, vacation and sick pay, VAT, late interest, exchange rates, depreciation, totals by group or your own formula. The official rates are checked by themselves.', 'One table in Excel, CSV, Word or PDF', 'Excel with live formulas', 'no'],
  pay: ['Makes one file with all payments, which you upload and sign in your internet bank. Klade checks every account number, the amounts and whether something stands there twice. Klade itself pays nothing.', 'A list with names, accounts and amounts', 'A payment file for the bank (ISO 20022 XML), and Excel', 'no'],
  slips: ['Makes a payslip for each employee with what the law asks for: pay, taxes, social contributions and hours. The amounts are calculated with the official rates of the month.', 'A list of salaries or hours in Excel, CSV, Word or PDF', 'PDF, one for each person too, Word and Excel', 'no'],
  balance: ['Puts the invoices and payments of each partner on one page, with what was open before and what is open now. Both sides can sign it.', 'An account card, or invoices and the bank statement', 'PDF, one for each partner too, Word and Excel', 'helps'],
  partners: ['Finds typing mistakes in VAT and registration numbers. When you press the button, it asks the public registers whether they are valid and whether a Latvian company still exists.', 'A list of partners, or pasted text', 'Excel, with the names from the registers', 'no'],
  match: ['Compares two lists row by row, for example your ledger and the statement of a supplier. Shows what is only in one of them, and where the amounts differ.', 'Two lists in Excel, CSV, Word or PDF', 'Excel', 'no'],
  explain: ['Calculates what each line did to the profit, looks for the reasons in the report, and drafts the management report. What only you can know stays a yellow gap.', 'An annual report, or a table with two years', 'A draft in Word, and Excel', 'helps'],
  contract: ['Explains each clause in plain words and points at what can cost money: penalties, long notice, a renewal that comes by itself. It also says what the contract leaves open.', 'A contract with its annexes: Word, PDF or photos', 'A summary in Word', 'helps'],
  write: ['Say what you need: a letter, a plan, a recipe. Klade writes a finished file, and you change it by asking.', 'Your wish, and a file if you like', 'Word, PDF, Excel or slides', 'yes'],
  proof: ['Corrects spelling, commas and grammar, or translates into another language. The layout stays, and you can take back every change.', 'A Word file, or pasted text', 'Word, with the changes marked or without', 'both'],
  letters: ['Write one letter with places like {Name} and add a table. Every row of the table gets its own finished letter.', 'A Word letter, and a table in Excel or CSV', 'All letters in one file, and each on its own', 'no'],
  next: ['Makes the report of next year out of this one. The years change, the amounts move into last year’s column, and the new column is empty.', 'This year’s report in Word, and new amounts in Excel if you have them', 'Word', 'no'],
  form: ['Fills in an empty form from your other files and shows where each answer is from. Signatures stay empty.', 'An empty Word form, and files with the answers', 'The same form, filled in', 'helps'],
  mail: ['Sums up an e-mail, shows what is asked of you, and drafts an answer. Klade itself sends nothing.', 'An e-mail as .msg or .eml, or its text', 'A draft for your mail program', 'yes'],
  word: ['Rebuilds the pages as a real Word file: paragraphs, headings, lists and tables you can type in. Klade shows both files side by side and says when a word is missing.', 'PDF, a scan or photos', 'Word', 'no'],
  digest: ['Reads a long file from beginning to end and puts what matters on one page. Behind every point stands the page it is from, and a click shows the sentence.', 'A report, a contract, a law or a manual, up to 30 files', 'Word and PDF, on one page', 'yes'],
  minutes: ['Puts rough notes in order: who was there, what was discussed, what was decided, and who does what until when. What the notes do not say stays a yellow gap.', 'Notes as text, Word, PDF or a photo', 'Word and PDF, and a calendar file with the tasks', 'yes'],
  swap: ['Changes the same words in all your files, for example the old address into the new one. You see every place first and can leave some out. The look of the files stays.', 'Up to 30 files: Word, Excel, PowerPoint or text', 'Changed copies, and a list of all changes', 'no'],
  join: ['Puts the rows of many files under each other. Columns are matched by their names, also when one file says Amount and the other Sum. You see where every row is from, and sums by file or month stand beside it.', 'Up to 30 tables in Excel, CSV, Word or PDF, or one file with many sheets', 'One Excel table, with sums as formulas', 'no'],
  find: ['Looks for words, amounts and dates in all files of a folder, also inside of scans. Other endings and other ways to write a number are found too. What was read once is found at once the next time.', 'A folder on this computer: Word, Excel, PowerPoint, PDF, e-mails, photos', 'The files with the lines where it stands, also as Excel', 'helps'],
  stamp: ['Puts a stamp like “True copy” or “Paid”, your signature, page numbers or a watermark on the pages. Klade looks for a free place, and you can pull the stamp somewhere else.', 'PDF, scans, photos, Word or Excel, up to 30 files', 'PDF', 'no'],
  hours: ['Fills in the month for everybody, with the public holidays of Latvia and the shorter days before them. You only enter who was away or worked longer. The hours are added up as the law asks.', 'The names of your employees, typed or from a file', 'Excel with formulas, and a PDF to sign', 'no'],
  bill: ['Fill in the buyer and the rows. Klade adds the VAT, counts the invoice numbers on, and remembers buyers and prices.', 'Nothing, you fill in a form', 'PDF, Word and an e-invoice in XML', 'no'],
  invoices: ['Reads supplier, number, dates, net, VAT and total from every invoice, and checks that they add up.', 'Up to 30 invoices: PDF, scans, photos, Word or XML', 'One Excel table, with sums by supplier', 'helps'],
  receipts: ['Reads shop, date, VAT and total from photos of receipts, and gives each one a category.', 'Up to 30 photos, scans or PDFs', 'One Excel table, with sums by category', 'helps'],
  bank: ['Gives every payment a category, like fuel or groceries, and shows what each month cost. Klade remembers what you change.', 'A bank statement as Excel, CSV, XML or PDF', 'Excel, with sums by category and month', 'helps'],
  paid: ['Finds the payment for each invoice, and shows what is paid, paid in part, open or overdue.', 'Invoices or one list of them, and the bank statement', 'Excel', 'helps'],
  accounts: ['Proposes debit and credit for every invoice and payment, from the usual accounts in Latvia or from your own list. You confirm, and Klade remembers.', 'Invoices, the bank statement, or both', 'Excel, and CSV for an accounting program', 'helps'],
  hide: ['Replaces names, codes, accounts, phones and addresses, before you share a file or give it to an AI. You see everything that was found.', 'Word, PDF or text', 'A copy without private data', 'helps'],
  back: ['Puts the real names back into a file Klade has hidden them in, also after an AI has changed the text.', 'The hidden file, or the answer of an AI', 'The same text with the real names', 'no'],
}

const WIDE = 380
const EDGE = 12

export function JobFacts({ id }) {
  const [what, give, get, ai] = ABOUT[id]
  return (
    <>
      <p>{what}</p>
      <dl>
        <dt>Goes in</dt>
        <dd>{give}</dd>
        <dt>Comes out</dt>
        <dd>{get}</dd>
        <dt>AI</dt>
        <dd>{AI[ai]}</dd>
      </dl>
    </>
  )
}

/** Beside the job the mouse is on. It is only there to be read, so clicks go through it. */
export function JobCard({ id, name, box, warn, tone, cardId }) {
  const card = useRef(null)
  const [at, setAt] = useState(null)
  useLayoutEffect(() => {
    const high = card.current.offsetHeight
    const wide = card.current.offsetWidth
    const right = box.right + 10 + wide <= window.innerWidth - EDGE
    const left = box.left - 10 - wide >= EDGE
    const below = box.bottom + 8 + high <= window.innerHeight - EDGE
    setAt(
      right || left
        ? { left: right ? box.right + 10 : box.left - 10 - wide, top: Math.max(EDGE, Math.min(box.top, window.innerHeight - EDGE - high)) }
        : { left: Math.max(EDGE, Math.min(box.left, window.innerWidth - EDGE - wide)), top: below ? box.bottom + 8 : Math.max(EDGE, box.top - 8 - high) },
    )
  }, [id, box])
  return (
    <div ref={card} id={cardId} role="tooltip" className="job-card" data-tone={tone} style={{ width: WIDE, ...(at || { left: 0, top: 0, visibility: 'hidden' }) }}>
      <b>{name}</b>
      <JobFacts id={id} />
      {warn && <p className="job-card-warn">{warn}</p>}
    </div>
  )
}
