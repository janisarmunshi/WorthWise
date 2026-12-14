import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import App from './App'
import { BorrowerPage } from './components/BorrowerPage'
import './index.css'
import './theme.css'

const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <QueryClientProvider client={qc}>
      {/* the borrower's link is public: no sign-in, so it never reaches App's auth logic */}
      {window.location.pathname === '/borrower' ? <BorrowerPage /> : <App />}
    </QueryClientProvider>
  </StrictMode>,
)
