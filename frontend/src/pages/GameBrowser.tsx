import { useCallback, useEffect, useState } from 'react'
import { api, STATUS_LABEL, type Game, type GameDetail, type GameStatus } from '../api'
import GameEditor from '../components/GameEditor'
import StatusChip from '../components/StatusChip'

interface Props {
  /** Review mode: only games that need attention, and move on once one is resolved. */
  review: boolean
  onGamesChanged: () => void
}

const REVIEW: GameStatus[] = ['needs_review', 'pending']
const FILTERS: (GameStatus | 'all')[] = ['all', 'verified', 'manual', 'needs_review', 'pending', 'skipped']

type Metric = 'total' | 'strikes' | 'spares' | 'open_frames'
interface Sort {
  label: string
  /** null sorts by play order. */
  metric: Metric | null
  descending: boolean
}

const SORTS = {
  newest: { label: 'Newest first', metric: null, descending: true },
  oldest: { label: 'Oldest first', metric: null, descending: false },
  score_high: { label: 'Highest score', metric: 'total', descending: true },
  score_low: { label: 'Lowest score', metric: 'total', descending: false },
  strikes_most: { label: 'Most strikes', metric: 'strikes', descending: true },
  strikes_fewest: { label: 'Fewest strikes', metric: 'strikes', descending: false },
  spares_most: { label: 'Most spares', metric: 'spares', descending: true },
  spares_fewest: { label: 'Fewest spares', metric: 'spares', descending: false },
  open_fewest: { label: 'Fewest open frames', metric: 'open_frames', descending: false },
  open_most: { label: 'Most open frames', metric: 'open_frames', descending: true },
} satisfies Record<string, Sort>
type SortKey = keyof typeof SORTS

/**
 * Sort games that arrive in play order. Ties keep play order (newest first when descending),
 * and games without the number (total unknown) always go last.
 */
function sortGames(games: Game[], sort: Sort): Game[] {
  const ordered = sort.descending ? [...games].reverse() : [...games]
  const { metric } = sort
  if (metric === null) return ordered
  return ordered.sort((a, b) => {
    const x = a[metric]
    const y = b[metric]
    if (x === null || y === null) return x === y ? 0 : x === null ? 1 : -1
    return sort.descending ? y - x : x - y
  })
}

/** "2024" when the range is exactly that calendar year, "" when open, else "custom". */
function rangePreset(from: string, to: string): string {
  if (!from && !to) return ''
  const year = from.slice(0, 4)
  return from === `${year}-01-01` && to === `${year}-12-31` ? year : 'custom'
}

