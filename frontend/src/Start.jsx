import { useEffect, useId, useRef, useState } from 'react'
import { api } from './api.js'
import { ALL_EXTS, BOOK_EXTS, CONVERT_EXTS, MAIL_EXTS, PICTURE_EXTS, SOURCE_EXTS, STAMP_EXTS, SWAP_EXTS, bytes, deckAmong, extOf, isAllowed, writingIn } from './format.js'
import { Alert, Close, Page } from './Icons.jsx'
import { JobCard } from './JobCard.jsx'
import Ready from './Ready.jsx'
import Say from './Say.jsx'
import { DropZone } from './Sheets.jsx'

const bar = (x, y, w, c = 'currentColor', h = 2) => <rect key={`${x}-${y}`} x={x} y={y} width={w} height={h} rx="1" fill={c} />

/** Small drawings of what comes out. */
export const ART = {
  summarize: (
    <>
      <rect width="64" height="40" fill="#0b2e3f" />
      <circle cx="64" cy="40" r="26" fill="#0f7c90" />
      <circle cx="64" cy="40" r="13" fill="#e8825a" />
      {bar(7, 15, 26, '#fff', 3)}
      {bar(7, 21, 18, '#9fc3cf')}
    </>
  ),
  excel: (
    <>
      <rect width="64" height="40" fill="#fff" />
      <rect width="64" height="9" fill="#1e6b45" />
      {[15, 21, 27].flatMap((y) => [bar(5, y, 18, '#83827d'), bar(32, y, 10, '#83827d'), bar(49, y, 10, '#83827d')])}
      <path d="M0 33h64" stroke="#1e6b45" />
      {[5, 32, 49].map((x) => bar(x, 35, x === 5 ? 12 : 10, '#123f29'))}
    </>
  ),
  pdf: (
    <>
      <rect width="64" height="40" fill="#dddcd8" />
      <path d="M18 3h22l7 7v30H18z" fill="#fff" />
      <path d="M40 3v7h7" fill="#c3c2bd" />
      {[15, 20, 25, 30].map((y, i) => bar(23, y, [18, 14, 18, 10][i], '#83827d'))}
    </>
  ),
  check: (
    <>
      <rect width="64" height="40" fill="#fff" />
      {[7, 14, 21, 28].map((y, i) => bar(6, y, [26, 20, 26, 15][i], '#83827d'))}
      <rect x="4" y="18.500" width="31" height="7" rx="1.500" fill="none" stroke="#c4372b" strokeWidth="1.500" />
      <path d="M35 22h6" stroke="#c4372b" strokeWidth="1.200" />
      <rect x="41" y="15" width="19" height="14" rx="1.500" fill="#fcecea" />
      {bar(44, 19, 12, '#c4372b')}
      {bar(44, 23.5, 8, '#c4372b')}
    </>
  ),
  compare: (
    <>
      <rect width="64" height="40" fill="#dddcd8" />
      <rect x="5" y="5" width="25" height="30" fill="#fff" />
      <rect x="34" y="5" width="25" height="30" fill="#fff" />
      <rect x="7" y="16.500" width="21" height="6" rx="1" fill="#f8dfbf" />
      <rect x="36" y="16.500" width="21" height="6" rx="1" fill="#f8dfbf" />
      {[11, 26].flatMap((y) => [bar(9, y, 16, '#83827d'), bar(38, y, 16, '#83827d')])}
      {bar(9, 18.5, 11, '#8a5a1f')}
      {bar(38, 18.5, 16, '#8a5a1f')}
    </>
  ),
  restyle: (
    <>
      <rect width="64" height="40" fill="#dddcd8" />
      <rect x="4" y="8" width="24" height="24" fill="#fff" />
      {[13, 18, 23].map((y) => bar(8, y, 15, '#83827d'))}
      <path d="M31 20h5m-2-2.500 2.500 2.500-2.500 2.500" stroke="#6a4bb0" strokeWidth="1.500" fill="none" />
      <rect x="39" y="8" width="21" height="24" fill="#6a4bb0" />
      {[13, 18, 23].map((y) => bar(42, y, 13, '#e6dffa'))}
    </>
  ),
}

ART.ask = (
  <>
    <rect width="64" height="40" fill="#dddcd8" />
    <path d="M6 6h36v13H16l-5 5v-5H6z" fill="#fff" />
    {bar(11, 11, 24, '#83827d', 3)}
    <path d="M58 18H27v13h22l5 5v-5h4z" fill="#2b5c8f" />
    {bar(31, 22, 22, '#fff')}
    {bar(31, 26, 14, '#b9cde2')}
  </>
)
ART.proof = (
  <>
    <rect width="64" height="40" fill="#fff" />
    {[8, 32].map((y) => bar(6, y, 50, '#83827d'))}
    {bar(6, 16, 20, '#83827d')}
    {bar(29, 16, 14, '#c4372b')}
    <path d="M28 17h16" stroke="#c4372b" strokeWidth="1.500" />
    {bar(46, 16, 12, '#17785a', 3)}
    {bar(6, 24, 14, '#17785a', 3)}
    {bar(23, 24, 34, '#83827d')}
  </>
)
ART.invoices = (
  <>
    <rect width="64" height="40" fill="#dddcd8" />
    <path d="M4 5h17v24H4z" fill="#fff" stroke="#c3c2bd" />
    <path d="M9 10h17v24H9z" fill="#fff" stroke="#c3c2bd" />
    {[15, 20].map((y) => bar(12, y, 11, '#83827d'))}
    {bar(17, 28, 6, '#1e6b45', 2.5)}
    <path d="M29 21h4m-1.500-2 2 2-2 2" stroke="#1e6b45" strokeWidth="1.500" fill="none" />
    <rect x="37" y="8" width="24" height="25" fill="#fff" />
    <rect x="37" y="8" width="24" height="6" fill="#1e6b45" />
    {[18, 23, 28].flatMap((y) => [bar(40, y, 9, '#83827d'), bar(52, y, 6, '#83827d')])}
  </>
)
ART.bank = (
  <>
    <rect width="64" height="40" fill="#fff" />
    {[
      [7, 40, '#2b5c8f'],
      [14, 27, '#c77700'],
      [21, 33, '#6a4bb0'],
      [28, 14, '#17785a'],
    ].flatMap(([y, w, c]) => [bar(5, y + 0.5, 10, '#83827d'), <rect key={c} x="19" y={y - 0.5} width={w} height="4" rx="1" fill={c} />])}
    <path d="M18.500 4v31" stroke="#c3c2bd" />
  </>
)
ART.letters = (
  <>
    <rect width="64" height="40" fill="#dddcd8" />
    {[0, 1, 2].map((i) => (
      <g key={i} transform={`translate(${6 + i * 19} ${8 - i})`}>
        <rect width="15" height="25" fill="#fff" stroke="#c3c2bd" strokeWidth="0.500" />
        <rect x="2.500" y="4" width="8" height="2.500" rx="1" fill={['#2b5c8f', '#6a4bb0', '#17785a'][i]} />
        {[10, 14, 18].map((y) => (
          <rect key={y} x="2.500" y={y} width="10" height="1.500" rx="0.700" fill="#83827d" />
        ))}
      </g>
    ))}
  </>
)
ART.write = (
  <>
    <rect width="64" height="40" fill="#fff" />
    {bar(6, 7, 24, '#2b5c8f', 4)}
    {[16, 21, 26].map((y, i) => bar(6, y, [34, 30, 18][i], '#83827d'))}
    <path d="M52 8l5 5-17 17-7 2 2-7z" fill="#e8b04a" />
    <path d="M35 25l5 5-7 2z" fill="#14202b" />
  </>
)

