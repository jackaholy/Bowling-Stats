import {
  CartesianGrid,
  ComposedChart,
  Line,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
  type TooltipProps,
} from 'recharts'
import type { TrendPoint } from '../api'
import { openGame } from '../routes'
import { useThemeColors } from '../useThemeColors'

interface Row extends TrendPoint {
  n: number // game number in play order, 1-based
}

/** Emphasis form: the 10-game rolling average is the story (accent line); each game is
 * context (gray dots). One y-axis. Crosshair + tooltip on hover; clicking opens the game the
 * tooltip shows. The table view below carries every value (and link) too. */
export default function TrendChart({ trend }: { trend: TrendPoint[] }) {
  const colors = useThemeColors()
  const rows: Row[] = trend.map((point, i) => ({ ...point, n: i + 1 }))
  const last = rows[rows.length - 1]
  const totals = rows.map((r) => r.total)
  const low = Math.floor((Math.min(...totals) - 5) / 25) * 25
  const high = Math.ceil((Math.max(...totals) + 5) / 25) * 25
  const ticks = Array.from({ length: (high - low) / 25 + 1 }, (_, i) => low + i * 25)
  const anyScoreOnly = rows.some((r) => r.score_only)
  // A full game is a filled dot; a score-only game (no frame details) is a hollow ring.
  const gameDot =
    (radius: number) =>
    ({ cx, cy, payload, index }: { cx?: number; cy?: number; payload?: Row; index?: number }) =>
      cx === undefined || cy === undefined ? (
        <g key={index} />
      ) : payload?.score_only ? (
        <circle key={index} cx={cx} cy={cy} r={radius - 0.5} fill={colors.surface} stroke={colors.deemph} strokeWidth={2} />
      ) : (
        <circle key={index} cx={cx} cy={cy} r={radius} fill={colors.deemph} stroke={colors.surface} strokeWidth={2} />
      )

  return (
    <div>
      <div className="legend" aria-hidden="true">
        <span className="key">
          <svg width="18" height="10">
            <line x1="1" y1="5" x2="17" y2="5" stroke={colors.accent} strokeWidth="2" strokeLinecap="round" />
          </svg>
          10-game average
        </span>
        <span className="key">
          <svg width="12" height="12">
            <circle cx="6" cy="6" r="4" fill={colors.deemph} />
          </svg>
          Game score
        </span>
        {anyScoreOnly && (
          <span className="key">
            <svg width="12" height="12">
              <circle cx="6" cy="6" r="3.5" fill="none" stroke={colors.deemph} strokeWidth="2" />
            </svg>
            Score only
          </span>
        )}
      </div>
      <div className="trend-chart" style={{ width: '100%', height: 340 }}>
        <ResponsiveContainer>
          <ComposedChart
            data={rows}
            margin={{ top: 16, right: 92, bottom: 24, left: 0 }}
            onClick={(state) => {
              const row = state?.activePayload?.[0]?.payload as Row | undefined
              if (row) openGame(row.game_id)
            }}
          >
            <CartesianGrid vertical={false} stroke={colors.grid} strokeWidth={1} />
            <XAxis
              dataKey="n"
              type="number"
              domain={[1, Math.max(rows.length, 2)]}
              tickCount={8}
              allowDecimals={false}
              stroke={colors.axis}
              tick={{ fill: colors.muted, fontSize: 12 }}
              label={{ value: 'Game (in play order)', position: 'insideBottom', offset: -14, fill: colors.muted, fontSize: 12 }}
            />
            <YAxis
              domain={[low, high]}
              ticks={ticks}
              stroke={colors.axis}
              tick={{ fill: colors.muted, fontSize: 12 }}
              width={44}
            />
            <Tooltip
              content={<TrendTooltip />}
              cursor={{ stroke: colors.axis, strokeWidth: 1 }}
              isAnimationActive={false}
            />
            <Line
              dataKey="total"
              name="Game score"
              stroke="none"
              isAnimationActive={false}
              dot={gameDot(4)}
              activeDot={gameDot(6)}
            />
            <Line
              dataKey="rolling_average"
              name="10-game average"
              stroke={colors.accent}
              strokeWidth={2}
              strokeLinecap="round"
              strokeLinejoin="round"
              dot={false}
              activeDot={{ r: 5, fill: colors.accent, stroke: colors.surface, strokeWidth: 2 }}
              isAnimationActive={false}
              label={(props: { x?: number; y?: number; index?: number }) =>
                props.index === rows.length - 1 && props.x !== undefined && props.y !== undefined ? (
                  <text x={props.x + 10} y={props.y + 4} fill={colors.ink} fontSize={12}>
                    avg {last.rolling_average.toFixed(1)}
                  </text>
                ) : (
                  <g />
                )
              }
            />
          </ComposedChart>
        </ResponsiveContainer>
      </div>
    </div>
  )
}

function TrendTooltip({ active, payload }: TooltipProps<number, string>) {
  if (!active || !payload?.length) return null
  const row = payload[0].payload as Row
  return (
    <div className="chart-tooltip">
      <div className="muted">
        Game {row.n} · {row.played_on ?? 'no date'}
      </div>
      <div>
        <span className="val">{row.total}</span>{' '}
        <span className="secondary">{row.score_only ? 'score (score only)' : 'score'}</span>
      </div>
      <div>
        <span className="val">{row.rolling_average.toFixed(1)}</span>{' '}
        <span className="secondary">10-game average</span>
      </div>
      <div className="muted hint">Click to open this game</div>
    </div>
  )
}
