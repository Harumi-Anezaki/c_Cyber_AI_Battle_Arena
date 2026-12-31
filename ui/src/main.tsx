import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { App } from './App'
import './styles/tokens.css'
import './styles/stage.css'
import './styles/hud.css'
import './styles/scenes.css'
import './styles/records.css'
import './styles/narrow.css'

createRoot(document.getElementById('root')!).render(<StrictMode><App /></StrictMode>)
