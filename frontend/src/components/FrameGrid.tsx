import { useId, useState } from 'react'
import type { Mark } from '../api'
import { cleanMark, fittingMarks, FRAMES, hasMark, markFits, sortMarks, withoutMark, type Slots } from '../frames'

interface Props {
  slots: Slots
  /** Foul and split marks on the balls. */
  marks?: Mark[]
  /** Called with the new boxes and marks (marks that no longer fit the rolls are dropped).
   * Leave out for a read-only grid. */
  onRollsChange?: (slots: Slots, marks: Mark[]) => void
  /** Running totals computed by the backend from the saved rolls. */
  scores: (number | null)[] | null
  /** True when the rolls were edited since the scores were computed. */
  stale?: boolean
  /** The board's printed running totals plus final total (photo games only). */
  printed?: string[]
  printedTotal?: string
  onPrintedChange?: (printed: string[], printedTotal: string) => void
  missing?: [number, number][]
  /** Hide the computed-score row (hand entry: nothing is computed until the game is saved). */
  hideScores?: boolean
}

/** What was just typed into a box that showed `shown` (the caret may sit before or after it). */
function typedKey(typed: string, shown: string): string {
  if (shown !== '' && typed.length > shown.length) {
    if (typed.startsWith(shown)) return typed.slice(shown.length)
    if (typed.endsWith(shown)) return typed.slice(0, -shown.length)
  }
  return typed
}

const SPLIT_HELP = 'S marks a split only on a ball thrown at a full rack that knocked down 1 to 8 pins.'
const SPLIT_REMOVED = 'Not a split: a split knocks down 1 to 8 pins, so the circle was removed.'

/** The keys a roll box takes, behind a circled "?" (hover, focus or click to show). */
function RollKeysHelp() {
  const [open, setOpen] = useState(false)
  const id = useId()
  return (
    <span className={`help${open ? ' open' : ''}`}>
      <button
        type="button"
        className="help-button"
        aria-label="Keys for entering rolls"
        aria-describedby={id}
        aria-expanded={open}
        onClick={() => setOpen(!open)}
        onBlur={() => setOpen(false)}
        onKeyDown={(e) => e.key === 'Escape' && setOpen(false)}
      >
        ?
      </button>
      <span role="tooltip" id={id} className="help-tip">
        <strong>Typing in a box</strong>
        <dl>
          <dt>X</dt>
          <dd>Strike</dd>
          <dt>/</dt>
          <dd>Spare</dd>
          <dt>- or 0</dt>
          <dd>Miss (gutter)</dd>
          <dt>1–9</dt>
          <dd>Pins knocked down</dd>
          <dt>F</dt>
          <dd>Foul: scores as a miss, shown as F</dd>
          <dt>S</dt>
          <dd>Split: circles the ball, before or after you type its pins (1 to 8 at a full rack). Press S again to remove it.</dd>
          <dt>Delete</dt>
          <dd>Clear the box</dd>
        </dl>
      </span>
    </span>
  )
}

const frameNumbers = Array.from({ length: FRAMES }, (_, i) => i)

/** One scoreboard row. Typing X, /, -, F, or a digit fills a box and moves to the next; S
 * circles the ball as a split, before or after its pins are typed. */
