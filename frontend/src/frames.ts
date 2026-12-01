// Converting between the backend's rolls and the editable scoreboard boxes.
// Only notation lives here; scoring stays on the backend (backend/app/scoring.py).

import type { Mark, Rolls } from './api'

export const FRAMES = 10
export type Slots = string[][] // 10 frames; 2 boxes each, 3 in frame 10; "" = blank

/** Normalize one typed character to notation, or return null to reject it. */
export function cleanMark(typed: string): string | null {
  const c = typed.trim()
  if (c === '') return ''
  if (c === 'x' || c === 'X') return 'X'
  if (c === '/') return '/'
  if (['-', '0', 'g', 'G', '.', '·'].includes(c)) return '-'
  if (/^[1-9]$/.test(c)) return c
  return null
}

export function rollsToSlots(rolls: Rolls | null): Slots {
  return Array.from({ length: FRAMES }, (_, i) => {
    const frame = rolls?.[i] ?? []
    const size = i === FRAMES - 1 ? 3 : 2
    return Array.from({ length: size }, (_, b) => frame[b] ?? '')
  })
}

/** Blank boxes become null (unreadable). A strike in frames 1-9 has no second ball, and
 * frame 10 gets its third ball only when earned. */
export function slotsToRolls(slots: Slots): Rolls {
  const roll = (s: string) => (s === '' ? null : s)
  return slots.map((boxes, i) => {
    if (i < FRAMES - 1) {
      return boxes[0] === 'X' ? ['X'] : [roll(boxes[0]), roll(boxes[1])]
    }
    const earned = boxes[0] === 'X' || boxes[1] === 'X' || boxes[1] === '/'
    const balls = earned ? boxes : boxes.slice(0, 2)
    return balls.map(roll)
  })
}

export function isBlank(slots: Slots): boolean {
  return slots.every((boxes) => boxes.every((b) => b === ''))
}

/** A final score as typed: a whole number from 0 to 300. */
export const validScore = (text: string) => /^\d{1,3}$/.test(text) && Number(text) <= 300

/** Whether a box is part of the game: not the empty second box of a strike in frames 1-9, and
 * frame 10's third box only when earned (matches `slotsToRolls`). */
function inPlay(slots: Slots, frame: number, ball: number): boolean {
  const boxes = slots[frame]
  if (frame < FRAMES - 1) return ball === 0 || boxes[0] !== 'X'
  return ball < 2 || boxes[0] === 'X' || boxes[1] === 'X' || boxes[1] === '/'
}

/** A ball thrown at all ten pins: a frame's first ball, or in frame 10 one after a strike or spare. */
function atFullRack(slots: Slots, frame: number, ball: number): boolean {
  if (ball === 0) return true
  if (frame < FRAMES - 1) return false
  const previous = slots[frame][ball - 1]
  return previous === 'X' || (ball === 2 && previous === '/')
}

/** Whether a foul or split can go on this box (the backend checks the same in board.py):
 * a foul scores as a miss; a split is a ball at a full rack that knocked down 1 to 8 pins.
 * A split may also wait on an empty box, for S pressed before the pins are typed. */
export function markFits(slots: Slots, mark: Mark): boolean {
  const value = slots[mark.frame]?.[mark.ball]
  if (value === undefined || !inPlay(slots, mark.frame, mark.ball)) return false
  if (mark.kind === 'foul') return value === '-'
  return atFullRack(slots, mark.frame, mark.ball) && (value === '' || /^[1-8]$/.test(value))
}

/** The marks to save: a split still waiting for its pins isn't sent. */
export const filledMarks = (slots: Slots, marks: Mark[]) =>
  marks.filter((m) => slots[m.frame]?.[m.ball] !== '')

export const fittingMarks = (slots: Slots, marks: Mark[]) => marks.filter((m) => markFits(slots, m))

export const hasMark = (marks: Mark[], frame: number, ball: number, kind: Mark['kind']) =>
  marks.some((m) => m.frame === frame && m.ball === ball && m.kind === kind)

/** Every mark except `kind` on this box. */
export const withoutMark = (marks: Mark[], frame: number, ball: number, kind: Mark['kind']) =>
  marks.filter((m) => !(m.frame === frame && m.ball === ball && m.kind === kind))

/** Marks in board order, so equal sets compare equal. */
export const sortMarks = (marks: Mark[]) =>
  [...marks].sort((a, b) => a.frame - b.frame || a.ball - b.ball || a.kind.localeCompare(b.kind))
