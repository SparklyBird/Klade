// Looks at the page as it stands and returns everything that is wrong with it, as a list of sentences. Used by walk.py.
;(opts) => {
  const out = []
  const say = (what, el, more = '') => {
    const name = el ? `${el.tagName.toLowerCase()}${el.className && typeof el.className === 'string' ? `.${el.className.trim().split(/\s+/).join('.')}` : ''}` : ''
    const text = el ? (el.innerText || el.getAttribute('aria-label') || el.value || '').trim().replace(/\s+/g, ' ').slice(0, 50) : ''
    out.push(`${what} | ${name} | ${text} | ${more}`)
  }
  const root = document.documentElement
  const W = root.clientWidth
  const H = root.clientHeight
  const modal = document.querySelector('dialog[open], [aria-modal="true"]')
  const all = [...(modal || document.body).querySelectorAll('*')]
  const style = new Map()
  const css = (el) => style.get(el) || (style.set(el, getComputedStyle(el)), style.get(el))
  const seen = (el) => {
    const r = el.getBoundingClientRect()
    if (r.width < 1 || r.height < 1) return false
    if (el.closest('.vh, [aria-hidden="true"]')) return false
    return el.checkVisibility ? el.checkVisibility({ opacityProperty: true, visibilityProperty: true }) : true
  }
  const visible = all.filter(seen)

  // 1. the page must not be wider than the window
  if (root.scrollWidth > W + 1) {
    const wide = visible.filter((el) => el.getBoundingClientRect().right > W + 1 && !clipped(el))
    say('page wider than the window', wide.sort((a, b) => b.getBoundingClientRect().right - a.getBoundingClientRect().right)[0], `${root.scrollWidth} > ${W}`)
  }

  function scrolls(el, way) {
    return /auto|scroll|hidden|clip/.test(css(el)[way === 'x' ? 'overflowX' : 'overflowY'])
  }
  function clipped(el) {
    for (let p = el.parentElement; p && p !== document.body; p = p.parentElement) if (scrolls(p, 'x')) return true
    return false
  }

  // 2. small windows, menus and dialogs hold what is in them, and stand inside the window
  for (const box of visible.filter((el) => el.matches('.pop-body, dialog[open], .search > div, .chat, .slim, .slim-part, .jobs section, .look-panel, .start-file, .sheet, .drop, .notice, .btn, .seg, .engine, .check-list li, .helper-table'))) {
    const b = box.getBoundingClientRect()
    if (box.matches('.pop-body, dialog[open], .search > div') && (b.left < -1 || b.right > W + 1)) say('menu outside of the window', box, `${Math.round(b.left)}..${Math.round(b.right)} of ${W}`)
    if (scrolls(box, 'x')) continue
    for (const el of box.querySelectorAll('*')) {
      if (!seen(el) || css(el).position === 'fixed' || el.closest('svg') && el.tagName !== 'svg' || el.closest('.pop-body') && !box.closest('.pop-body')) continue
      const r = el.getBoundingClientRect()
      if (r.right > b.right + 2 || r.left < b.left - 2) {
        let inside = false
        for (let p = el.parentElement; p && p !== box; p = p.parentElement) inside = inside || scrolls(p, 'x')
        if (!inside && css(el).position !== 'absolute') {
          say('sticks out of its box', el, `${box.className} by ${Math.round(Math.max(r.right - b.right, b.left - r.left))}`)
          break
        }
      }
    }
  }

  // 3. words that are cut off without a sign that there are more
  for (const el of visible) {
    if (el.children.length && ![...el.childNodes].some((n) => n.nodeType === 3 && n.data.trim())) continue
    const s = css(el)
    if (el.matches('input, textarea, select, option, svg *, svg, img')) continue
    if (el.scrollWidth > el.clientWidth + 2 && el.clientWidth > 0 && /hidden|clip/.test(s.overflowX) && s.textOverflow !== 'ellipsis') say('words cut off', el, `${el.scrollWidth} > ${el.clientWidth}`)
    if (el.scrollHeight > el.clientHeight + 4 && el.clientHeight > 0 && /hidden|clip/.test(s.overflowY) && !s.webkitLineClamp && s.textOverflow !== 'ellipsis') say('lines cut off', el, `${el.scrollHeight} > ${el.clientHeight}`)
    if (/undefined|\[object|\bNaN\b|\bnull\b|Infinity/.test([...el.childNodes].filter((n) => n.nodeType === 3).map((n) => n.data).join(''))) say('strange words', el)
  }
  // a select shows its choice
  for (const el of visible.filter((x) => x.tagName === 'SELECT' && x.selectedOptions[0])) {
    const c = document.createElement('canvas').getContext('2d')
    const s = css(el)
    c.font = `${s.fontWeight} ${s.fontSize} ${s.fontFamily}`
    const need = c.measureText(el.selectedOptions[0].textContent.trim()).width
    const room = el.clientWidth - parseFloat(s.paddingLeft) - parseFloat(s.paddingRight) - 14
    if (need > room + 14 && room < 220) say('choice cut off', el, `${Math.round(need)} > ${Math.round(room)}`)
  }

  // 4. everything that can be clicked can be reached and has a name
  const things = visible.filter((el) => el.matches('button, a[href], input:not([type=hidden]), select, textarea, summary, [role=button], [role=option]') && !el.closest('[inert]'))
  const ids = new Map()
  for (const el of document.querySelectorAll('[id]')) ids.set(el.id, (ids.get(el.id) || 0) + 1)
  for (const [id, n] of ids) if (n > 1) out.push(`the same id ${n} times | ${id} | | `)
  for (const el of things) {
    const label = el.getAttribute('aria-label') || el.innerText || el.title || el.placeholder || (el.labels && el.labels.length && [...el.labels].map((l) => l.innerText).join(' ')) || (el.getAttribute('aria-labelledby') && 'x')
    if (!label || !String(label).trim()) say('no name for a reader', el, el.outerHTML.slice(0, 80))
    if (el.disabled || opts.quick || el.matches('.check-mark, .stamp-handle')) continue // marks lie where the mistakes are, the list has them too
    const r = el.getBoundingClientRect()
    const x = r.left + r.width / 2
    const y = r.top + r.height / 2
    if (x < 0 || y < 0 || x >= W || y >= H) continue
    let hidden = false // scrolled out of its list
    for (let p = el.parentElement; p && p !== document.body; p = p.parentElement) {
      if (!scrolls(p, 'y') && !scrolls(p, 'x')) continue
      const b = p.getBoundingClientRect()
      if (x < b.left || x > b.right || y < b.top || y > b.bottom) hidden = true
    }
    const hit = document.elementFromPoint(x, y)
    if (hit && ['.pop-body', '.stage', '.present', '.app[data-chat] .chat'].some((x) => hit.closest(x) && !el.closest(x))) continue // these lie over the page on purpose
    const over = hit && hit.closest('th')
    if (over && getComputedStyle(over).position === 'sticky') continue // a column that stays while the table is moved below it
    if (el.matches('.spot') && hit && hit.closest('.swap')) continue
    if (!hidden && hit && hit !== el && !el.contains(hit) && !hit.contains(el) && !(el.labels && [...el.labels].some((l) => l.contains(hit)))) say('covered by something else', el, `${hit.tagName.toLowerCase()}.${typeof hit.className === 'string' ? hit.className : ''}`)
    if (Math.min(r.width, r.height) < 14 && !el.matches('input[type=radio], input[type=checkbox], .link, summary, a')) say('very small to click', el, `${Math.round(r.width)}x${Math.round(r.height)}`)
  }

  // 5. words can be read on what is behind them
  const paint = document.createElement('canvas').getContext('2d', { willReadFrequently: true })
  const colors = new Map()
  const rgba = (text) => {
    if (!colors.has(text)) {
      paint.clearRect(0, 0, 1, 1)
      paint.fillStyle = '#000'
      paint.fillStyle = text
      paint.fillRect(0, 0, 1, 1)
      const d = paint.getImageData(0, 0, 1, 1).data
      colors.set(text, [d[0], d[1], d[2], d[3] / 255])
    }
    return colors.get(text)
  }
  const over = (a, b) => [0, 1, 2].map((i) => a[i] * a[3] + b[i] * (1 - a[3])).concat(1)
  const light = ([r, g, b]) => [r, g, b].map((v) => ((v /= 255) <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4)).reduce((s, v, i) => s + v * [0.2126, 0.7152, 0.0722][i], 0)
  for (const el of visible) {
    if (![...el.childNodes].some((n) => n.nodeType === 3 && /[\p{L}\d]/u.test(n.data))) continue
    if (el.closest('svg, [disabled], [inert], [data-own-colors], .page-sheet, .book') || el.closest('button:disabled, fieldset:disabled')) continue
    const layers = []
    let picture = false
    let faint = 1
    for (let p = el; p; p = p.parentElement) {
      const s = css(p)
      faint *= Number(s.opacity)
      if (s.backgroundImage !== 'none') picture = true
      if (p.matches('dialog[open]') && rgba(s.backgroundColor)[3] < 0.5) layers.push([...rgba(getComputedStyle(p, '::backdrop').backgroundColor).slice(0, 3), 1])
      const c = rgba(s.backgroundColor)
      if (c[3] > 0) layers.push(c)
      if (c[3] === 1 || p.matches('dialog[open]')) break
    }
    if (picture || faint < 0.99) continue
    let back = [255, 255, 255, 1]
    for (const c of layers.reverse()) back = over(c, back)
    const s = css(el)
    const front = over(rgba(s.color), back)
    const [a, b] = [light(front), light(back)].sort((x, y) => y - x)
    const ratio = (a + 0.05) / (b + 0.05)
    const size = parseFloat(s.fontSize)
    const need = size >= 24 || (size >= 18.6 && Number(s.fontWeight) >= 700) ? 3 : 4.5
    if (ratio < need - 0.05) say('hard to read', el, `${ratio.toFixed(1)}:1`)
  }
  return [...new Set(out)]
}
