import GameEditor from '../components/GameEditor'

interface Props {
  gameId: number
  /** Name of the page Back returns to. */
  backLabel: string
  onBack: () => void
  onGamesChanged: () => void
}

/** One game on its own page (`#game/12`), opened from the trend chart, the Stats table, or a
 * skipped photo. It is the same GameEditor that Review and All games show beside their lists. */
export default function GamePage({ gameId, backLabel, onBack, onGamesChanged }: Props) {
  return (
    <div className="stack">
      <button className="back" onClick={onBack}>
        ← Back to {backLabel}
      </button>
      <div className="card">
        <GameEditor gameId={gameId} onChanged={onGamesChanged} onDeleted={onBack} />
      </div>
    </div>
  )
}