export default function FrameGrid({
  slots,
  marks = [],
  onRollsChange,
  scores,
  stale = false,
  printed,
  printedTotal = '',
  onPrintedChange,
  missing = [],
  hideScores = false,
}: Props) {
  /** Why the last key did nothing, until the next box changes. */
  const [hint, setHint] = useState<string | null>(null)
  const isMissing = (f: number, b: number) => missing.some(([mf, mb]) => mf === f && mb === b)
  const total = scores?.[FRAMES - 1] ?? null

  function toggleSplit(frame: number, ball: number) {
    if (!onRollsChange) return
    if (hasMark(marks, frame, ball, 'split')) {
      onRollsChange(slots, withoutMark(marks, frame, ball, 'split'))
      setHint(null)
      return
    }
    const split: Mark = { frame, ball, kind: 'split' }
    if (!markFits(slots, split)) {
      setHint(SPLIT_HELP)
      return
    }
    onRollsChange(slots, sortMarks([...marks, split]))
    setHint(null)
  }

  function setBox(frame: number, ball: number, typed: string, shown: string, input: HTMLInputElement) {
    if (!onRollsChange) return
    const key = typedKey(typed, shown).slice(-1)
    if (key === 's' || key === 'S') return toggleSplit(frame, ball)
    const foul = key === 'f' || key === 'F'
    const mark = foul ? '-' : cleanMark(key)
    if (mark === null) {
      setHint('Use X, /, -, 1–9, F or S (see the ? for what each does).')
      return
    }
    const next = slots.map((boxes) => [...boxes])
    next[frame][ball] = mark
    if (frame < FRAMES - 1 && ball === 0 && mark === 'X') next[frame][1] = ''
    let nextMarks = withoutMark(marks, frame, ball, 'foul')
    if (foul) nextMarks.push({ frame, ball, kind: 'foul' })
    nextMarks = sortMarks(fittingMarks(next, nextMarks))
    onRollsChange(next, nextMarks)
    // A split pressed before the pins were typed stays only if the pins make it one.
    const splitRemoved = hasMark(marks, frame, ball, 'split') && !hasMark(nextMarks, frame, ball, 'split')
    setHint(splitRemoved ? SPLIT_REMOVED : null)
    if (mark !== '') {
      const boxes = Array.from(
        input.closest('table')?.querySelectorAll<HTMLInputElement>('input.ball') ?? [],
      )
      const after = boxes.slice(boxes.indexOf(input) + 1).find((box) => !box.disabled)
      after?.focus()
      after?.select()
    }
  }

  function setPrinted(index: number, value: string) {
    if (!printed || !onPrintedChange || !/^\d{0,3}$/.test(value)) return
    if (index === FRAMES) {
      onPrintedChange(printed, value)
    } else {
      const next = [...printed]
      next[index] = value
      onPrintedChange(next, printedTotal)
    }
  }

  const printedAt = (i: number) => (i === FRAMES ? printedTotal : (printed?.[i] ?? ''))
  const scoreAt = (i: number) => (i === FRAMES ? total : (scores?.[i] ?? null))
  const mismatch = (i: number) => {
    const board = printedAt(i)
    const computed = scoreAt(i)
    return !stale && board !== '' && computed !== null && Number(board) !== computed
  }

  return (
    <div className="frame-grid-wrap">
      {onRollsChange && (
        <div className="grid-tools">
          <RollKeysHelp />
          <span className="muted small">Special keys</span>
        </div>
      )}
      <div className="scroll-x">
        <table className="frame-grid">
          <thead>
            <tr>
              <th className="rowhead" scope="col">
                Frame
              </th>
              {frameNumbers.map((i) => (
                <th key={i} scope="col">
                  {i + 1}
                </th>
              ))}
              <th scope="col">Total</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <th className="rowhead" scope="row">
                Rolls
              </th>
              {slots.map((boxes, f) => (
                <td key={f}>
                  <div className="balls">
                    {boxes.map((value, b) => {
                      const strikeFrame = f < FRAMES - 1 && b === 1 && boxes[0] === 'X'
                      const foul = hasMark(marks, f, b, 'foul')
                      const split = hasMark(marks, f, b, 'split')
                      const classes = ['ball']
                      if (value === '' && isMissing(f, b)) classes.push('blank-unreadable')
                      if (split) classes.push('split')
                      if (foul) classes.push('foul')
                      const notes = [
                        foul ? 'foul' : '',
                        split ? 'split' : '',
                        value === '' && isMissing(f, b) ? 'unreadable' : '',
                      ].filter(Boolean)
                      return (
                        <input
                          key={b}
                          className={classes.join(' ')}
                          value={foul ? 'F' : value}
                          disabled={!onRollsChange || strikeFrame}
                          aria-label={`Frame ${f + 1} ball ${b + 1}${notes.length ? ` (${notes.join(', ')})` : ''}`}
                          title={notes.join(', ') || undefined}
                          onChange={(e) => setBox(f, b, e.target.value, foul ? 'F' : value, e.target)}
                          onFocus={(e) => e.target.select()}
                        />
                      )
                    })}
                  </div>
                </td>
              ))}
              <td />
            </tr>
            <tr hidden={hideScores}>
              <th className="rowhead" scope="row">
                Score from rolls
              </th>
              {[...frameNumbers, FRAMES].map((i) => {
                const value = scoreAt(i)
                const cls = stale ? 'stale' : mismatch(i) ? 'mismatch' : undefined
                return (
                  <td key={i} className={cls} title={mismatch(i) ? "Doesn't match the board" : undefined}>
                    {stale ? '…' : value === null ? '?' : value}
                    {mismatch(i) && <span aria-label="doesn't match the board"> ≠</span>}
                  </td>
                )
              })}
            </tr>
            {printed && (
              <tr>
                <th className="rowhead" scope="row">
                  Board shows
                </th>
                {[...frameNumbers, FRAMES].map((i) => (
                  <td key={i}>
                    <input
                      className="printed"
                      inputMode="numeric"
                      value={printedAt(i)}
                      disabled={!onPrintedChange}
                      aria-label={i === FRAMES ? 'Final total on the board' : `Board total after frame ${i + 1}`}
                      onChange={(e) => setPrinted(i, e.target.value)}
                    />
                  </td>
                ))}
              </tr>
            )}
          </tbody>
        </table>
      </div>
      {hint && (
        <p className="muted small" role="status">
          {hint}
        </p>
      )}
      {stale && <p className="muted">Save to recompute the scores and re-check against the board.</p>}
    </div>
  )
}
