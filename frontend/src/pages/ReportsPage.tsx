import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { WalkForwardReportView } from '@/components/reports/WalkForwardReportView'
import { apiGet } from '@/lib/api'
import { formatDateTime } from '@/lib/format'
import type { Report, ReportSummary } from '@/types/report'

/**
 * Rapports écrits par les backtests (backend/tests/backtests/reports/) :
 * validations walk-forward (tableaux + graphiques) et sorties texte de chaque backtest.
 */
export function ReportsPage() {
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [showText, setShowText] = useState(false)

  const { data: reports, isPending, error } = useQuery({
    queryKey: ['reports'],
    queryFn: () => apiGet<ReportSummary[]>('/reports'),
  })

  const validations = reports?.filter((r) => r.kind === 'walk_forward') ?? []
  const textReports = reports?.filter((r) => r.kind === 'text') ?? []
  // Par défaut : la validation la plus récente
  const currentId = selectedId ?? validations[0]?.id ?? null

  const { data: report, isPending: reportPending, error: reportError } = useQuery({
    queryKey: ['report', currentId],
    queryFn: () => apiGet<Report>(`/reports/${currentId}`),
    enabled: currentId !== null,
  })

  return (
    <div className="grid gap-6 lg:grid-cols-[260px_1fr]">
      <Card className="h-fit">
        <CardHeader>
          <CardTitle>Backtests</CardTitle>
          <CardDescription>Rapports des backtests, du plus récent au plus ancien</CardDescription>
        </CardHeader>
        <CardContent className="space-y-4 text-sm">
          {isPending && <p className="text-muted-foreground">Loading…</p>}
          {error && <p className="text-destructive">Cannot reach the API: {error.message}</p>}
          {reports && reports.length === 0 && (
            <p className="text-muted-foreground">
              Aucun rapport. Lancer un backtest, ex. <code className="text-xs">pytest tests/backtests/coinbase/test_vol_trend_walk_forward.py -s -o addopts=""</code>
            </p>
          )}
          {validations.length > 0 && (
            <ReportList title="Validations hors échantillon" reports={validations} currentId={currentId} onSelect={setSelectedId} />
          )}
          {textReports.length > 0 && (
            <div>
              <button
                type="button"
                className="mb-2 text-xs font-medium text-muted-foreground hover:text-foreground"
                onClick={() => setShowText(!showText)}
                aria-expanded={showText}
              >
                {showText ? '▾' : '▸'} Sorties texte des backtests ({textReports.length})
              </button>
              {showText && <ReportList reports={textReports} currentId={currentId} onSelect={setSelectedId} compact />}
            </div>
          )}
        </CardContent>
      </Card>

      <div className="min-w-0">
        {currentId && reportPending && <p className="text-muted-foreground">Loading…</p>}
        {reportError && <p className="text-destructive">Cannot load the report: {reportError.message}</p>}
        {report?.kind === 'walk_forward' && <WalkForwardReportView report={report} />}
        {report?.kind === 'text' && (
          <Card>
            <CardHeader>
              <CardTitle className="break-all">{report.title}</CardTitle>
            </CardHeader>
            <CardContent>
              <pre className="overflow-x-auto rounded-md bg-muted p-4 font-mono text-xs leading-relaxed">{report.content}</pre>
            </CardContent>
          </Card>
        )}
      </div>
    </div>
  )
}

function ReportList({
  title,
  reports,
  currentId,
  onSelect,
  compact = false,
}: {
  title?: string
  reports: ReportSummary[]
  currentId: string | null
  onSelect: (id: string) => void
  compact?: boolean
}) {
  return (
    <div>
      {title && <p className="mb-2 text-xs font-medium text-muted-foreground">{title}</p>}
      <ul className={compact ? 'max-h-96 space-y-0.5 overflow-y-auto' : 'space-y-1'}>
        {reports.map((r) => (
          <li key={r.id}>
            <button
              type="button"
              onClick={() => onSelect(r.id)}
              aria-current={r.id === currentId}
              className={`w-full rounded-md px-2 py-1.5 text-left hover:bg-muted ${r.id === currentId ? 'bg-muted font-medium' : ''}`}
            >
              <span className={compact ? 'block truncate font-mono text-xs' : 'block'}>{compact ? r.name : r.title}</span>
              <span className="block text-xs text-muted-foreground">{formatDateTime(r.created_at)}</span>
            </button>
          </li>
        ))}
      </ul>
    </div>
  )
}
