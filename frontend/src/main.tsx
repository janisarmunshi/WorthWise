import { StrictMode } from 'react'
import { captureInstallPrompt } from './lib/install'
import { createRoot } from 'react-dom/client'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import App from './App'
import { BorrowerPage } from './components/BorrowerPage'
import '@fontsource-variable/bricolage-grotesque/wght.css'
import '@fontsource-variable/figtree/wght.css'
import '@fontsource/ibm-plex-sans/400.css'
import '@fontsource/ibm-plex-sans/500.css'
import '@fontsource/ibm-plex-sans/600.css'
import '@fontsource/ibm-plex-sans/700.css'
import './index.css'
import './theme.css'

// hold the browser's install offer from the start, before any screen is shown
captureInstallPrompt(window)

const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <QueryClientProvider client={qc}>
      {/* the borrower's link is public: no sign-in, so it never reaches App's auth logic */}
      {window.location.pathname === '/borrower' ? <BorrowerPage /> : <App />}
    </QueryClientProvider>
  </StrictMode>,
)
