import React from 'react'
import ReactDOM from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'
import 'leaflet/dist/leaflet.css'
import './index.css'
import App from './App'
import { AuthProvider } from './auth/AuthProvider'
import { UiModulesProvider } from './lib/uiModules'
import { ErrorBoundary } from './components/ErrorBoundary'

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <BrowserRouter>
      {/* Корневой предохранитель: ошибка рендера не должна давать белый экран */}
      <ErrorBoundary>
        <AuthProvider>
          {/* Feature-flags этапа 5: одна загрузка /api/ui/config на сессию */}
          <UiModulesProvider>
            <App />
          </UiModulesProvider>
        </AuthProvider>
      </ErrorBoundary>
    </BrowserRouter>
  </React.StrictMode>,
)

// Service Worker: кэш оболочки и GET-API, фоновая синхронизация очереди
if ('serviceWorker' in navigator) {
  window.addEventListener('load', () => {
    navigator.serviceWorker
      .register('/sw.js')
      .catch((error) => console.warn('Service Worker не зарегистрирован:', error))
  })
}