ART.pages = (
  <>
    <rect width="64" height="40" fill="#dddcd8" />
    {[5, 24, 43].map((x, i) => (
      <g key={x}>
        <rect x={x} y={i === 1 ? 4 : 8} width="16" height="22" fill="#fff" stroke={i === 1 ? '#2b5c8f' : '#c3c2bd'} />
        {[0, 5, 10].map((y) => bar(x + 3, (i === 1 ? 9 : 13) + y, 10, '#83827d', 1.5))}
      </g>
    ))}
    <path d="M16 34h32m-3-2.500 3 2.500-3 2.500" stroke="#2b5c8f" strokeWidth="1.500" fill="none" />
  </>
)
ART.next = (
  <>
    <rect width="64" height="40" fill="#fff" />
    {bar(5, 6, 12, '#83827d')}
    {bar(29, 5, 12, '#a3a29d', 4)}
    {bar(47, 5, 12, '#6a4bb0', 4)}
    {[14, 21, 28].flatMap((y) => [bar(5, y, 16, '#83827d'), bar(31, y, 10, '#83827d'), <rect key={y} x="47" y={y - 1.5} width="12" height="5" fill="none" stroke="#6a4bb0" strokeWidth="0.800" strokeDasharray="1.500 1" />])}
    <path d="M52 35H36m3-2.500L36 35l3 2.500" stroke="#6a4bb0" strokeWidth="1.200" fill="none" />
  </>
)
ART.hide = (
  <>
    <rect width="64" height="40" fill="#fff" />
    {[8, 16, 24, 32].map((y) => bar(6, y, 52, '#bdbcb7'))}
    <rect x="14" y="6" width="19" height="6" rx="1" fill="#14202b" />
    <rect x="34" y="14" width="22" height="6" rx="1" fill="#14202b" />
    <rect x="6" y="30" width="16" height="6" rx="1" fill="#14202b" />
  </>
)
ART.back = (
  <>
    <rect width="64" height="40" fill="#fff" />
    {[8, 16, 24, 32].map((y) => bar(6, y, 52, '#bdbcb7'))}
    <rect x="14" y="5" width="19" height="8" rx="1" fill="#d3ebe1" />
    {bar(17, 8, 13, '#17785a')}
    <rect x="34" y="21" width="22" height="8" rx="1" fill="#d3ebe1" />
    {bar(37, 24, 16, '#17785a')}
  </>
)
ART.paid = (
  <>
    <rect width="64" height="40" fill="#fff" />
    {[8, 18, 28].map((y, i) => (
      <g key={y}>
        {bar(6, y, 22, '#83827d')}
        {bar(36, y, 10, '#83827d')}
        {i === 1 ? <path d={`M53 ${y - 2}l5 5m0-5-5 5`} stroke="#c4372b" strokeWidth="1.800" /> : <path d={`M52 ${y + 0.5}l2.500 2.500 5-5`} stroke="#17785a" strokeWidth="1.800" fill="none" />}
      </g>
    ))}
  </>
)
ART.match = (
  <>
    <rect width="64" height="40" fill="#dddcd8" />
    <rect x="4" y="4" width="25" height="32" fill="#fff" />
    <rect x="35" y="4" width="25" height="32" fill="#fff" />
    <rect x="35" y="17" width="25" height="6" fill="#f8dfbf" />
    <rect x="4" y="17" width="25" height="6" fill="#f8dfbf" />
    {[9, 19, 29].map((y) => bar(7, y, 10, '#83827d'))}
    {[9, 19, 29].map((y) => bar(21, y, 5, '#83827d'))}
    {[9, 19].flatMap((y) => [bar(38, y, 10, '#83827d'), bar(52, y, 5, y === 19 ? '#c4372b' : '#83827d')])}
    <rect x="37" y="27.500" width="21" height="5" fill="none" stroke="#c4372b" strokeWidth="0.900" strokeDasharray="1.500 1" />
    <path d="M30 10h4M30 20h4" stroke="#17785a" strokeWidth="1.500" />
  </>
)
ART.calc = (
  <>
    <rect width="64" height="40" fill="#fff" />
    <rect width="64" height="8" fill="#17785a" />
    {[0, 1, 2].map((i) => bar(5 + i * 13, 3, 8, '#bfe3d6'))}
    {[14, 22, 30].flatMap((y) => [bar(5, y, 9, '#83827d'), bar(18, y, 7, '#83827d'), bar(31, y, 7, '#83827d')])}
    <rect x="42" y="8" width="22" height="32" fill="#d3ebe1" />
    {[14, 22].map((y) => bar(50, y, 10, '#17785a'))}
    <path d="M46 28h14M46 32h14" stroke="#17785a" strokeWidth="2" />
  </>
)
ART.pay = (
  <>
    <rect width="64" height="40" fill="#fff" />
    <path d="M9 14 22 6l13 8z" fill="#17785a" />
    {[11, 18, 25, 31].map((x) => (
      <path key={x} d={`M${x} 16h3v11h-3z`} fill="#17785a" />
    ))}
    <path d="M8 29h28v3H8z" fill="#17785a" />
    <path d="M58 20H43m5-5-5 5 5 5" fill="none" stroke="#123f29" strokeWidth="2.500" />
  </>
)
ART.slips = (
  <>
    <rect width="64" height="40" fill="#dddcd8" />
    <path d="M22 3h28v32H22z" fill="#f3f2ee" />
    <path d="M14 6h28v32H14z" fill="#fff" />
    <circle cx="21" cy="14" r="3.500" fill="#17785a" />
    {bar(28, 12, 10, '#14202b', 3)}
    {[21, 25, 29].flatMap((y) => [bar(18, y, 9, '#83827d'), bar(32, y, 6, '#83827d')])}
    {bar(28, 33, 10, '#17785a', 3)}
  </>
)
ART.balance = (
  <>
    <rect width="64" height="40" fill="#fff" />
    <path d="M32 7v26M22 34h20" stroke="#14202b" strokeWidth="2" />
    <path d="M12 12h40" stroke="#14202b" strokeWidth="2" />
    <path d="M5 23 12 12l7 11z" fill="none" stroke="#83827d" />
    <path d="M45 23l7-11 7 11z" fill="none" stroke="#83827d" />
    <path d="M4 23h16a8 5 0 0 1-16 0z" fill="#17785a" />
    <path d="M44 23h16a8 5 0 0 1-16 0z" fill="#17785a" />
  </>
)
ART.partners = (
  <>
    <rect width="64" height="40" fill="#fff" />
    {[8, 18, 28].map((y, i) => (
      <g key={y}>
        {bar(6, y + 1, [20, 15, 18][i], '#83827d')}
        {bar(34, y + 1, 12, '#c3c2bd')}
        <circle cx="55" cy={y + 2} r="4" fill={i === 1 ? '#c4372b' : '#17785a'} />
      </g>
    ))}
    <path d="m53 10 1.500 1.500L57 8.500M53 30l1.500 1.500 2.500-3M53.500 18.500l3 3m0-3-3 3" fill="none" stroke="#fff" strokeWidth="1.300" />
  </>
)
ART.bill = (
  <>
    <rect width="64" height="40" fill="#dddcd8" />
    <path d="M14 2h36v36H14z" fill="#fff" />
    {bar(18, 6, 15, '#14202b', 3)}
    {bar(41, 6, 6, '#83827d')}
    {[14, 19, 24].flatMap((y) => [bar(18, y, 15, '#a3a29d', 1.5), bar(41, y, 6, '#a3a29d', 1.5)])}
    <path d="M18 28.500h29" stroke="#14202b" strokeWidth="0.900" />
    {bar(34, 31, 13, '#17785a', 3)}
  </>
)
ART.dates = (
  <>
    <rect width="64" height="40" fill="#dddcd8" />
    <rect x="14" y="5" width="36" height="31" rx="1.500" fill="#fff" />
    <path d="M14 6.500a1.500 1.500 0 0 1 1.500-1.500h33a1.500 1.500 0 0 1 1.500 1.500V12H14z" fill="#c77700" />
    {[16, 22, 28].flatMap((y) => [18, 25, 32, 39].map((x) => <rect key={`${x}-${y}`} x={x} y={y} width="5" height="4" fill={x === 32 && y === 22 ? '#c77700' : '#dddcd8'} />))}
  </>
)

