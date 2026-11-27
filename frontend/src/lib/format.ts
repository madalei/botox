const percent = new Intl.NumberFormat('fr-FR', { maximumFractionDigits: 1, minimumFractionDigits: 1, signDisplay: 'exceptZero' })

/** +12,3 % */
export function formatPct(value: number): string {
  return `${percent.format(value)} %`
}

/** 27/11/2026 14:05 */
export function formatDateTime(iso: string): string {
  return new Date(iso).toLocaleString('fr-FR', { dateStyle: 'short', timeStyle: 'short' })
}
