import { useEffect, useId, useRef, useState } from 'react'
import { api } from './api.js'
import { translated } from './i18n.js'
import { Glass } from './Icons.jsx'
import { ART, JOBS } from './Start.jsx'

const plain = (s) => s.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '')
/** Other words people look for. */
const ALSO = {
  summarize: 'powerpoint pptx presentation prezentacija презентация',
  excel: 'xlsx table tabula таблица',
  pdf: 'print druka печать',
  pages: 'merge split rotate join apvienot sadalit объединить разделить',
  check: 'errors audit kludas parbaude ошибки',
  compare: 'difference atskiribas разница',
  ask: 'question chat jautajums вопрос',
  dates: 'calendar ics outlook termini календарь срок',
  calc: 'salary payroll wages tax alga algas nodokli iin vsaoi pvn atvalinajums slimibas procenti valuta nolietojums aprekins kalkulators зарплата налоги ндс отпускные больничные расчёт калькулятор',
  pay: 'sepa iban pain.001 xml transfer salary maksajumi parskaitijums banka algu saraksts платёж перевод банк зарплата',
  slips: 'payslip payroll algas lapina aprekina lapa расчётный листок зарплата',
  balance: 'reconciliation debtors creditors salidzinasanas akts atlikums debitori kreditori акт сверки дебитор кредитор остаток',
  partners: 'vies vat valid company register pvn numurs uznemumu registrs parbaude ндс регистр предприятий проверка',
  match: 'reconcile reconciliation akts salidzinasana сверка акт',
  write: 'generate recipe letter vestule письмо',
  proof: 'spelling grammar translate pareizrakstiba tulkot перевод орфография',
  letters: 'mail merge template sablons шаблон',
  next: 'annual gada parskats годовой',
  bill: 'invoice xml e-invoice peppol ubl rekins e-rekins счет счёт',
  invoices: 'invoice vat pvn rekini счета ндс',
  bank: 'payments account konts maksajumi платежи выписка',
  paid: 'debt overdue paradi долг оплата',
  hide: 'gdpr anonymise redact vdar datu aizsardziba персональные',
  back: 'names restore vardi имена',
  receipts: 'expenses cek kvits izdevumi avansa чеки расходы',
  accounts: 'debit credit entries journal gramatojumi konti kontesana проводки счета дебет кредит',
  explain: 'profit why management report vadibas zinojums pelna kapec прибыль почему отчет руководства',
  contract: 'agreement terms penalty ligums ligumsods noteikumi договор условия штраф',
  form: 'application blank veidlapa iesniegums anketa форма анкета заявление',
  names: 'rename sort folders scan nosaukt sakartot mapes переименовать папки',
  word: 'docx editable ocr convert redigejams parveidot редактируемый распознать',
  digest: 'summarise summarize tldr kopsavilkums isuma apkopojums кратко резюме выжимка',
  minutes: 'protocol meeting protokols sapulce sede протокол собрание совещание',
  swap: 'replace rename find nomainit aizstat samainit заменить поменять',
  hours: 'timesheet attendance working time darba laika uzskaite tabele stundas atvalinajums slimiba табель учет рабочего времени часы отпуск',
  join: 'merge combine append consolidate apvienot tabulas kopa menesi объединить таблицы свести',
  stamp: 'signature seal certify copy zimogs paraksts parakstit kopija pareiza lappusu numuri udenszime печать штамп подпись подписать копия верна водяной знак',
  find: 'search look full text folder meklet atrast mape fails искать найти поиск папка',
  mail: 'email outlook reply letter epasts atbildet vestule письмо ответ почта',
}

