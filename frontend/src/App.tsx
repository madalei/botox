import { useState } from 'react'
import { RunningBotsPage } from '@/pages/RunningBotsPage'
import { OrdersPage } from '@/pages/OrdersPage'
import { ReportsPage } from '@/pages/ReportsPage'

const TABS = [
  { id: 'bots', label: 'Bots' },
  { id: 'reports', label: 'Analyses' },
] as const
type Tab = (typeof TABS)[number]['id']

// L'onglet est gardé dans l'URL (#reports) : un rechargement ou un lien partagé rouvre le même onglet
function tabFromHash(): Tab {
  return TABS.find(({ id }) => `#${id}` === window.location.hash)?.id ?? 'bots'
}

function App() {
  const [tab, setTabState] = useState<Tab>(tabFromHash)
  const setTab = (id: Tab) => {
    window.location.hash = id
    setTabState(id)
  }

  return (
    <div className="min-h-screen bg-muted/40">
      <header className="border-b bg-background">
        <div className="mx-auto flex max-w-6xl items-center gap-8 px-6 py-4">
          <h1 className="text-xl font-semibold">Botox · Backoffice</h1>
          <nav className="flex gap-1" aria-label="Sections">
            {TABS.map(({ id, label }) => (
              <button
                key={id}
                type="button"
                onClick={() => setTab(id)}
                aria-current={tab === id ? 'page' : undefined}
                className={`rounded-md px-3 py-1.5 text-sm ${tab === id ? 'bg-muted font-medium' : 'text-muted-foreground hover:text-foreground'}`}
              >
                {label}
              </button>
            ))}
          </nav>
        </div>
      </header>
      <main className="mx-auto max-w-6xl p-6 space-y-6">
        {tab === 'bots' && (
          <>
            <RunningBotsPage />
            <OrdersPage />
          </>
        )}
        {tab === 'reports' && <ReportsPage />}
      </main>
    </div>
  )
}

export default App
