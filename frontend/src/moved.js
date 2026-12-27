// Klade was called TLDeck before. What the window kept under the old name (theme, language, width of the chat) moves along.
try {
  for (const key of Object.keys(localStorage)) {
    if (!key.startsWith('tldeck.')) continue
    const now = `klade.${key.slice(7)}`
    if (localStorage.getItem(now) === null) localStorage.setItem(now, localStorage.getItem(key))
    localStorage.removeItem(key)
  }
} catch {
  // no storage in this window, then there is nothing to move
}
