import { cn } from 'cn'
import { API_TARGET, SERVER_API_CONFIGURED, switchApiTarget, type ApiTarget } from '@/lib/api'

const TARGETS: { id: ApiTarget; label: string }[] = [
  { id: 'local', label: 'Local' },
  { id: 'server', label: 'Serveur' },
]

/** Choix du backend : ton ordinateur ou le serveur Hetzner. */
export function ApiTargetSwitch() {
  return (
    <div className="flex rounded-lg border p-0.5 text-xs" role="radiogroup" aria-label="Backend">
      {TARGETS.map(({ id, label }) => {
        const unavailable = id === 'server' && !SERVER_API_CONFIGURED
        return (
          <button
            key={id}
            type="button"
            role="radio"
            aria-checked={API_TARGET === id}
            disabled={unavailable}
            title={unavailable ? 'Ajouter VITE_SERVER_API_URL dans frontend/.env.local (voir le Mémo)' : undefined}
            onClick={() => API_TARGET !== id && switchApiTarget(id)}
            className={cn(
              'rounded-md px-2.5 py-1 disabled:cursor-not-allowed disabled:opacity-50',
              API_TARGET === id ? 'bg-primary text-primary-foreground' : 'text-muted-foreground hover:text-foreground',
            )}
          >
            {label}
          </button>
        )
      })}
    </div>
  )
}