ART.receipts = (
  <>
    <rect width="64" height="40" fill="#dddcd8" />
    <path d="M7 3h16v32l-2.700-2-2.700 2-2.600-2-2.700 2-2.600-2L7 35z" fill="#fff" stroke="#c3c2bd" strokeWidth="0.500" />
    {[8, 13, 18].flatMap((y) => [bar(10, y, 6, '#83827d', 1.5), bar(17.5, y, 3, '#83827d', 1.5)])}
    {bar(10, 24, 10.5, '#c77700', 3)}
    <path d="M27 20h4m-1.500-2 2 2-2 2" stroke="#1e6b45" strokeWidth="1.500" fill="none" />
    <rect x="36" y="8" width="24" height="24" fill="#fff" />
    <rect x="36" y="8" width="24" height="5" fill="#1e6b45" />
    {[17, 22, 27].flatMap((y) => [bar(39, y, 9, '#83827d'), bar(51, y, 6, '#83827d')])}
  </>
)
ART.accounts = (
  <>
    <rect width="64" height="40" fill="#fff" />
    <path d="M6 9h52M32 9v27" stroke="#14202b" strokeWidth="1.500" />
    {bar(12, 4, 12, '#2b5c8f', 2.5)}
    {bar(39, 4, 12, '#6a4bb0', 2.5)}
    {[14, 21].map((y) => bar(9, y, 17, '#83827d'))}
    {[14, 21, 28].map((y) => bar(37, y, 17, '#83827d'))}
    {bar(9, 28, 9, '#83827d')}
  </>
)
ART.explain = (
  <>
    <rect width="64" height="40" fill="#fff" />
    <path d="M5 35h54" stroke="#c3c2bd" />
    <rect x="7" y="12" width="8" height="23" fill="#2b5c8f" />
    <rect x="18" y="7" width="8" height="5" fill="#17785a" />
    <rect x="29" y="7" width="8" height="13" fill="#c4372b" />
    <rect x="40" y="20" width="8" height="5" fill="#c4372b" />
    <rect x="51" y="25" width="8" height="10" fill="#2b5c8f" />
  </>
)
ART.contract = (
  <>
    <rect width="64" height="40" fill="#dddcd8" />
    <path d="M6 3h25v34H6z" fill="#fff" />
    {[8, 13, 23, 28].map((y) => bar(10, y, 17, '#a3a29d', 1.5))}
    <rect x="8.500" y="16.500" width="20" height="4.500" rx="1" fill="#f8dfbf" />
    {bar(10, 18, 14, '#8a5a1f', 1.5)}
    <path d="M31 19h5" stroke="#8a5a1f" strokeWidth="1.200" />
    <rect x="36" y="11" width="23" height="16" rx="1.500" fill="#fff" />
    {bar(39, 15, 17, '#8a5a1f')}
    {bar(39, 20, 11, '#83827d')}
  </>
)
ART.form = (
  <>
    <rect width="64" height="40" fill="#fff" />
    {[7, 17, 27].map((y) => (
      <g key={y}>
        {bar(5, y + 1, 14, '#83827d')}
        <path d={`M23 ${y + 5}h36`} stroke="#83827d" strokeWidth="0.800" />
      </g>
    ))}
    {bar(25, 7, 24, '#2b5c8f', 3)}
    {bar(25, 17, 16, '#2b5c8f', 3)}
  </>
)
ART.names = (
  <>
    <rect width="64" height="40" fill="#dddcd8" />
    {[4, 15, 26].map((y, i) => (
      <g key={y}>
        <path d={`M5 ${y}h6l2 2v7H5z`} fill="#fff" stroke="#c3c2bd" strokeWidth="0.500" />
        {bar(17, y + 1, 9, '#a3a29d', 1.5)}
        <path d={`M29 ${y + 2}h5m-1.500-1.500 1.500 1.500-1.500 1.500`} stroke="#17785a" strokeWidth="1.200" fill="none" />
        {bar(37, y + 0.5, [23, 18, 21][i], '#17785a', 3)}
        {bar(37, y + 5, [14, 20, 10][i], '#83827d', 1.5)}
      </g>
    ))}
  </>
)
ART.word = (
  <>
    <rect width="64" height="40" fill="#dddcd8" />
    <rect x="5" y="6" width="20" height="28" fill="#fff" />
    <rect x="8" y="10" width="10" height="4" rx="1" fill="#c4372b" />
    {[18, 22, 26].map((y) => bar(8, y, 14, '#b9b7b1'))}
    <path d="M28 20h5m-2-2.500 2.500 2.500-2.500 2.500" stroke="#2b5c8f" strokeWidth="1.500" fill="none" />
    <rect x="37" y="4" width="22" height="32" fill="#fff" />
    <rect x="37" y="4" width="22" height="5" fill="#2b5c8f" />
    {bar(40, 13, 11, '#14202b', 3)}
    {[20, 25].map((y) => bar(40, y, 16, '#83827d'))}
    {bar(40, 30, 7, '#83827d')}
    <path d="M50 28v6" stroke="#2b5c8f" strokeWidth="1.500" />
  </>
)
ART.digest = (
  <>
    <rect width="64" height="40" fill="#dddcd8" />
    {[0, 1, 2, 3].map((i) => (
      <rect key={i} x={4 + i * 2.5} y={4 + i * 2} width="17" height="24" fill="#fff" stroke="#c3c2bd" strokeWidth="0.700" />
    ))}
    {[14, 18, 22, 26, 30].map((y) => bar(14, y, 12, '#b9b7b1', 1.5))}
    <path d="M32 21h5m-2-2.500 2.500 2.500-2.500 2.500" stroke="#c77700" strokeWidth="1.500" fill="none" />
    <rect x="41" y="7" width="19" height="26" fill="#fff" />
    {[12, 19, 26].map((y) => (
      <g key={y}>
        <circle cx="45" cy={y + 1} r="1.500" fill="#c77700" />
        {bar(48.5, y, 8, '#14202b')}
      </g>
    ))}
  </>
)
ART.minutes = (
  <>
    <rect width="64" height="40" fill="#fff" />
    {['#2b5c8f', '#6a4bb0', '#17785a'].map((c, i) => (
      <g key={c} fill={c}>
        <circle cx={9 + i * 10} cy="7" r="2.800" />
        <path d={`M${4.5 + i * 10} 15.500a4.500 4.500 0 0 1 9 0z`} />
      </g>
    ))}
    {[21, 27, 33].map((y, i) => (
      <g key={y}>
        <path d={`M5 ${y + 1}l1.800 1.800 3-3.600`} stroke="#6a4bb0" strokeWidth="1.500" fill="none" />
        {bar(13, y, [26, 20, 24][i], '#83827d')}
        {bar(48, y, 11, i === 1 ? '#e8b04a' : '#c3c2bd', 2.5)}
      </g>
    ))}
  </>
)
ART.swap = (
  <>
    <rect width="64" height="40" fill="#dddcd8" />
    {[4, 24, 44].map((x, i) => (
      <g key={x}>
        <rect x={x} y="6" width="16" height="28" fill="#fff" />
        <rect x={x} y="6" width="16" height="4" fill={['#2b5c8f', '#1e6b45', '#c4541f'][i]} />
        {[14, 27].map((y) => bar(x + 3, y, 10, '#b9b7b1'))}
        <rect x={x + 2} y="18.500" width="12" height="5" rx="1" fill="#e6dffa" />
        {bar(x + 3.5, 20, 9, '#6a4bb0')}
      </g>
    ))}
  </>
)
ART.hours = (
  <>
    <rect width="64" height="40" fill="#fff" />
    <rect width="64" height="8" fill="#17785a" />
    {[0, 1, 2, 3].map((r) => (
      <g key={r}>
        {bar(4, 12.5 + r * 7, 11, '#83827d')}
        {[0, 1, 2, 3, 4, 5, 6].map((c) => (
          <rect key={c} x={19 + c * 6} y={11 + r * 7} width="4.800" height="5" fill={c > 4 ? '#e7e6e1' : r === 1 && c > 1 ? '#e8b04a' : '#a9d3c4'} />
        ))}
      </g>
    ))}
  </>
)
ART.join = (
  <>
    <rect width="64" height="40" fill="#dddcd8" />
    {[4, 15, 26].map((y) => (
      <g key={y}>
        <rect x="5" y={y} width="17" height="9" fill="#fff" />
        <rect x="5" y={y} width="17" height="2.500" fill="#1e6b45" />
        {bar(7, y + 4.5, 13, '#b9b7b1', 1.5)}
      </g>
    ))}
    <path d="M25 20h8m-2.500-2.500L33 20l-2.500 2.500" stroke="#1e6b45" strokeWidth="1.500" fill="none" />
    <rect x="37" y="4" width="22" height="31" fill="#fff" />
    <rect x="37" y="4" width="22" height="4" fill="#1e6b45" />
    {[11, 15, 19, 23, 27, 31].map((y) => bar(39.5, y, 17, '#83827d', 1.5))}
  </>
)
ART.stamp = (
  <>
    <rect width="64" height="40" fill="#dddcd8" />
    <rect x="12" y="3" width="40" height="37" fill="#fff" />
    {[8, 12, 16].map((y, i) => bar(17, y, [30, 30, 18][i], '#b9b7b1', 1.5))}
    <g transform="rotate(-9 38 28)">
      <rect x="25" y="21" width="26" height="13" rx="1.500" fill="none" stroke="#1f3fa8" strokeWidth="1.500" />
      {bar(29, 24, 18, '#1f3fa8')}
      <path d="M29 31c2-3 3-3 4 0s3-2 5-1 5 0 8-1" stroke="#14202b" strokeWidth="1" fill="none" />
    </g>
  </>
)
ART.find = (
  <>
    <rect width="64" height="40" fill="#dddcd8" />
    <path d="M5 9h15l3 4h25v21H5z" fill="#e8b04a" />
    <path d="M9 16h35v3H9z" fill="#fff" opacity="0.700" />
    <circle cx="42" cy="21" r="9" fill="#fff" stroke="#14202b" strokeWidth="2" />
    {bar(37, 18, 10, '#c77700')}
    {bar(37, 22, 7, '#b9b7b1')}
    <path d="M48.500 27.500L56 35" stroke="#14202b" strokeWidth="3" strokeLinecap="round" />
  </>
)
ART.mail = (
  <>
    <rect width="64" height="40" fill="#dddcd8" />
    <rect x="5" y="5" width="32" height="21" rx="1" fill="#fff" />
    <path d="M5 6l16 11L37 6" stroke="#83827d" strokeWidth="1.300" fill="none" />
    <rect x="27" y="17" width="32" height="19" rx="1" fill="#2b5c8f" />
    {[21, 25, 29].map((y, i) => bar(31, y, [22, 18, 10][i], '#fff'))}
  </>
)

