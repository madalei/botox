import { Lightbulb, TriangleAlert } from 'lucide-react'
import type { ReactNode } from 'react'
import { cn } from 'cn'

/** Encadré d'aide : « mémo » (conseil) ou « attention » (risque, ex. ordres réels). */
export function Memo({ title, children, tone = 'memo', className }: {
  title?: string
  children: ReactNode
  tone?: 'memo' | 'warning'
  className?: string
}) {
  const Icon = tone === 'warning' ? TriangleAlert : Lightbulb
  return (
    <aside
      className={cn(
        'flex gap-3 rounded-lg border px-4 py-3 text-sm',
        tone === 'warning' ? 'border-destructive/30 bg-destructive/5' : 'border-(--ski-yellow)/60 bg-(--ski-yellow)/12',
        className,
      )}
    >
      <Icon className={cn('mt-0.5 size-4 shrink-0', tone === 'warning' ? 'text-destructive' : 'text-(--ski-orange-ink)')} aria-hidden />
      <div className="space-y-1">
        {title && <p className="font-medium">{title}</p>}
        <div className="text-muted-foreground [&_strong]:text-foreground">{children}</div>
      </div>
    </aside>
  )
}
