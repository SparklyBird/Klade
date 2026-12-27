import { useEffect, useId, useState } from 'react'
import { PagePanel } from './CheckView.jsx'
import { Alert, Bin } from './Icons.jsx'
import { Choice, NONE, amount } from './Helpers.jsx'
import { language } from './i18n.js'

const RATES = [
  ['21', '21 %'],
  ['12', '12 %'],
  ['5', '5 %'],
  ['0', '0 %'],
]
const WHY = [
  ['AE', 'Reverse charge'],
  ['K', 'Goods to another EU country'],
  ['G', 'Export'],
  ['E', 'Exempt from VAT'],
  ['Z', 'Other 0 % rate'],
]
const PARTY = [
  ['name', 'Name of the company or person', 6],
  ['reg', 'Registration number', 3],
  ['vat', 'VAT number', 3],
  ['street', 'Street and house', 6],
  ['city', 'Town', 3],
  ['post', 'Postal code', 2],
  ['country', 'Country', 1],
]
const MONEY = [
  ['iban', 'Account (IBAN)', 6],
  ['bank', 'Bank', 3],
  ['bic', 'BIC', 3],
  ['email', 'E-mail', 3],
  ['phone', 'Phone', 3],
]

/** 7.5 as people write it: 7,5 in Latvian and Russian. Both can be typed. */
const typed = (v) => (language() === 'en' ? v : v.replace('.', ','))

/** A field that is sent when it is left, so the invoice beside it changes at once and typing is never disturbed. */
function Field({ value, onSave, label, span, missing, doubt, ...rest }) {
  const id = useId()
  const [draft, setDraft] = useState(null)
  useEffect(() => setDraft(null), [value])
  const save = () => {
    if (draft !== null && draft !== value) onSave(draft)
  }
  const input = (
    <input
      id={id}
      value={draft ?? value}
      onChange={(e) => setDraft(e.target.value)}
      onBlur={save}
      onKeyDown={(e) => e.key === 'Enter' && save()}
      data-missing={(missing && !(draft ?? value)) || undefined}
      data-doubt={!!doubt || undefined}
      autoComplete="off"
      {...rest}
    />
  )
  if (!label) return input
  return (
    <div className="field" style={{ '--span': span }}>
      <label className="label" htmlFor={id}>
        {label}
      </label>
      {input}
      {doubt && <small className="field-err">{doubt}</small>}
    </div>
  )
}

function Party({ who, view, send, fields }) {
  return (
    <div className="bill-grid">
      {fields.map(([key, label, span]) => (
        <Field
          key={key}
          label={label}
          span={span}
          value={view[who][key]}
          missing={view.missing.includes(`${who}.${key}`)}
          doubt={(view.doubts.find(([f]) => f === `${who}.${key}`) || [])[1]}
          onSave={(text) => send({ do: who, field: key, text })}
        />
      ))}
    </div>
  )
}

