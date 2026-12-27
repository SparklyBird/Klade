import { useId, useState } from 'react'
import { Choice, amount } from './Helpers.jsx'
import { Workbook } from './SheetPreview.jsx'

/** Two lists side by side: what differs, and what is missing in one of them. */
export default function MatchView({ job, view, send, busy }) {
  const id = useId()
  const { count, heads, numbers, key, names, whole, only } = view
  const [tab, setTab] = useState(count.other ? 'other' : count.a ? 'a' : count.b ? 'b' : 'same')
  const [a, b] = names
  const tabs = [
    ['other', `Different amounts: ${count.other}`],
    ['a', `Only in the first: ${count.a}`],
    ['b', `Only in the second: ${count.b}`],
    ['same', `The same: ${count.same}`],
    ['book', 'Excel file'],
  ]
  const pick = (what, side, none) => (
    <select
      id={`${id}-${what}-${side}`}
      value={view[what][side]}
      disabled={busy}
      aria-label={what === 'key' ? (side ? 'Column in the second list' : 'Column in the first list') : side ? 'Amount in the second list' : 'Amount in the first list'}
      onChange={(e) => send({ do: what, n: side, column: Number(e.target.value) })}
    >
      <option value={-1}>{none}</option>
      {heads[side].map((h, i) => (what === 'key' || numbers[side].includes(i) || view[what][side] === i ? <option key={i} value={i} translate="no">{h}</option> : null))}
    </select>
  )
  const sum = (v) => (v == null ? '' : amount(v))
  const side = tab === 'b' ? 1 : 0
  const rows = tab === 'a' || tab === 'b' ? view.alone[side] : view[tab] || []
  const all = count[tab] || 0
  return (
    <div className="match">
      <div className="match-top">
        <table>
          <thead>
            <tr>
              <th />
              <th>First list</th>
              <th>Second list</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <th>File</th>
              <td translate="no">{a}</td>
              <td translate="no">{b}</td>
            </tr>
            <tr>
              <th>The same row when this is equal</th>
              <td>{pick('key', 0, 'Only the amount')}</td>
              <td>{pick('key', 1, 'Only the amount')}</td>
            </tr>
            <tr>
              <th>Amount</th>
              <td>{pick('sum', 0, 'None')}</td>
              <td>{pick('sum', 1, 'None')}</td>
            </tr>
            {whole[0] != null && whole[1] != null && (
              <tr className="match-sum">
                <th>Total</th>
                <td translate="no">{sum(whole[0])}</td>
                <td translate="no">
                  {sum(whole[1])}
                </td>
              </tr>
            )}
          </tbody>
        </table>
        {view.off != null && (
          <p className="match-off" data-zero={view.off === 0 || undefined}>
            <span>Difference</span>
            <b translate="no">{sum(view.off)}</b>
            {view.off !== 0 &&
              [
                ['Different amounts', view.parts[0]],
                ['Only in the first', view.parts[1]],
                ['Only in the second', view.parts[2]],
              ]
                .filter(([, v]) => v)
                .map(([name, v]) => (
                  <small key={name}>
                    <span>{name}</span> <span translate="no">{sum(v)}</span>
                  </small>
                ))}
          </p>
        )}
      </div>
      {view.turned && <p className="note">In the second list the amounts have the other sign, plus instead of minus. Klade took that into account.</p>}
      <div className="helper-tabs">
        <Choice name="Show" options={tabs} value={tab} onChange={setTab} />
      </div>
      {tab === 'book' ? (
        <Workbook job={job} />
      ) : all === 0 ? (
        <p className="check-none">{tab === 'other' ? 'No amounts differ.' : tab === 'same' ? 'No row is in both lists.' : 'Nothing is missing in the other list.'}</p>
      ) : (
        <div className="helper-table">
          <table>
            {side || tab === 'a' ? (
              <>
                <thead>
                  <tr>
                    {heads[side].map((h, i) => (
                      <th key={i} translate="no" data-right={i === view.sum[side] || undefined}>
                        {h}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {rows.map((r, i) => (
                    <tr key={i}>
                      {r.map((c, k) => (
                        <td key={k} translate="no" data-right={k === view.sum[side] || undefined}>
                          {typeof c === 'number' ? amount(c) : c}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
                {only[side] != null && (
                  <tfoot>
                    <tr>
                      <th colSpan={heads[side].length}>
                        Together: <span translate="no">{amount(only[side])}</span>
                      </th>
                    </tr>
                  </tfoot>
                )}
              </>
            ) : (
              <>
                <thead>
                  <tr>
                    {key[0] >= 0 && <th translate="no">{heads[0][key[0]]}</th>}
                    {view.about && <th translate="no">{view.about}</th>}
                    <th data-right>{tab === 'same' ? 'Amount' : 'First list'}</th>
                    {tab === 'other' && <th data-right>Second list</th>}
                    {tab === 'other' && <th data-right>Difference</th>}
                  </tr>
                </thead>
                <tbody>
                  {rows.map((r, i) => (
                    <tr key={i}>
                      {key[0] >= 0 && (
                        <td>
                          <span translate="no">{r.name}</span>
                          {r.rows > 1 && <small>{`${r.rows} rows, added up`}</small>}
                        </td>
                      )}
                      {view.about && <td translate="no">{r.more}</td>}
                      <td data-right translate="no">{sum(r.a)}</td>
                      {tab === 'other' && <td data-right translate="no">{sum(r.b)}</td>}
                      {tab === 'other' && (
                        <td data-right translate="no">
                          <b translate="no">{sum(r.off)}</b>
                        </td>
                      )}
                    </tr>
                  ))}
                </tbody>
              </>
            )}
          </table>
        </div>
      )}
      {tab !== 'book' && all > rows.length && <p className="note">{`The first ${rows.length} of ${all}. All of them are in the Excel file.`}</p>}
    </div>
  )
}
