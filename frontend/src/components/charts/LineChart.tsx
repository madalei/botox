import { useEffect, useMemo, useRef, useState } from 'react'

export type LineSeries = {
  label: string
  values: number[]
  color: string // CSS color, e.g. 'var(--series-1)'
}

type Props = {
  dates: string[] // YYYY-MM-DD, same length as each series
  series: LineSeries[]
  format: (value: number) => string
  height?: number
  baseline?: number // horizontal reference line, e.g. 0 %
  ariaLabel: string
}

const MARGIN = { top: 12, right: 72, bottom: 28, left: 56 }
const LABEL_GAP = 14 // minimum vertical distance between end-of-line labels

/** Nice round ticks covering [min, max]. */
function niceTicks(min: number, max: number, count = 5): number[] {
  if (min === max) return [min]
  const rawStep = (max - min) / count
  const magnitude = 10 ** Math.floor(Math.log10(rawStep))
  const step = [1, 2, 2.5, 5, 10].map((m) => m * magnitude).find((s) => s >= rawStep) ?? rawStep
  const ticks = []
  for (let tick = Math.ceil(min / step) * step; tick <= max + step * 1e-9; tick += step) ticks.push(tick)
  return ticks
}

function useWidth<T extends HTMLElement>() {
  const ref = useRef<T>(null)
  const [width, setWidth] = useState(0)
  useEffect(() => {
    if (!ref.current) return
    const observer = new ResizeObserver(([entry]) => setWidth(entry.contentRect.width))
    observer.observe(ref.current)
    return () => observer.disconnect()
  }, [])
  return { ref, width }
}

/**
 * Courbes sur un même axe, avec réticule + info-bulle au survol (toutes les séries à la date pointée),
 * légende, et étiquette en bout de chaque ligne.
 */
export function LineChart({ dates, series, format, height = 260, baseline, ariaLabel }: Props) {
  const { ref, width } = useWidth<HTMLDivElement>()
  const [hover, setHover] = useState<number | null>(null)

  const plotWidth = Math.max(width - MARGIN.left - MARGIN.right, 0)
  const plotHeight = height - MARGIN.top - MARGIN.bottom

  const { yTicks, x, y } = useMemo(() => {
    const all = series.flatMap((s) => s.values).concat(baseline ?? [])
    const ticks = niceTicks(Math.min(...all), Math.max(...all))
    const low = Math.min(ticks[0], ...all)
    const high = Math.max(ticks[ticks.length - 1], ...all)
    return {
      yTicks: ticks,
      x: (index: number) => (dates.length > 1 ? (index / (dates.length - 1)) * plotWidth : 0),
      y: (value: number) => plotHeight - ((value - low) / (high - low || 1)) * plotHeight,
    }
  }, [series, baseline, dates.length, plotWidth, plotHeight])

  // One x tick per year, on the first point of each year
  const yearTicks = dates
    .map((date, index) => ({ year: date.slice(0, 4), index }))
    .filter((tick, i, all) => i === 0 || tick.year !== all[i - 1].year)

  // End-of-line labels, pushed apart when they would overlap
  const endLabels = series
    .map((s) => ({ label: s.label, color: s.color, value: s.values[s.values.length - 1], y: y(s.values[s.values.length - 1]) }))
    .sort((a, b) => a.y - b.y)
  endLabels.forEach((label, i) => {
    if (i > 0 && label.y - endLabels[i - 1].y < LABEL_GAP) label.y = endLabels[i - 1].y + LABEL_GAP
  })

  function onPointerMove(event: React.PointerEvent<SVGRectElement>) {
    const bounds = event.currentTarget.getBoundingClientRect()
    const ratio = (event.clientX - bounds.left) / bounds.width
    setHover(Math.round(Math.min(Math.max(ratio, 0), 1) * (dates.length - 1)))
  }

  const path = (values: number[]) => values.map((v, i) => `${i ? 'L' : 'M'}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join('')

  return (
    <div className="space-y-2">
      <ul className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground" aria-label="Légende">
        {series.map((s) => (
          <li key={s.label} className="flex items-center gap-1.5">
            <span className="inline-block h-0.5 w-4 rounded-full" style={{ background: s.color }} />
            {s.label}
          </li>
        ))}
      </ul>
      <div ref={ref} className="relative w-full">
        {width > 0 && (
          <svg width={width} height={height} role="img" aria-label={ariaLabel} className="overflow-visible">
            <g transform={`translate(${MARGIN.left},${MARGIN.top})`}>
              {yTicks.map((tick) => (
                <g key={tick}>
                  <line x1={0} x2={plotWidth} y1={y(tick)} y2={y(tick)} className="stroke-border" strokeWidth={1} />
                  <text x={-8} y={y(tick)} dy="0.32em" textAnchor="end" className="fill-muted-foreground text-[11px] tabular-nums">
                    {format(tick)}
                  </text>
                </g>
              ))}
              {baseline !== undefined && (
                <line x1={0} x2={plotWidth} y1={y(baseline)} y2={y(baseline)} className="stroke-muted-foreground" strokeWidth={1} />
              )}
              {yearTicks.map((tick) => (
                <text key={tick.year} x={x(tick.index)} y={plotHeight + 18} textAnchor="middle" className="fill-muted-foreground text-[11px]">
                  {tick.year}
                </text>
              ))}
              {series.map((s) => (
                <path key={s.label} d={path(s.values)} fill="none" stroke={s.color} strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />
              ))}
              {endLabels.map((label) => (
                <text key={label.label} x={plotWidth + 6} y={label.y} dy="0.32em" className="fill-foreground text-[11px] font-medium tabular-nums">
                  {format(label.value)}
                </text>
              ))}
              {hover !== null && (
                <g>
                  <line x1={x(hover)} x2={x(hover)} y1={0} y2={plotHeight} className="stroke-muted-foreground" strokeWidth={1} />
                  {series.map((s) => (
                    <circle key={s.label} cx={x(hover)} cy={y(s.values[hover])} r={4} fill={s.color} className="stroke-background" strokeWidth={2} />
                  ))}
                </g>
              )}
              <rect
                width={plotWidth}
                height={plotHeight}
                fill="transparent"
                onPointerMove={onPointerMove}
                onPointerLeave={() => setHover(null)}
              />
            </g>
          </svg>
        )}
        {hover !== null && (
          <div
            className="pointer-events-none absolute top-2 z-10 min-w-48 rounded-md border bg-popover px-3 py-2 text-xs shadow-md"
            style={
              x(hover) > plotWidth / 2
                ? { right: width - MARGIN.left - x(hover) + 12 }
                : { left: MARGIN.left + x(hover) + 12 }
            }
          >
            <p className="mb-1 text-muted-foreground">{new Date(dates[hover]).toLocaleDateString('fr-FR', { dateStyle: 'medium' })}</p>
            {series.map((s) => (
              <p key={s.label} className="flex items-center gap-2">
                <span className="inline-block h-0.5 w-3 rounded-full" style={{ background: s.color }} />
                <span className="font-semibold tabular-nums">{format(s.values[hover])}</span>
                <span className="text-muted-foreground">{s.label}</span>
              </p>
            ))}
          </div>
        )}
      </div>
    </div>
  )
}
