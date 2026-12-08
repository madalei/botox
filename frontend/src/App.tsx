import { MountainSnow } from 'lucide-react'
import { useState, type CSSProperties } from 'react'
import { NewBotForm } from '@/components/bots/NewBotForm'
import { ApiTargetSwitch } from '@/components/ApiTargetSwitch'
import { Memo } from '@/components/Memo'
import { ServerModeBadge } from '@/components/ServerModeBadge'
import { GuidePage } from '@/pages/GuidePage'
import { RunningBotsPage } from '@/pages/RunningBotsPage'
import { ReportingPage } from '@/pages/ReportingPage'
import { ReportsPage } from '@/pages/ReportsPage'
import { StoredBotsPage } from '@/pages/StoredBotsPage'
import { WalletCard } from '@/components/wallet/WalletCard'

// Chaque onglet a sa couleur (thème « ski années 80 », index.css) : onglet actif, liseré des cartes de la page
const TABS = [
  { id: 'bots', label: 'Bots', color: 'teal' },
  { id: 'reporting', label: 'Reporting', color: 'magenta' },
  { id: 'backtests', label: 'Backtests', color: 'orange' },
  { id: 'guide', label: 'Mémo', color: 'violet' },
] as const
type Tab = (typeof TABS)[number]['id']

// L'onglet est gardé dans l'URL (#reporting) : un rechargement ou un lien partagé rouvre le même onglet.
// #reports est l'ancien nom de l'onglet Backtests, gardé pour les liens existants.
function tabFromHash(): Tab {
  const hash = window.location.hash === '#reports' ? '#backtests' : window.location.hash
  return TABS.find(({ id }) => `#${id}` === hash)?.id ?? 'bots'
}

function App() {
  const [tab, setTabState] = useState<Tab>(tabFromHash)
  const setTab = (id: Tab) => {
    window.location.hash = id
    setTabState(id)
  }

  const color = TABS.find(({ id }) => id === tab)?.color ?? 'teal'

  return (
    <div className="min-h-screen bg-(--ski-snow)">
      <header className="bg-background">
        <div className="mx-auto flex max-w-6xl items-center gap-8 px-6 py-4">
          <h1 className="flex items-center gap-2 text-xl font-bold italic tracking-tight text-(--ski-navy)">
            <MountainSnow className="size-6 not-italic" aria-hidden />
            Botox · Backof
          </h1>
          <nav className="flex gap-1" aria-label="Sections">
            {TABS.map(({ id, label, color }) => (
              <button
                key={id}
                type="button"
                onClick={() => setTab(id)}
                aria-current={tab === id ? 'page' : undefined}
                style={{ '--tab': `var(--ski-${color})`, '--tab-ink': `var(--ski-${color}-ink)` } as CSSProperties}
                className={`flex items-center gap-2 rounded-md px-3 py-1.5 text-sm ${
                  tab === id
                    ? 'bg-(--tab)/12 font-semibold text-(--tab-ink)'
                    : 'text-muted-foreground hover:bg-(--tab)/8 hover:text-(--tab-ink)'
                }`}
              >
                <span className="size-2 rounded-full bg-(--tab)" aria-hidden />
                {label}
              </button>
            ))}
          </nav>
          <div className="ml-auto flex items-center gap-3">
            <ApiTargetSwitch />
            <ServerModeBadge />
          </div>
        </div>
        <div className="ski-stripes" aria-hidden />
      </header>
      <main
        className="mx-auto max-w-6xl p-6 space-y-6"
        style={{ '--section': `var(--ski-${color})`, '--section-ink': `var(--ski-${color}-ink)` } as CSSProperties}
      >
        {tab === 'bots' && (
          <>
            <WalletCard />
            <Memo title="Mémo paper trading">
              Lance un bot par crypto avec le curseur <strong>Paper trading</strong> activé : prix réels, ordres
              simulés. Le bot ne décide qu'une fois par jour, et le backtest ne fait que 3 à 4 achats par an : il peut
              s'écouler des semaines sans trade.{' '}
              <button type="button" className="underline underline-offset-4 hover:text-foreground" onClick={() => setTab('guide')}>
                Voir le mémo complet
              </button>
            </Memo>
            <RunningBotsPage />
            <NewBotForm />
            <StoredBotsPage />
          </>
        )}
        {tab === 'reporting' && <ReportingPage />}
        {tab === 'backtests' && <ReportsPage />}
        {tab === 'guide' && <GuidePage />}
      </main>
    </div>
  )
}

export default App