/** Ctrl + K: every job and the last files, by a few letters. */
export default function Search({ onJob, onFile, disabled }) {
  const id = useId()
  const [open, setOpen] = useState(false)
  const [text, setText] = useState('')
  const [files, setFiles] = useState([])
  const [at, setAt] = useState(0)
  const [error, setError] = useState('')
  const list = useRef(null)
  const live = useRef(false)
  live.current = !disabled
  useEffect(() => {
    const onKey = (e) => {
      if (!(e.ctrlKey || e.metaKey) || e.altKey || e.shiftKey || e.code !== 'KeyK') return
      e.preventDefault()
      if (live.current && !document.querySelector('dialog[open], [aria-modal]')) setOpen((o) => !o)
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [])
  useEffect(() => {
    if (!open) return
    setText('')
    setAt(0)
    setError('')
    api
      .recent()
      .then(setFiles)
      .catch(() => {})
  }, [open])

  const words = plain(text).split(/\s+/).filter(Boolean)
  const fits = (s) => words.every((w) => s.includes(w))
  const jobs = JOBS.filter((j) => fits(plain(`${j.name} ${translated(j.name)} ${words.length ? `${j.text} ${translated(j.text)} ${ALSO[j.id] || ''}` : ''}`)))
  jobs.sort((a, b) => fits(plain(translated(b.name))) - fits(plain(translated(a.name))))
  const some = files.filter((f) => fits(plain(f.title))).slice(0, words.length ? 8 : 4)
  const hits = [...jobs.map((j) => ({ key: j.id, art: j.id, name: j.name, text: j.text, go: () => onJob(j.id) })), ...some.map((f) => ({ key: f.id, file: f, go: () => onFile(f.id) }))]
  const now = Math.min(at, hits.length - 1)
  useEffect(() => {
    if (open && list.current) list.current.querySelector('[aria-selected=true]')?.scrollIntoView({ block: 'nearest' })
  }, [now, open])

  const go = async (hit) => {
    try {
      await hit.go()
      setOpen(false)
    } catch (e) {
      setError(e.message)
    }
  }
  const onKeyDown = (e) => {
    if (e.key === 'Escape') setOpen(false)
    else if (e.key === 'ArrowDown') setAt(Math.min(hits.length - 1, now + 1))
    else if (e.key === 'ArrowUp') setAt(Math.max(0, now - 1))
    else if (e.key === 'Enter' && hits[now]) go(hits[now])
    else return
    e.preventDefault()
    e.stopPropagation()
  }
  return (
    <>
      <button type="button" className="engine search-button" onClick={() => setOpen(true)} disabled={disabled} aria-label="Search" title="Search jobs and last files (Ctrl + K)">
        <Glass width={17} height={17} />
        <span className="engine-detail" translate="no">
          Ctrl K
        </span>
      </button>
      {open && (
        <div className="search" onPointerDown={(e) => e.target === e.currentTarget && setOpen(false)}>
          <div role="dialog" aria-modal="true" aria-label="Search">
            <input
              autoFocus
              value={text}
              placeholder="What do you want to do? Or the name of a file"
              aria-label="Search"
              role="combobox"
              aria-expanded="true"
              aria-controls={`${id}-list`}
              onKeyDown={onKeyDown}
              onChange={(e) => {
                setText(e.target.value)
                setAt(0)
              }}
            />
            {error && (
              <p className="field-err" role="alert">
                {error}
              </p>
            )}
            <ul id={`${id}-list`} role="listbox" aria-label="Search" ref={list}>
              {hits.map((h, i) => (
                <li key={h.key} role="option" aria-selected={i === now} onPointerMove={() => i !== now && setAt(i)} onClick={() => go(h)}>
                  {h.file ? (
                    <>
                      {h.file.cover ? <img src={api.coverUrl(h.file.id, h.file.time)} alt="" /> : <span className="search-blank" />}
                      <span>
                        <b translate="no">{h.file.title}</b>
                        <small>Last files</small>
                      </span>
                    </>
                  ) : (
                    <>
                      <svg viewBox="0 0 64 40" aria-hidden="true">
                        {ART[h.art]}
                      </svg>
                      <span>
                        <b>{h.name}</b>
                        <small>{h.text}</small>
                      </span>
                    </>
                  )}
                </li>
              ))}
              {hits.length === 0 && <li className="search-none">Nothing found</li>}
            </ul>
          </div>
        </div>
      )}
    </>
  )
}