const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? '' : 's'}`

export default function GameBrowser({ review, onGamesChanged }: Props) {
  const [games, setGames] = useState<Game[] | null>(null)
  const [filter, setFilter] = useState<GameStatus | 'all'>('all')
  const [sortKey, setSortKey] = useState<SortKey>('newest')
  const [from, setFrom] = useState('')
  const [to, setTo] = useState('')
  const [selected, setSelected] = useState<number | null>(null)
  const [error, setError] = useState<string | null>(null)
  /** The game just moved to the trash, so it can be put back with one click. */
  const [trashed, setTrashed] = useState<GameDetail | null>(null)
  const [undoError, setUndoError] = useState<string | null>(null)

  const load = useCallback(() => {
    api.games().then(setGames, (e: Error) => setError(e.message))
  }, [])
  useEffect(load, [load])

  const sort: Sort = SORTS[sortKey]
  // A date range hides games without a date; YYYY-MM-DD strings compare in date order.
  const inRange = (games ?? []).filter(
    (game) =>
      review ||
      ((!from || (game.played_on !== null && game.played_on >= from)) &&
        (!to || (game.played_on !== null && game.played_on <= to))),
  )
  const matching = inRange.filter((game) =>
    review ? REVIEW.includes(game.status) : filter === 'all' || game.status === filter,
  )
  // Review newest first; the full list follows the chosen sort.
  const shown = review ? [...matching].reverse() : sortGames(matching, sort)

  useEffect(() => {
    if (selected === null && shown.length > 0) setSelected(shown[0].id)
  }, [selected, shown])

  /** Select the game after this one in the list (or before it, at the end). */
  function selectNextAfter(gameId: number) {
    const index = shown.findIndex((g) => g.id === gameId)
    const next = shown[index + 1] ?? shown[index - 1]
    setSelected(next && next.id !== gameId ? next.id : null)
  }

  function changed(game: GameDetail) {
    onGamesChanged()
    if (game.trashed_at !== null) {
      setGames((current) => current?.filter((g) => g.id !== game.id) ?? null)
      selectNextAfter(game.id)
      setTrashed(game)
      setUndoError(null)
      return
    }
    setGames((current) => current?.map((g) => (g.id === game.id ? game : g)) ?? null)
    // Resolved: move on to the next game in the queue.
    if (review && !REVIEW.includes(game.status)) selectNextAfter(game.id)
  }

  async function undoTrash() {
    if (!trashed) return
    try {
      const game = await api.restoreGame(trashed.id)
      setTrashed(null)
      onGamesChanged()
      load()
      setSelected(game.id)
    } catch (e) {
      setUndoError(e instanceof Error ? e.message : String(e))
    }
  }

  function deleted(gameId: number) {
    onGamesChanged()
    setGames((current) => current?.filter((g) => g.id !== gameId) ?? null)
    setSelected(null)
  }

  if (error) return <p className="error">{error}</p>
  if (!games) return <p className="muted">Loading…</p>

  const years = [...new Set(games.flatMap((g) => (g.played_on ? [g.played_on.slice(0, 4)] : [])))]
    .sort()
    .reverse()
  const preset = rangePreset(from, to)
  const narrowed = filter !== 'all' || from !== '' || to !== ''

  function choosePreset(value: string) {
    if (value === 'custom') return
    setFrom(value ? `${value}-01-01` : '')
    setTo(value ? `${value}-12-31` : '')
  }

  function clearFilters() {
    setFilter('all')
    setFrom('')
    setTo('')
  }

  return (
    <div className="browser">
      <div className="card" style={{ padding: 0 }}>
        <div className="list-head">
          {review ? (
            <h1>{shown.length} to review</h1>
          ) : (
            <>
              <div className="row list-title">
                <h1>Games</h1>
                <span className="secondary">
                  {narrowed ? `${shown.length} of ${games.length}` : games.length}
                </span>
              </div>
              <div className="list-controls">
                <label>
                  <span className="label">Sort</span>
                  <select value={sortKey} onChange={(e) => setSortKey(e.target.value as SortKey)}>
                    {Object.entries(SORTS).map(([key, s]) => (
                      <option key={key} value={key}>
                        {s.label}
                      </option>
                    ))}
                  </select>
                </label>
                <label>
                  <span className="label">Status</span>
                  <select value={filter} onChange={(e) => setFilter(e.target.value as GameStatus | 'all')}>
                    {FILTERS.map((f) => (
                      <option key={f} value={f}>
                        {f === 'all'
                          ? `All (${inRange.length})`
                          : `${STATUS_LABEL[f]} (${inRange.filter((g) => g.status === f).length})`}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="span-2">
                  <span className="label">Dates</span>
                  <select value={preset} onChange={(e) => choosePreset(e.target.value)}>
                    <option value="">All dates</option>
                    {years.map((year) => (
                      <option key={year} value={year}>
                        {year}
                      </option>
                    ))}
                    {preset === 'custom' && <option value="custom">Custom range</option>}
                  </select>
                </label>
                <label>
                  <span className="label">From</span>
                  <input type="date" value={from} max={to || undefined} onChange={(e) => setFrom(e.target.value)} />
                </label>
                <label>
                  <span className="label">To</span>
                  <input type="date" value={to} min={from || undefined} onChange={(e) => setTo(e.target.value)} />
                </label>
              </div>
              {narrowed && (
                <button className="link" onClick={clearFilters}>
                  Clear filters
                </button>
              )}
            </>
          )}
        </div>
        {trashed && (
          <div className="undo-notice" role="status">
            <span>
              Moved to the trash:{' '}
              <span className="secondary">
                {trashed.total ?? 'no score'} · {trashed.played_on ?? 'no date'}
              </span>
            </span>
            <button className="link" onClick={() => void undoTrash()}>
              Undo
            </button>
            {undoError && <span className="error">{undoError}</span>}
          </div>
        )}
        {shown.length === 0 ? (
          <p className="muted" style={{ padding: '0 0.75rem' }}>
            {review
              ? 'Nothing to review. Every game is verified, entered by hand, or skipped.'
              : narrowed
                ? 'No games match these filters.'
                : 'No games.'}
          </p>
        ) : (
          <ul className="game-list">
            {shown.map((game) => (
              <li key={game.id}>
                <button aria-current={game.id === selected} onClick={() => setSelected(game.id)}>
                  <div className="line1">
                    <span>
                      <strong>{game.total ?? '—'}</strong>{' '}
                      <span className="secondary">{game.played_on ?? 'no date'}</span>
                    </span>
                    <StatusChip status={game.status} />
                  </div>
                  {!review && game.kind === 'score_only' && (
                    <div className="counts">Score only · no strike or spare stats</div>
                  )}
                  {!review && game.strikes !== null && game.spares !== null && game.open_frames !== null && (
                    <div className="counts">
                      <span className={sort.metric === 'strikes' ? 'active' : undefined}>
                        {plural(game.strikes, 'strike')}
                      </span>
                      {' · '}
                      <span className={sort.metric === 'spares' ? 'active' : undefined}>
                        {plural(game.spares, 'spare')}
                      </span>
                      {' · '}
                      <span className={sort.metric === 'open_frames' ? 'active' : undefined}>
                        {game.open_frames} open
                      </span>
                    </div>
                  )}
                  <div className="reason">
                    {game.status === 'verified' || game.status === 'manual'
                      ? (game.name_on_board ?? game.photo_name ?? '')
                      : (game.review_reasons[0] ?? game.photo_name ?? '')}
                  </div>
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
      <div className="card">
        {selected === null ? (
          <p className="muted">Select a game.</p>
        ) : (
          <GameEditor key={selected} gameId={selected} onChanged={changed} onDeleted={deleted} />
        )}
      </div>
    </div>
  )
}
