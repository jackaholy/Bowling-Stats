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
