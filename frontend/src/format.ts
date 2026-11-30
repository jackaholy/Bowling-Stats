const dateFormat = new Intl.DateTimeFormat(undefined, {
  weekday: 'short',
  year: 'numeric',
  month: 'short',
  day: 'numeric',
})

/** "2024-03-12" -> "Tue, Mar 12, 2024". Built from parts so it stays the local calendar day. */
export function formatDate(playedOn: string | null): string {
  if (!playedOn) return '—'
  const [year, month, day] = playedOn.split('-').map(Number)
  return dateFormat.format(new Date(year, month - 1, day))
}

const dayFormat = new Intl.DateTimeFormat(undefined, { year: 'numeric', month: 'short', day: 'numeric' })

/** A timestamp from the backend ("2026-11-30T16:34:51Z") as the local day: "Nov 30, 2026". */
export function formatDay(timestamp: string): string {
  return dayFormat.format(new Date(timestamp))
}

/** Whole days until a timestamp, rounded up, never below 0: "deleted in 3 days". */
export function daysUntil(timestamp: string): number {
  return Math.max(0, Math.ceil((new Date(timestamp).getTime() - Date.now()) / 86_400_000))
}
