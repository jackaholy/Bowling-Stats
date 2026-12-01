import { useEffect, useState } from 'react'
import { api, type GameDetail, type GameEdit, type Mark } from '../api'
import { formatDay } from '../format'
import { filledMarks, FRAMES, rollsToSlots, slotsToRolls, sortMarks, validScore, type Slots } from '../frames'
import FrameGrid from './FrameGrid'
import StatusChip from './StatusChip'

interface Props {
  gameId: number
  /** Called with the updated game after every change (including moving it to or from the
   * trash: check `trashed_at`), so lists can refresh. */
  onChanged: (game: GameDetail) => void
  /** Called once a game in the trash is deleted for good. */
  onDeleted: (gameId: number) => void
}

interface Draft {
  slots: Slots
  marks: Mark[] // fouls and splits
  printed: string[]
  printedTotal: string
  playedOn: string
  score: string // score-only games
}

const toText = (n: number | null | undefined) => (n === null || n === undefined ? '' : String(n))
const toNumber = (s: string) => (s === '' ? null : Number(s))

function draftOf(game: GameDetail): Draft {
  return {
    slots: rollsToSlots(game.frames),
    marks: sortMarks(game.marks),
    printed: Array.from({ length: FRAMES }, (_, i) => toText(game.printed_cumulative?.[i])),
    printedTotal: toText(game.printed_total),
    playedOn: game.played_on ?? '',
    score: game.kind === 'score_only' ? toText(game.total) : '',
  }
}

