import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { Suspense, lazy, useState } from 'react'
import { BrowserRouter, Route, Routes } from 'react-router-dom'
import { AppShell } from './components/AppShell'
import Assistant from './routes/Assistant'
import Incidents from './routes/Incidents'
const Knowledge = lazy(() => import('./routes/Knowledge'))
import Pending from './routes/Pending'
import Triage from './routes/Triage'

// Recharts is the heaviest thing in the bundle and only this route needs it, so
// the four screens an analyst uses all day do not pay for it on first load.
const Results = lazy(() => import('./routes/Results'))

export default function App() {
  const [queryClient] = useState(() => new QueryClient({
    defaultOptions: { queries: { staleTime: 30_000, retry: 1 } },
  }))
  return (
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <Routes>
          <Route element={<AppShell />}>
            <Route index element={<Triage />} />
            <Route path="incidents" element={<Incidents />} />
            <Route path="assistant" element={<Assistant />} />
            <Route path="knowledge" element={<Suspense fallback={<p role="status" className="p-4">Loading Knowledge…</p>}><Knowledge /></Suspense>} />
            <Route
              path="results"
              element={
                <Suspense fallback={
                  <div className="pre-printed h-full px-[16px] py-[13px]">
                    <p role="status" className="text-[13px] text-ink-2">
                      Loading the results sheet…
                    </p>
                  </div>
                }>
                  <Results />
                </Suspense>
              }
            />
            <Route
              path="*"
              element={<Pending
                title="Not found"
                what="No screen lives at that address. The five destinations are in the
                  rail on the left."
              />}
            />
          </Route>
        </Routes>
      </BrowserRouter>
    </QueryClientProvider>
  )
}
