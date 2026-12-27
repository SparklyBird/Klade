import React from 'react'
import { createRoot } from 'react-dom/client'
import '@fontsource-variable/bricolage-grotesque/opsz.css'
import '@fontsource-variable/source-serif-4/opsz.css'
import './styles.css'
import './moved.js'
import App from './App.jsx'
import { applyTheme, savedTheme } from './themes.js'

applyTheme(savedTheme())

createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>,
)