/** Everything Klade can do, by what it is for. many: name and hint when several files are there, without it the job takes one file.
    files: not from pasted text. from: hint when a file is there. */
const GROUPS = [
  {
    name: 'Turn it into',
    tone: 'source',
    jobs: [
      { id: 'summarize', name: 'Slides', text: 'A short presentation of the report. Uses AI.', exts: SOURCE_EXTS, many: ['One presentation', 'With the main points of all files. Uses AI.'] },
      { id: 'excel', name: 'Excel', text: 'All tables and text, with real numbers and totals.', exts: CONVERT_EXTS.filter((e) => !BOOK_EXTS.includes(e)), many: ['Excel', 'One workbook for each file.'] },
      { id: 'pdf', name: 'PDF', text: 'To send or print.', exts: CONVERT_EXTS, many: ['PDF', 'One for each file.'] },
      { id: 'word', name: 'Word', text: 'A PDF or a scan becomes a file you can change.', exts: ['.pdf', ...PICTURE_EXTS], many: ['Word', 'One file you can change for each of them.'] },
      { id: 'restyle', name: 'Another look', text: 'The same content in the style of another file.', exts: SOURCE_EXTS },
      { id: 'invoices', name: 'Invoice table', text: 'Supplier, date, VAT and total, for one invoice or thirty.', exts: [...CONVERT_EXTS, '.xml'], many: ['Invoice table', 'All invoices in one Excel table.'], files: true },
      { id: 'receipts', name: 'Receipts', text: 'Photos of receipts become a table of expenses.', exts: CONVERT_EXTS, many: ['Receipts', 'All receipts in one table of expenses.'], files: true },
      { id: 'pages', name: 'PDF pages', text: 'Join, split, turn and reorder pages.', exts: ['.pdf', ...PICTURE_EXTS], many: ['PDF pages', 'Join them into one PDF, in any order.'], files: true },
      { id: 'join', name: 'Join tables', text: 'Twelve monthly files become one table.', exts: CONVERT_EXTS, many: ['Join tables', 'All of them become one table.'], files: true },
      { id: 'names', name: 'Name and sort files', text: 'Scans get names with date, partner and amount.', exts: ALL_EXTS, many: ['Name and sort files', 'Date, partner and amount become the name.'], files: true },
    ],
  },
  {
    name: 'Read and check',
    tone: 'attn',
    jobs: [
      { id: 'check', name: 'Check for mistakes', text: 'Totals, years, pages, and sentences that contradict each other.', exts: CONVERT_EXTS, many: ['Check for mistakes', 'Every file on its own.'] },
      { id: 'compare', name: 'Compare', text: 'With another file: last year’s report, or an earlier draft.', exts: CONVERT_EXTS, many: ['Compare', 'What changed from one file to the other.'] },
      { id: 'ask', name: 'Ask questions', text: 'Answers with the sentence and the page. Uses AI.', exts: SOURCE_EXTS, many: ['Ask questions', 'About all files together. Uses AI.'] },
      { id: 'digest', name: 'Summary', text: 'A long file on one page, with page numbers. Uses AI.', exts: SOURCE_EXTS, many: ['Summary', 'All files on one page. Uses AI.'] },
      { id: 'find', name: 'Find in files', text: 'Words, amounts and dates in all files of a folder.', exts: [], none: true },
      { id: 'dates', name: 'Dates and deadlines', text: 'From contracts and letters into your calendar.', exts: CONVERT_EXTS, many: ['Dates and deadlines', 'From all files into one calendar.'] },
      { id: 'match', name: 'Match two lists', text: 'What is missing in one of them, and which amounts differ.', exts: CONVERT_EXTS, many: ['Match two lists', 'Row by row, by number and amount.'], files: true, most: 2 },
      { id: 'partners', name: 'Check partners', text: 'VAT numbers and companies, against the public registers.', exts: CONVERT_EXTS, many: ['Check partners', 'The numbers from all files in one list.'], files: true },
      { id: 'explain', name: 'Explain the numbers', text: 'Why the profit changed, and a draft of the management report.', exts: CONVERT_EXTS, files: true },
      { id: 'contract', name: 'Read a contract', text: 'Costs, notice periods and unusual terms in plain words.', exts: CONVERT_EXTS, many: ['Read a contract', 'The contract and its annexes together.'] },
    ],
  },
  {
    name: 'Write and change',
    tone: 'style',
    jobs: [
      { id: 'write', name: 'Write a new file', text: 'Say what it should be about. Uses AI.', from: 'A letter or a summary from this file. Uses AI.', exts: SOURCE_EXTS, files: true },
      { id: 'proof', name: 'Proofread or translate', text: 'Only the words change, the layout stays. Uses AI.', exts: ['.docx'] },
      { id: 'letters', name: 'Letters from a table', text: 'The same letter for each row of an Excel table.', exts: ['.docx', ...BOOK_EXTS], many: ['Letters from a table', 'One letter for each row of the table.'], files: true, most: 2 },
      { id: 'next', name: 'Next year’s report', text: 'The same report with new years and an empty column.', exts: ['.docx'], files: true },
      { id: 'form', name: 'Fill in a form', text: 'An empty Word form, filled in from your files.', exts: SOURCE_EXTS, many: ['Fill in a form', 'The form is filled in from the other files.'], files: true },
      { id: 'mail', name: 'Answer an e-mail', text: 'The main points and a draft of your answer. Uses AI.', exts: MAIL_EXTS },
      { id: 'minutes', name: 'Meeting minutes', text: 'Rough notes become decisions, tasks and dates. Uses AI.', exts: SOURCE_EXTS, many: ['Meeting minutes', 'From all notes together. Uses AI.'] },
      { id: 'swap', name: 'Change in many files', text: 'A new address, name or year, in all files at once.', exts: SWAP_EXTS, many: ['Change in many files', 'The same words, in all of them at once.'], files: true },
      { id: 'stamp', name: 'Stamp and sign', text: '“True copy”, your signature, page numbers or a watermark.', exts: STAMP_EXTS, many: ['Stamp and sign', 'The same stamp on all of them.'], files: true },
      { id: 'bill', name: 'Make an invoice', text: 'As PDF, Word and XML. Your buyers are remembered.', exts: [], none: true },
    ],
  },
  {
    name: 'Office work',
    tone: 'result',
    jobs: [
      { id: 'bank', name: 'Sort a bank statement', text: 'Payments by category, with the sums of each month.', exts: [...CONVERT_EXTS, '.xml'], many: ['Sort bank statements', 'All payments in one Excel file.'], files: true },
      { id: 'paid', name: 'Paid or not', text: 'Your invoices against the bank statement.', exts: [...CONVERT_EXTS, '.xml'], many: ['Paid or not', 'The invoices against the bank statement.'], files: true },
      { id: 'calc', name: 'Calculate', text: 'Salaries, VAT, late interest and more, from the columns of a table.', exts: CONVERT_EXTS, files: true },
      { id: 'pay', name: 'Payment file', text: 'Salaries or bills in one file for the internet bank.', exts: CONVERT_EXTS, files: true },
      { id: 'hours', name: 'Timesheet', text: 'The hours of every employee, with holidays and vacations.', from: 'The employees come from this file.', exts: CONVERT_EXTS, files: true },
      { id: 'slips', name: 'Payslips', text: 'One page for each employee, from a list of salaries.', exts: CONVERT_EXTS, files: true },
      { id: 'balance', name: 'Reconciliation statements', text: 'Invoices, payments and the balance of every partner, ready to sign.', exts: [...CONVERT_EXTS, '.xml'], many: ['Reconciliation statements', 'From invoices and the bank statement.'], files: true },
      { id: 'accounts', name: 'Accounts', text: 'Debit and credit for invoices and payments.', exts: [...CONVERT_EXTS, '.xml'], many: ['Accounts', 'Debit and credit for all of them.'], files: true },
      { id: 'hide', name: 'Hide private data', text: 'Names, codes and accounts, before you share a file.', exts: ['.docx', '.pdf', '.txt', '.md'] },
      { id: 'back', name: 'Names back', text: 'Puts hidden names back, after an AI worked on the file.', exts: ['.docx', '.txt', '.md'] },
    ],
  },
]
export const JOBS = GROUPS.flatMap((g) => g.jobs)

