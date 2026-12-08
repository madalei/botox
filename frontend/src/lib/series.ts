const day = (date: Date) => date.toISOString().slice(0, 10)

/**
 * Série journalière régulière pour LineChart (axe des x par index) : la dernière valeur connue de chaque jour, reportée
 * sur les jours sans point, du premier point à aujourd'hui. Avec `startValue`, la série démarre la veille du premier
 * point à cette valeur (ex. 0 pour un gain cumulé). Points triés par date.
 */
export function dailySeries(
  points: { at: string; value: number }[],
  startValue?: number,
): { dates: string[]; values: number[] } {
  if (points.length === 0) return { dates: [], values: [] }
  const cursor = new Date(points[0].at)
  if (startValue !== undefined) cursor.setUTCDate(cursor.getUTCDate() - 1)
  const today = day(new Date())
  const dates: string[] = []
  const values: number[] = []
  let index = 0
  let current = startValue ?? points[0].value
  for (; day(cursor) <= today; cursor.setUTCDate(cursor.getUTCDate() + 1)) {
    while (index < points.length && day(new Date(points[index].at)) <= day(cursor)) {
      current = points[index].value
      index += 1
    }
    dates.push(day(cursor))
    values.push(current)
  }
  return { dates, values }
}
