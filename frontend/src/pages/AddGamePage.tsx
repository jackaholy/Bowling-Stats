import { useEffect, useState } from 'react'
import { api, type Game, type GameDetail, type GameKind, type Mark } from '../api'
import FrameGrid from '../components/FrameGrid'
import { filledMarks, rollsToSlots, slotsToRolls, validScore } from '../frames'
import { gameHref } from '../routes'

/** Enter a game by hand: every roll (a full game), or just the final score. Skipped photos are
 * listed here; each opens its game page to pick the right row, fix it, or keep its score. */
export default function AddGamePage({ onGamesChanged }: { onGamesChanged: () => void }) {
  const [skipped, setSkipped] = useState<Game[]>([])
  const [kind, setKind] = useState<GameKind>('full')
  const [slots, setSlots] = useState(rollsToSlots(null))
  const [marks, setMarks] = useState<Mark[]>([])
  const [score, setScore] = useState('')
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
      const game =
        kind === 'full'
          ? await api.addManual(playedOn, slotsToRolls(slots), filledMarks(slots, marks))
          : await api.addScoreOnly(playedOn, Number(score))
      setAdded(game)
      setSlots(rollsToSlots(null))
      setMarks([])
      setScore('')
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
        <div className="segmented" role="radiogroup" aria-label="What to enter">
          <button role="radio" aria-checked={kind === 'full'} onClick={() => setKind('full')}>
            Full game
          </button>
          <button role="radio" aria-checked={kind === 'score_only'} onClick={() => setKind('score_only')}>
            Score only
          </button>
        </div>
        <p className="secondary" style={{ margin: 0 }}>
          {kind === 'full'
            ? 'Type X for a strike, / for a spare, - for a miss, or the number of pins; F marks a foul and S a split (the ? lists every key). You get every stat: score, strikes, spares and open frames.'
            : 'Just the final score. It counts towards your average, high, low and trend, but not your strike, spare or open-frame stats.'}{' '}
          Hand-entered games count right away.
        </p>
        <label className="row">
          Date played
          <input type="date" value={playedOn} onChange={(e) => setPlayedOn(e.target.value)} />
        </label>
        {kind === 'full' ? (
          <FrameGrid
            slots={slots}
            marks={marks}
            onRollsChange={(nextSlots, nextMarks) => {
              setSlots(nextSlots)
              setMarks(nextMarks)
            }}
            scores={null}
            hideScores
          />
        ) : (
          <label className="row">
            Final score
            <input
              type="number"
              className="score-input"
              min={0}
              max={300}
              inputMode="numeric"
              value={score}
              onChange={(e) => setScore(e.target.value)}
            />
          </label>
        )}
        <div className="row">
          <button
            className="primary"
            disabled={busy || playedOn === '' || (kind === 'score_only' && !validScore(score))}
            onClick={add}
          >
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
            Open one to pick your row and fix its rolls, or keep just its final score.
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