/** What a file is, and which jobs that suggests. */
const KINDS = { report: 'Annual report', invoice: 'Invoice', statement: 'Bank statement', contract: 'Contract', table: 'Table', scan: 'Scan or photo', slides: 'Presentation', hidden: 'With hidden names', mail: 'E-mail message' }
const SUITS = { report: ['check', 'explain', 'next', 'summarize'], invoice: ['invoices', 'accounts'], statement: ['bank', 'accounts'], contract: ['contract', 'dates', 'ask'], table: ['calc', 'summarize'], scan: ['word', 'excel', 'receipts'], slides: ['restyle'], hidden: ['back'], mail: ['mail'] }
const told = new WeakMap() // file -> { kind, year }
export const kindOf = (file) => (told.get(file) || {}).kind || ''
const LOOKED = 40 * 1024 * 1024 // a larger one would only be sent around

const suited = (files) => {
  const kinds = files.map((f) => (told.get(f) || {}).kind).filter(Boolean)
  if (!kinds.length || kinds.length < files.length) return []
  if (files.length === 1) return kinds[0] === 'invoice' && BOOK_EXTS.includes(extOf(files[0].name)) ? ['calc', ...SUITS.invoice] : SUITS[kinds[0]] || []
  if (kinds.includes('statement') && kinds.some((k) => k === 'invoice' || k === 'table')) return ['paid', 'accounts', 'balance']
  if (kinds.every((k) => k === 'table')) return files.length === 2 ? ['match', 'join'] : ['join']
  if (kinds.every((k) => k === 'report')) return files.length === 2 ? ['compare'] : ['check']
  if (kinds.every((k) => k === kinds[0])) return { invoice: ['invoices', 'accounts'], statement: ['bank', 'accounts'], contract: ['contract', 'dates'], scan: ['receipts', 'pages'] }[kinds[0]] || []
  return kinds.length > 2 ? ['names'] : []
}