export default function GameEditor({ gameId, onChanged, onDeleted }: Props) {
  const [game, setGame] = useState<GameDetail | null>(null)
  const [draft, setDraft] = useState<Draft | null>(null)
  const [saveAlias, setSaveAlias] = useState(true)
  /** The score typed into "Keep score only", while that form is open. */
  const [keeping, setKeeping] = useState<string | null>(null)
  /** A hand-entered score-only game has no rolls: they're typed in before switching. */
  const [enteringFrames, setEnteringFrames] = useState(false)
  const [busy, setBusy] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let current = true
    setGame(null)
    setError(null)
    api.game(gameId).then(
      (loaded) => {
        if (!current) return
        setGame(loaded)
        setDraft(draftOf(loaded))
      },
      (e: Error) => current && setError(e.message),
    )
    return () => {
      current = false
    }
  }, [gameId])

  if (error && !game) return <p className="error">{error}</p>
  if (!game || !draft) return <p className="muted">Loading…</p>

  const saved = draftOf(game)
  const rollsChanged = JSON.stringify(draft.slots) !== JSON.stringify(saved.slots)
  const marks = filledMarks(draft.slots, draft.marks) // a split waiting for its pins isn't saved
  const marksChanged = JSON.stringify(marks) !== JSON.stringify(saved.marks)
  const dirty = JSON.stringify(draft) !== JSON.stringify(saved)
  const isManual = game.status === 'manual'
  const scoreOnly = game.kind === 'score_only'
  // A game in the trash is read-only until it's restored.
  const trashed = game.trashed_at !== null
  const canRetry = game.photo_id !== null && !scoreOnly && !['verified', 'manual'].includes(game.status)
  // What "Keep score only" starts from: the board's printed final total, if it was read.
  const suggestedScore = toText(game.printed_total ?? game.total)

  async function run(label: string, action: () => Promise<GameDetail | void>) {
    setBusy(label)
    setError(null)
    try {
      const result = await action()
      if (result) {
        setGame(result)
        setDraft(draftOf(result))
        setKeeping(null)
        setEnteringFrames(false)
        onChanged(result)
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(null)
    }
  }

  function save() {
    if (!game || !draft) return
    const edit: GameEdit = {}
    if (draft.playedOn !== saved.playedOn) edit.played_on = draft.playedOn || null
    if (scoreOnly) {
      if (draft.score !== saved.score) edit.score = Number(draft.score)
      void run('save', () => api.editGame(game.id, edit))
      return
    }
    if (rollsChanged) edit.frames = slotsToRolls(draft.slots)
    if (rollsChanged || marksChanged) edit.marks = marks
    if (!isManual && game.frames !== null) {
      if (JSON.stringify(draft.printed) !== JSON.stringify(saved.printed)) {
        edit.printed_cumulative = draft.printed.map(toNumber)
      }
      if (draft.printedTotal !== saved.printedTotal) edit.printed_total = toNumber(draft.printedTotal)
    }
    void run('save', () => api.editGame(game.id, edit))
  }

  return (
    <div className="stack">
      <div className="row" style={{ justifyContent: 'space-between' }}>
        <div className="row">
          <h2 style={{ margin: 0 }}>
            {game.total ?? <span className="secondary">No score yet</span>}
            <span className="secondary" style={{ fontWeight: 400 }}>
              {' '}
              · {game.played_on ?? 'no date'}
              {game.name_on_board ? ` · ${game.name_on_board}` : ''}
            </span>
          </h2>
          <StatusChip status={game.status} />
          {scoreOnly && <span className="chip">Score only</span>}
        </div>
        <span className="muted">{game.photo_name ?? 'Entered by hand'}</span>
      </div>

      {game.review_reasons.length > 0 && game.status !== 'verified' && (
        <ul className="reasons" aria-label="Why this game needs attention">
          {game.review_reasons.map((reason) => (
            <li key={reason}>{reason}</li>
          ))}
        </ul>
      )}
      {trashed && game.deletes_at && (
        <div className="trash-banner">
          <span>
            <strong>In the trash.</strong> It doesn't count towards your stats, and it will be
            deleted for good on {formatDay(game.deletes_at)}.
          </span>
          <span className="row">
            <button
              className="primary"
              disabled={busy !== null}
              onClick={() => run('restore', () => api.restoreGame(game.id))}
            >
              {busy === 'restore' ? 'Restoring…' : 'Restore'}
            </button>
            <button
              className="danger"
              disabled={busy !== null}
              onClick={() => {
                if (window.confirm('Delete this game for good? This can’t be undone.')) {
                  void run('delete', async () => {
                    await api.deleteForever(game.id)
                    onDeleted(game.id)
                  })
                }
              }}
            >
              Delete forever
            </button>
          </span>
        </div>
      )}
      {error && <p className="error">{error}</p>}

      <div className="editor-top">
        {game.photo_id !== null && (
          <a className="photo" href={api.photoUrl(game.photo_id)} target="_blank" rel="noreferrer">
            <img src={api.photoUrl(game.photo_id)} alt={`Scoreboard photo ${game.photo_name ?? ''}`} />
          </a>
        )}
        <div className="stack">
          {game.rows.length > 0 && (
            <div className="card">
              <h3>Rows on the board</h3>
              <table className="board-rows">
                <tbody>
                  {game.rows.map((row) => {
                    const mine = row.name === game.name_on_board && game.frames !== null
                    return (
                      <tr key={row.index} className={mine ? 'mine' : undefined}>
                        <td>{row.name || <span className="muted">(no name)</span>}</td>
                        <td className="secondary">{row.final_total ?? '?'}</td>
                        <td className="muted">{row.matches_alias ? 'your name' : ''}</td>
                        <td style={{ textAlign: 'right' }}>
                          <button
                            disabled={busy !== null || trashed || scoreOnly}
                            title={scoreOnly ? 'Switch to a full game to pick a row' : undefined}
                            onClick={() =>
                              run('pick', () =>
                                api.pickRow(game.id, row.index, saveAlias && !row.matches_alias),
                              )
                            }
                          >
                            {mine ? 'Confirm: this is me' : 'This is me'}
                          </button>
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
              <label className="row" style={{ marginTop: '0.5rem' }}>
                <input
                  type="checkbox"
                  checked={saveAlias}
                  onChange={(e) => setSaveAlias(e.target.checked)}
                />
                Remember a new name as one of mine
              </label>
              {game.notes && <p className="muted">Claude noted: {game.notes}</p>}
            </div>
          )}

          <label className="row">
            Date played
            <input
              type="date"
              disabled={trashed}
              value={draft.playedOn}
              onChange={(e) => setDraft({ ...draft, playedOn: e.target.value })}
            />
          </label>
        </div>
      </div>

      {scoreOnly ? (
        <div className="score-only-box">
          <label className="row">
            Final score
            <input
              type="number"
              className="score-input"
              min={0}
              max={300}
              inputMode="numeric"
              disabled={trashed}
              value={draft.score}
              onChange={(e) => setDraft({ ...draft, score: e.target.value })}
            />
          </label>
          <p className="secondary">
            Score only: it counts towards your average, high, low and trend, but not your
            strike, spare or open-frame stats.
            {game.frames !== null && ' The rolls read from the photo are kept in case you switch back.'}
          </p>
          {!trashed &&
            (enteringFrames ? (
              <>
                <FrameGrid
                  slots={draft.slots}
                  marks={draft.marks}
                  onRollsChange={(slots, marks) => setDraft({ ...draft, slots, marks })}
                  scores={null}
                  hideScores
                />
                <div className="row">
                  <button
                    className="primary"
                    disabled={busy !== null}
                    onClick={() => run('full', () => api.makeFull(game.id, slotsToRolls(draft.slots), filledMarks(draft.slots, draft.marks)))}
                  >
                    {busy === 'full' ? 'Saving…' : 'Save as a full game'}
                  </button>
                  <button disabled={busy !== null} onClick={() => setEnteringFrames(false)}>
                    Cancel
                  </button>
                </div>
              </>
            ) : (
              <button
                disabled={busy !== null}
                onClick={() =>
                  game.frames === null
                    ? setEnteringFrames(true)
                    : void run('full', () => api.makeFull(game.id))
                }
              >
                {busy === 'full' ? 'Switching…' : 'Switch to a full game'}
              </button>
            ))}
        </div>
      ) : game.frames === null && !isManual ? (
        <p className="secondary">Pick your row above to see and fix its rolls.</p>
      ) : (
        <FrameGrid
          slots={draft.slots}
          marks={draft.marks}
          onRollsChange={trashed ? undefined : (slots, marks) => setDraft({ ...draft, slots, marks })}
          scores={game.scores}
          stale={rollsChanged}
          printed={isManual ? undefined : draft.printed}
          printedTotal={draft.printedTotal}
          onPrintedChange={
            trashed ? undefined : (printed, printedTotal) => setDraft({ ...draft, printed, printedTotal })
          }
          missing={game.missing_rolls}
        />
      )}
      {!scoreOnly && game.missing_rolls.length > 0 && (
        <p className="secondary">
          Highlighted boxes couldn't be read from the photo. Fill them in if you know them.
        </p>
      )}

      {keeping !== null && !trashed && (
        <div className="keep-score">
          <label className="row">
            Final score
            <input
              type="number"
              className="score-input"
              min={0}
              max={300}
              inputMode="numeric"
              autoFocus
              value={keeping}
              onChange={(e) => setKeeping(e.target.value)}
            />
          </label>
          <span className="secondary">
            {game.printed_total !== null
              ? `The board shows ${game.printed_total}. `
              : game.photo_id !== null
                ? "The board's final total couldn't be read. "
                : ''}
            The game will count towards your scores only.
          </span>
          <span className="row">
            <button
              className="primary"
              disabled={busy !== null || !validScore(keeping)}
              onClick={() => run('keep', () => api.keepScoreOnly(game.id, Number(keeping)))}
            >
              {busy === 'keep' ? 'Saving…' : 'Keep score only'}
            </button>
            <button disabled={busy !== null} onClick={() => setKeeping(null)}>
              Cancel
            </button>
          </span>
        </div>
      )}

      {!trashed && (
        <div className="row">
          <button
            className="primary"
            disabled={!dirty || busy !== null || (scoreOnly && !validScore(draft.score))}
            onClick={save}
          >
            {busy === 'save' ? 'Saving…' : 'Save and re-check'}
          </button>
          {dirty && (
            <button disabled={busy !== null} onClick={() => setDraft(saved)}>
              Undo changes
            </button>
          )}
          {game.photo_id !== null &&
            (game.status === 'skipped' ? (
              <button disabled={busy !== null} onClick={() => run('unskip', () => api.unskip(game.id))}>
                Unskip
              </button>
            ) : (
              <button disabled={busy !== null} onClick={() => run('skip', () => api.skip(game.id))}>
                Skip this game
              </button>
            ))}
          {!scoreOnly && (
            <button
              disabled={busy !== null || keeping !== null}
              title="Count just the final score, e.g. when some rolls can't be read"
              onClick={() => setKeeping(suggestedScore)}
            >
              Keep score only…
            </button>
          )}
          {canRetry && (
            <button
              disabled={busy !== null}
              title="Calls Claude again; costs about $0.05"
              onClick={() => run('retry', () => api.retry(game.id))}
            >
              {busy === 'retry' ? 'Reading…' : 'Read photo again (~$0.05)'}
            </button>
          )}
          <button
            className="danger push-right"
            disabled={busy !== null}
            title="Hides the game everywhere; restore it from Trash within 30 days"
            onClick={() => run('trash', () => api.trashGame(game.id))}
          >
            {busy === 'trash' ? 'Moving…' : 'Move to trash'}
          </button>
        </div>
      )}
    </div>
  )
}
