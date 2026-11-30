import { useEffect, useState } from 'react'
import { api, type Game, type GameDetail } from '../api'
import FrameGrid from '../components/FrameGrid'
import { rollsToSlots, slotsToRolls } from '../frames'
import { gameHref } from '../routes'

/** Enter a game by hand. Skipped photos (several of your names on one board) are listed
 * here; each opens its game page to pick the right row, or to copy from. */
export default function AddGamePage({ onGamesChanged }: { onGamesChanged: () => void }) {
  const [skipped, setSkipped] = useState<Game[]>([])
  const [slots, setSlots] = useState(rollsToSlots(null))
  const [playedOn, setPlayedOn] = useState('')
  const [added, setAdded] = useState<GameDetail | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    api.games('skipped').then(setSkipped, (e: Error) => setError(e.message))
  }, [])

  async function add() {
    setBusy(true)
    setError(null)
    try {
      const game = await api.addManual(playedOn, slotsToRolls(slots))
      setAdded(game)
      setSlots(rollsToSlots(null))
      onGamesChanged()
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="stack">
      <div className="card stack">
        <h1>Add a game by hand</h1>
        <p className="secondary" style={{ margin: 0 }}>
          Type X for a strike, / for a spare, - for a miss, or the number of pins. Hand-entered
          games count towards your stats right away.
        </p>
        <label className="row">
          Date played
          <input type="date" value={playedOn} onChange={(e) => setPlayedOn(e.target.value)} />
        </label>
        <FrameGrid slots={slots} onSlotsChange={setSlots} scores={null} hideScores />
        <div className="row">
          <button className="primary" disabled={busy || playedOn === ''} onClick={add}>
            {busy ? 'Adding…' : 'Add game'}
          </button>
          {error && <span className="error">{error}</span>}
          {added && !error && (
            <span className="secondary">
              Added: {added.total} on {added.played_on}.
            </span>
          )}
        </div>
      </div>

      {skipped.length > 0 && (
        <div className="card">
          <h2>Skipped games</h2>
          <p className="secondary" style={{ marginTop: 0 }}>
            Open one to pick your row and fix its rolls, or copy it into the form above.
          </p>
          <div className="thumbs">
            {skipped.map((game) => (
              <a key={game.id} className="thumb-link" href={gameHref(game.id)}>
                {game.photo_id !== null && (
                  <img src={api.photoUrl(game.photo_id)} alt="" />
                )}
                <span className="thumb-caption">
                  <span className="secondary">
                    {game.photo_name} · {game.played_on ?? 'no date'}
                  </span>
                  <span className="muted">{game.review_reasons[0]}</span>
                  <span className="thumb-action">Fix this game →</span>
                </span>
              </a>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}