const MOST = 30

/** The first page: files go in, then Klade asks what they should become. only: one of the doors, when it was chosen above.
    single: several pictures are the pages of one document. */
/** only: the page of one job, "check" or "compare". page: what it needs besides. */
export default function Start({ only, page, files, onFiles, single, onSingle, text, onText, pasting, onPasting, onChoose, starting, error, ready, onOpenSettings, onRun }) {
  const id = useId()
  const second = useRef(null)
  const more = useRef(null)
  const [warn, setWarn] = useState('')
  const has = pasting ? text.trim().length > 0 : files.length > 0
  const pictures = files.length > 1 && files.every((f) => PICTURE_EXTS.includes(extOf(f.name)))
  const several = !pasting && files.length > 1 && !(pictures && single)
  const exts = only ? CONVERT_EXTS : ALL_EXTS
  /** Names cannot come back into a file that hides none. */
  const bare = (d) => d.id === 'back' && !pasting && files.length === 1 && !['hidden', undefined].includes((told.get(files[0]) || {}).kind)
  /** Whether a job can start with what is there. Without a file every job can be opened, and asks for its files itself. */
  const fits = (d) => {
    if (!has || d.none) return true
    if (pasting) return !d.files && d.id !== 'compare'
    if (several && !d.many) return false
    if (d.id === 'compare' && (files.length > 2 || (pictures && single))) return false
    if (d.most && files.length > d.most) return false
    if (bare(d)) return false
    return files.every((f) => d.exts.includes(extOf(f.name)))
  }

  // Klade looks into every new file for a moment
  const [, seen] = useState(0)
  useEffect(() => {
    if (pasting) return
    const older = page && page.older
    ;[...files, ...(older ? [older] : [])].filter((f) => !told.has(f) && f.size < LOOKED).forEach((f) => {
      told.set(f, {})
      api.recognise(f).then(
        (d) => {
          told.set(f, d)
          seen((n) => n + 1)
        },
        () => {},
      )
    })
  }, [files, page && page.older, pasting])
  const best = pasting || starting ? [] : suited(files)

  const add = (list) => {
    const good = [...list].filter((f) => isAllowed(f, exts))
    const all = [...files, ...good.filter((f) => !files.some((x) => x.name === f.name && x.size === f.size && x.lastModified === f.lastModified))]
    setWarn(good.length < list.length ? 'Some files were left out, because Klade cannot read them.' : all.length > MOST ? `Only the first ${MOST} files were taken.` : '')
    if (good.length) onFiles(all.slice(0, MOST))
  }
  // files that were copied in Explorer, or a screenshot
  const paste = useRef(null)
  paste.current = (e) => {
    const list = [...e.clipboardData.files]
    if (pasting || starting || !list.length || writingIn(e.target)) return
    e.preventDefault()
    add(list)
  }
  useEffect(() => {
    const onPaste = (e) => paste.current(e)
    document.addEventListener('paste', onPaste)
    return () => document.removeEventListener('paste', onPaste)
  }, [])

  // a file can be dropped anywhere on the page
  const [over, setOver] = useState(false)
  const drop = useRef(null)
  drop.current = (e) => {
    setOver(false)
    if (e.defaultPrevented || !e.dataTransfer || !e.dataTransfer.files.length) return
    e.preventDefault()
    if (!pasting && !starting) add(e.dataTransfer.files)
  }
  useEffect(() => {
    let timer
    const onOver = (e) => {
      if (!e.dataTransfer || ![...e.dataTransfer.types].includes('Files')) return
      e.preventDefault()
      setOver(true)
      clearTimeout(timer)
      timer = setTimeout(() => setOver(false), 250) // it comes again and again while the file is above the page
    }
    const onDrop = (e) => drop.current(e)
    document.addEventListener('dragover', onOver)
    document.addEventListener('drop', onDrop)
    return () => {
      clearTimeout(timer)
      document.removeEventListener('dragover', onOver)
      document.removeEventListener('drop', onDrop)
    }
  }, [])

  const open = (d) => {
    if (d.none) onChoose(d.id)
    else if (d.id === 'compare' && files.length === 1) second.current.click()
    else onChoose(d.id, several)
  }
  // what a job does, a moment after the mouse has come to it. From one to the next it goes faster
  const [tip, setTip] = useState(null) // { id, box }
  const wait = useRef(0)
  const near = (d, el) => {
    clearTimeout(wait.current)
    wait.current = setTimeout(() => el.isConnected && setTip({ id: d.id, box: el.getBoundingClientRect() }), tip ? 90 : 450)
  }
  const away = (now) => {
    clearTimeout(wait.current)
    if (now === true) setTip(null)
    else wait.current = setTimeout(() => setTip(null), 120)
  }
  useEffect(() => () => clearTimeout(wait.current), [])
  useEffect(() => {
    if (!tip) return
    const gone = () => away(true)
    const key = (e) => e.key === 'Escape' && gone()
    window.addEventListener('scroll', gone, true)
    window.addEventListener('resize', gone)
    document.addEventListener('keydown', key)
    return () => {
      window.removeEventListener('scroll', gone, true)
      window.removeEventListener('resize', gone)
      document.removeEventListener('keydown', key)
    }
  }, [tip])

  const cardOf = (which) => {
    const d = JOBS.find((x) => x.id === which)
    const no = has && !pasting && !fits(d) && !bare(d)
    return { name: d.name, tone: GROUPS.find((g) => g.jobs.includes(d)).tone, warn: bare(d) ? 'Nothing is hidden in this file.' : no ? (files.length > 1 ? 'Not from these files' : `Not from ${extOf(files[0].name)} files`) : '' }
  }
  const door = (d) => {
    const deck = d.id === 'summarize' && !pasting && deckAmong(files)
    const [name, hint] = deck ? ['Slides', `In the look of ${deck.name}. Uses AI.`] : several && d.many ? d.many : [d.name, has && !several && d.from ? d.from : d.text]
    const fit = fits(d)
    return (
      <li key={d.id} onPointerEnter={(e) => e.pointerType !== 'touch' && near(d, e.currentTarget)} onPointerLeave={away} onPointerDown={() => away(true)}>
        <button
          type="button"
          data-best={(fit && best.includes(d.id)) || undefined}
          disabled={!fit || starting}
          aria-describedby={tip && tip.id === d.id ? `${id}-tip` : undefined}
          onClick={() => open(d)}
          onFocus={(e) => e.currentTarget.matches(':focus-visible') && near(d, e.currentTarget.parentElement)}
          onBlur={away}
        >
          <svg viewBox="0 0 64 40" aria-hidden="true">
            {ART[d.id]}
          </svg>
          <span>
            <b>
              {name}
              {fit && best.includes(d.id) && <i>Fits</i>}
            </b>
            <small>{bare(d) ? 'Nothing is hidden in this file.' : hint}</small>
          </span>
        </button>
      </li>
    )
  }
  const kindOfFile = (f) => {
    const { kind, year } = (f && told.get(f)) || {}
    return KINDS[kind] ? (year ? `${KINDS[kind]} ${year}` : KINDS[kind]) : ''
  }
  const written = (
    <div className="start-paste">
      <textarea value={text} onChange={(e) => onText(e.target.value)} placeholder="Paste the text here" aria-label="Text" rows={8} autoFocus />
      <button type="button" className="link" onClick={() => onPasting(false)}>
        Use a file instead
      </button>
    </div>
  )
  const list = (
    <>
      <ul className="start-files">
        {files.map((f, i) => (
          <li key={`${f.name}-${i}`} className="start-file">
            <Page width={files.length > 1 ? 20 : 26} height={files.length > 1 ? 20 : 26} />
            <span className="start-name" translate="no">{f.name}</span>
            <span className="chip-meta">{bytes(f.size)}</span>
            {kindOfFile(f) && <span className="start-kind">{kindOfFile(f)}</span>}
            <button type="button" className="icon-btn" onClick={() => onFiles(files.filter((x) => x !== f))} aria-label={`Remove ${f.name}`} title="Remove">
              <Close width={16} height={16} />
            </button>
          </li>
        ))}
      </ul>
      <div className="start-more">
        <button type="button" className="link" onClick={() => more.current.click()}>
          Add another file
        </button>
        {pictures && (
          <div className="seg seg-sm" role="radiogroup" aria-label="These pictures are">
            {[
              [true, 'Pages of one document'],
              [false, 'Separate documents'],
            ].map(([v, name]) => (
              <label key={name}>
                <input type="radio" name={`${id}-single`} checked={single === v} onChange={() => onSingle(v)} />
                <span>{name}</span>
              </label>
            ))}
          </div>
        )}
      </div>
    </>
  )
  const adder = <input ref={more} className="vh" type="file" multiple tabIndex={-1} aria-hidden="true" accept={exts.join(',')} onChange={(e) => (add(e.target.files), (e.target.value = ''))} />
  if (only)
    return (
      <>
        <Ready
          only={only}
          id={id}
          over={over}
          files={files}
          onFiles={(l) => (setWarn(''), onFiles(l))}
          add={add}
          onMore={() => more.current.click()}
          list={pasting ? written : list}
          has={has}
          several={several}
          pasting={pasting}
          paste={
            <button type="button" className="link start-link" onClick={() => onPasting(true)}>
              Paste text instead
            </button>
          }
          about={kindOfFile}
          starting={starting}
          onStart={() => onChoose(only, several)}
          problem={warn || error}
          {...page}
        />
        {adder}
      </>
    )
  return (
    <section
      className="start"
      data-over={over || undefined}
      aria-labelledby={`${id}-h`}
    >
      <h1 id={`${id}-h`}>{!has ? 'Drop a file, or pick a job first' : several ? `What should these ${files.length} files become?` : 'What should it become?'}</h1>
      <div className="start-in">
        <div className="start-give">
          {pasting ? (
            written
          ) : has ? (
            list
          ) : (
            <div className="start-drop">
              <DropZone
                exts={exts}
                onFiles={add}
                row
                title="Drop a report, a table or a letter"
                hint="Word, PDF, Excel, a scan or a photo. One file or several."
              />
              <button type="button" className="btn ghost start-link" onClick={() => onPasting(true)}>
                Paste text instead
              </button>
            </div>
          )}
        </div>
        <Say files={files} text={text} pasting={pasting} ready={ready} busy={starting} onOpenSettings={onOpenSettings} onRun={onRun} />
      </div>
      {adder}
      <input
        ref={second}
        className="vh"
        type="file"
        tabIndex={-1}
        aria-hidden="true"
        accept={CONVERT_EXTS.join(',')}
        onChange={(e) => {
          const other = e.target.files[0]
          e.target.value = ''
          if (!other) return
          if (isAllowed(other, CONVERT_EXTS)) onChoose('compare', false, other)
          else setWarn('Klade cannot read this kind of file.')
        }}
      />
      <div className="jobs">
        {GROUPS.map((g) => (
          <section key={g.name} data-tone={g.tone} aria-label={g.name}>
            <h2>{g.name}</h2>
            <ul>{g.jobs.map(door)}</ul>
          </section>
        ))}
      </div>
      {tip && !over && !starting && <JobCard {...tip} {...cardOf(tip.id)} cardId={`${id}-tip`} />}
      {(warn || error) && (
        <p className="notice" data-tone="error" role="alert">
          <Alert width={16} height={16} />
          <span>{warn || error}</span>
        </p>
      )}
    </section>
  )
}
