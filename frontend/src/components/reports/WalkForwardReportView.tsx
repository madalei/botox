import { Badge } from '@/components/ui/badge'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { LineChart, type LineSeries } from '@/components/charts/LineChart'
import { formatDateTime, formatPct } from '@/lib/format'
import type { WalkForwardReport } from '@/types/report'

// Couleur fixe par rôle, dans l'ordre de la palette : sélection, référence, buy & hold
const SERIES_COLORS = ['var(--series-1)', 'var(--series-2)', 'var(--series-3)']
const HOLD = 'Buy & hold'

function seriesOf(curves: Record<string, number[]>, transform: (v: number) => number = (v) => v): LineSeries[] {
  return Object.entries(curves).map(([label, values], i) => ({
    label,
    values: values.map(transform),
    color: SERIES_COLORS[i % SERIES_COLORS.length],
  }))
}

const num = 'text-right tabular-nums'

export function WalkForwardReportView({ report }: { report: WalkForwardReport }) {
  const hold = report.summary.find((row) => row.label === HOLD)
  const beatsHold = (total: number, drawdown: number) => ({
    return: hold ? total > hold.total_pct : false,
    drawdown: hold ? drawdown > hold.max_drawdown_pct : false,
  })
  const fixedBeatingReturn = report.fixed_configs.filter((row) => beatsHold(row.total_pct, row.max_drawdown_pct).return).length
  const fixedBeatingDrawdown = report.fixed_configs.filter((row) => beatsHold(row.total_pct, row.max_drawdown_pct).drawdown).length

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader>
          <CardTitle>{report.title}</CardTitle>
          <CardDescription>{report.description}</CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <p className="text-xs text-muted-foreground">
            Hors échantillon {report.period} · {report.assets.join(', ')} à parts égales · frais{' '}
            {(report.fee_rate * 100).toLocaleString('fr-FR')} % par côté · {report.trades} trades · généré le{' '}
            {formatDateTime(report.created_at)}
          </p>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead></TableHead>
                <TableHead className="text-right">Total</TableHead>
                <TableHead className="text-right">Par an</TableHead>
                <TableHead className="text-right">Pire baisse</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {report.summary.map((row) => (
                <TableRow key={row.label}>
                  <TableCell className="font-medium">{row.label}</TableCell>
                  <TableCell className={num}>{formatPct(row.total_pct)}</TableCell>
                  <TableCell className={num}>{formatPct(row.annual_pct)}</TableCell>
                  <TableCell className={num}>{formatPct(row.max_drawdown_pct)}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Gain cumulé hors échantillon</CardTitle>
          <CardDescription>Années de test mises bout à bout, en % du capital de départ</CardDescription>
        </CardHeader>
        <CardContent>
          <LineChart
            dates={report.curves.dates}
            series={seriesOf(report.curves.equity, (v) => (v - 1) * 100)}
            format={(v) => `${Math.round(v)} %`}
            baseline={0}
            ariaLabel="Gain cumulé de la sélection, de la référence et du buy & hold"
          />
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Baisse depuis le dernier sommet</CardTitle>
          <CardDescription>Plus la courbe descend, plus la perte en cours depuis le plus haut est grande</CardDescription>
        </CardHeader>
        <CardContent>
          <LineChart
            dates={report.curves.dates}
            series={seriesOf(report.curves.drawdown)}
            format={(v) => `${Math.round(v)} %`}
            height={200}
            ariaLabel="Baisse depuis le sommet de la sélection, de la référence et du buy & hold"
          />
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Année par année</CardTitle>
          <CardDescription>
            Config choisie sur les 2 années précédentes, puis testée sur l'année (« meilleure a posteriori » : pour information,
            impossible à connaître à l'avance)
          </CardDescription>
        </CardHeader>
        <CardContent>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Test</TableHead>
                <TableHead>Config choisie</TableHead>
                <TableHead className="text-right">Choisie</TableHead>
                <TableHead className="text-right">Référence</TableHead>
                <TableHead className="text-right">Buy & hold</TableHead>
                <TableHead className="text-right">Trades</TableHead>
                <TableHead>Meilleure a posteriori</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {report.folds.map((fold) => (
                <TableRow key={fold.label}>
                  <TableCell className="whitespace-nowrap">
                    {fold.label}
                    <span className="block text-xs text-muted-foreground">{fold.assets.map((a) => a.replace('-EUR', '')).join(', ')}</span>
                  </TableCell>
                  <TableCell className="whitespace-normal">{fold.chosen}</TableCell>
                  <TableCell className={num}>{formatPct(fold.chosen_pct)}</TableCell>
                  <TableCell className={num}>{formatPct(fold.reference_pct)}</TableCell>
                  <TableCell className={num}>{formatPct(fold.hold_pct)}</TableCell>
                  <TableCell className={num}>{fold.trades}</TableCell>
                  <TableCell className="whitespace-normal text-muted-foreground">{fold.best_in_test}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
          <div className="mt-4 flex flex-wrap gap-x-6 gap-y-1 text-xs text-muted-foreground">
            {report.per_asset.map((row) => (
              <span key={row.asset}>
                <span className="font-medium text-foreground">{row.asset}</span> depuis {row.since} : {formatPct(row.chosen_pct)}{' '}
                (buy & hold {formatPct(row.hold_pct)})
              </span>
            ))}
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Chaque config gardée fixe</CardTitle>
          <CardDescription>
            Sur les mêmes années de test. {fixedBeatingReturn}/{report.fixed_configs.length} battent le buy & hold en rendement,{' '}
            {fixedBeatingDrawdown}/{report.fixed_configs.length} en pire baisse. Si peu de configs le battent, celles qui y arrivent
            ont probablement eu de la chance.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Config</TableHead>
                <TableHead className="text-right">Total</TableHead>
                <TableHead className="text-right">Par an</TableHead>
                <TableHead className="text-right">Pire baisse</TableHead>
                <TableHead>Mieux que le buy & hold</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {report.fixed_configs.map((row) => {
                const beats = beatsHold(row.total_pct, row.max_drawdown_pct)
                return (
                  <TableRow key={row.config} className={row.config === report.reference ? 'bg-muted/60' : undefined}>
                    <TableCell>
                      {row.config}
                      {row.config === report.reference && <span className="ml-2 text-xs text-muted-foreground">(référence)</span>}
                    </TableCell>
                    <TableCell className={num}>{formatPct(row.total_pct)}</TableCell>
                    <TableCell className={num}>{formatPct(row.annual_pct)}</TableCell>
                    <TableCell className={num}>{formatPct(row.max_drawdown_pct)}</TableCell>
                    <TableCell className="space-x-1">
                      {beats.return && <Badge variant="default">rendement</Badge>}
                      {beats.drawdown && <Badge variant="secondary">pire baisse</Badge>}
                    </TableCell>
                  </TableRow>
                )
              })}
              {hold && (
                <TableRow className="font-medium">
                  <TableCell>{HOLD}</TableCell>
                  <TableCell className={num}>{formatPct(hold.total_pct)}</TableCell>
                  <TableCell className={num}>{formatPct(hold.annual_pct)}</TableCell>
                  <TableCell className={num}>{formatPct(hold.max_drawdown_pct)}</TableCell>
                  <TableCell />
                </TableRow>
              )}
            </TableBody>
          </Table>
        </CardContent>
      </Card>
    </div>
  )
}
