import { useCallback, useEffect, useState } from 'react'
import { api, STATUS_LABEL, type Game } from '../api'
import { daysUntil, formatDate, formatDay } from '../format'
import { gameHref, openGame } from '../routes'

const inDays = (n: number) => (n === 0 ? 'today' : n === 1 ? 'in 1 day' : `in ${n} days`)

/** Games moved to the trash. Each is deleted for good 30 days after it was moved there (the
 * backend does that); until then it can be opened, restored, or deleted now. */
export default function TrashPage({ onGamesChanged }: { onGamesChanged: () => void }) {
  const [games, setGames] = useState<Game[] | null>(null)
  const [busy, setBusy] = useState<number | 'all' | null>(null)
  const [error, setError] = useState<string | null>(null)

  const load = useCallback(() => {
    api.trash().then(setGames, (e: Error) => setError(e.message))
  }, [])
  useEffect(load, [load])

  async function attempt(target: number | 'all', action: () => Promise<unknown>) {
    setBusy(target)
    setError(null)
    try {
      await action()
      onGamesChanged()
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(null)
      load()
    }
  }

  const restore = (game: Game) => attempt(game.id, () => api.restoreGame(game.id))
  const deleteForever = (game: Game) => {
    if (window.confirm('Delete this game for good? This can’t be undone.')) {
      void attempt(game.id, () => api.deleteForever(game.id))
    }
  }
  const emptyTrash = () => {
    if (!games) return
    const n = games.length
    if (window.confirm(`Delete ${n === 1 ? 'this game' : `all ${n} games`} for good? This can’t be undone.`)) {
      void attempt('all', async () => {
        for (const game of games) await api.deleteForever(game.id)
      })
    }
  }

  if (!games) return error ? <p className="error">{error}</p> : <p className="muted">Loading…</p>

  return (
    <div className="card stack">
      <div className="row card-head">
        <div>
          <h1>Trash</h1>
          <p className="secondary" style={{ margin: 0 }}>
            Games here don't count towards your stats. Each is deleted for good, with its photo,
            30 days after it was moved here.
          </p>
        </div>
        {games.length > 0 && (
          <button className="danger" disabled={busy !== null} onClick={emptyTrash}>
            {busy === 'all' ? 'Deleting…' : 'Empty trash'}
          </button>
        )}
      </div>
      {error && <p className="error">{error}</p>}

      {games.length === 0 ? (
        <p className="muted">The trash is empty.</p>
      ) : (
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th scope="col">Game</th>
                <th scope="col" className="num">
                  Score
                </th>
                <th scope="col">Status</th>
                <th scope="col">Deleted for good</th>
                <th scope="col" className="actions">
                  <span className="visually-hidden">Actions</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {games.map((game) => {
                const days = game.deletes_at ? daysUntil(game.deletes_at) : null
                return (
                  <tr key={game.id} className="clickable" onClick={() => openGame(game.id)}>
                    <td>
                      <a href={gameHref(game.id)} onClick={(e) => e.stopPropagation()}>
                        {formatDate(game.played_on)}
                      </a>
                      <div className="muted small">{game.photo_name ?? 'Entered by hand'}</div>
                    </td>
                    <td className="num">
                      <strong>{game.total ?? '—'}</strong>
                    </td>
                    <td className="secondary">{STATUS_LABEL[game.status]}</td>
                    <td>
                      {days !== null && game.deletes_at && (
                        <>
                          <span className={days <= 3 ? 'error' : undefined}>{inDays(days)}</span>
                          <div className="muted small">{formatDay(game.deletes_at)}</div>
                        </>
                      )}
                    </td>
                    <td className="actions" onClick={(e) => e.stopPropagation()}>
                      <span className="row nowrap">
                        <button disabled={busy !== null} onClick={() => void restore(game)}>
                          {busy === game.id ? '…' : 'Restore'}
                        </button>
                        <button className="danger" disabled={busy !== null} onClick={() => deleteForever(game)}>
                          Delete forever
                        </button>
                      </span>
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}