/** An invoice as a form on the left and as it looks on the right. */
export default function BillView({ job, view, send }) {
  const id = useId()
  const [own, setOwn] = useState(view.missing.some((m) => m.startsWith('seller')))
  const [first] = useState(own) // the first invoice starts with the own company
  const set = (field) => (text) => send({ do: 'set', field, text })
  const doubt = (field) => (view.doubts.find(([f]) => f === field) || [])[1]
  const zero = view.taxed && view.rows.some((r) => r.rate === '0' && (r.name || r.price))
  const known = view.buyers.includes(view.buyer.name)
  const seller = (
    <details className="bill-seller" open={own} onToggle={(e) => setOwn(e.currentTarget.open)}>
      <summary>
        <h2>Your company</h2>
        {view.seller.name && <span translate="no">{view.seller.name}</span>}
      </summary>
      <p className="note">You fill this in once. It stays on this computer.</p>
      <Party who="seller" view={view} send={send} fields={[...PARTY, ...MONEY]} />
      {!view.taxed && <p className="note">Without a VAT number the invoice is made without VAT.</p>}
    </details>
  )
  return (
    <div className="check bill" data-pages>
      <div>
        <div className="bill-kind">
          <Choice
            name="Kind"
            options={[
              ['invoice', 'Usual invoice'],
              ['advance', 'Advance invoice'],
            ]}
            value={view.kind}
            onChange={set('kind')}
          />
          <Choice
            name="Language of the invoice"
            options={[
              ['lv', 'Latvian'],
              ['en', 'English'],
              ['ru', 'Russian'],
            ]}
            value={view.lang}
            onChange={set('lang')}
          />
        </div>
        <div className="bill-grid">
          <Field label="Invoice number" span={3} value={view.number} missing={view.missing.includes('number')} onSave={set('number')} />
          <Field label="Order or contract (optional)" span={3} value={view.ref} onSave={set('ref')} />
          <Field label="Date" span={2} type="date" value={view.date} onSave={set('date')} />
          <Field label="Pay by" span={2} type="date" value={view.due} doubt={doubt('due')} onSave={set('due')} />
          <Field label="Delivered" span={2} type="date" value={view.served} onSave={set('served')} />
        </div>

        {first && seller}
        <h2>Buyer</h2>
        {view.buyers.length > 0 && (
          <div className="row bill-known">
            <select value={known ? view.buyer.name : ''} aria-label="A buyer from before" onChange={(e) => send({ do: 'pick', key: e.target.value })}>
              <option value="" disabled>
                Choose a buyer from before
              </option>
              {view.buyers.map((b) => (
                <option key={b} value={b} translate="no">
                  {b}
                </option>
              ))}
            </select>
            {known && (
              <button type="button" className="link" onClick={() => send({ do: 'forget', key: view.buyer.name })}>
                Forget this buyer
              </button>
            )}
          </div>
        )}
        <Party who="buyer" view={view} send={send} fields={PARTY} />

        <h2>What is sold</h2>
        <datalist id={`${id}-goods`}>
          {view.goods.map((g) => (
            <option key={g} value={g} />
          ))}
        </datalist>
        <div className="helper-table bill-rows">
          <table>
            <thead>
              <tr>
                <th>Item</th>
                <th>Quantity</th>
                <th>Unit</th>
                <th>{view.taxed ? 'Price without VAT' : 'Price'}</th>
                {view.taxed && <th>VAT</th>}
                <th data-right>Amount</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {view.rows.map((r, n) => {
                const put = (field) => (text) => send({ do: 'row', n, field, text })
                const need = view.missing.includes('rows') && (n === 0 || r.name || r.price)
                return (
                  <tr key={n}>
                    <td>
                      <Field aria-label="Item" list={`${id}-goods`} value={r.name} missing={need} onSave={put('name')} />
                    </td>
                    <td>
                      <Field aria-label="Quantity" inputMode="decimal" value={typed(r.count)} missing={need} onSave={put('count')} />
                    </td>
                    <td>
                      <select aria-label="Unit" value={r.unit} onChange={(e) => put('unit')(e.target.value)} translate="no">
                        {view.units.map(([k, name]) => (
                          <option key={k} value={k} translate="no">
                            {name}
                          </option>
                        ))}
                      </select>
                    </td>
                    <td>
                      <Field aria-label="Price" inputMode="decimal" value={typed(r.price)} missing={need} onSave={put('price')} />
                    </td>
                    {view.taxed && (
                      <td>
                        <select aria-label="VAT" value={r.rate} onChange={(e) => put('rate')(e.target.value)}>
                          {RATES.map(([k, name]) => (
                            <option key={k} value={k}>
                              {name}
                            </option>
                          ))}
                        </select>
                      </td>
                    )}
                    <td data-right translate="no">
                      {amount(Number(view.lines[n]))}
                    </td>
                    <td>
                      <button type="button" className="icon-btn" aria-label="Remove this row" title="Remove this row" onClick={() => send({ do: 'drop', n })}>
                        <Bin width={16} height={16} />
                      </button>
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
        <div className="row bill-end">
          <button type="button" className="btn ghost" onClick={() => send({ do: 'add' })}>
            Add a row
          </button>
          <b className="bill-total">
            To pay: <span translate="no">{amount(Number(view.total))} EUR</span>
          </b>
        </div>
        {zero && (
          <div className="bill-grid bill-why">
            <div className="field" style={{ '--span': 3 }}>
              <label className="label" htmlFor={`${id}-why`}>
                Why 0 % VAT?
              </label>
              <select id={`${id}-why`} value={view.why} onChange={(e) => set('why')(e.target.value)}>
                {WHY.map(([k, name]) => (
                  <option key={k} value={k}>
                    {name}
                  </option>
                ))}
              </select>
            </div>
            <Field label="Written on the invoice" span={3} value={view.reason} placeholder={view.usual} onSave={set('reason')} />
          </div>
        )}

        {!first && seller}
        <div className="bill-grid">
          <Field label="Note at the end" span={6} value={view.note} onSave={set('note')} />
        </div>
        {view.missing.length > 0 ? (
          <p className="notice" data-tone="warn">
            <Alert width={16} height={16} />
            <span>The marked fields are still empty. An invoice needs them.</span>
          </p>
        ) : (
          <p className="note">
            {view.extra.xml
              ? 'The XML is an e-invoice after the European standard EN 16931 (Peppol BIS). Klade does not send it. Buyers and prices are remembered on this computer.'
              : 'For an e-invoice (XML) the buyer needs a VAT number or a registration number.'}
          </p>
        )}
      </div>
      <PagePanel job={job} found={NONE} />
    </div>
  )
}
