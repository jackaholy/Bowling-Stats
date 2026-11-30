import { useEffect, useState } from 'react'
import { api, type Stats } from '../api'
import TrendChart from '../components/TrendChart'
import { gameHref, openGame } from '../routes'

const pct = (rate: number | null) => (rate === null ? '—' : `${(rate * 100).toFixed(1)}%`)

const dateFormat = new Intl.DateTimeFormat(undefined, {
  weekday: 'short',
  year: 'numeric',
  month: 'short',
  day: 'numeric',
})

/** "2024-03-12" -> "Tue, Mar 12, 2024". Built from parts so it stays the local calendar day. */
function formatDate(playedOn: string | null): string {
  if (!playedOn) return '—'
  const [year, month, day] = playedOn.split('-').map(Number)
  return dateFormat.format(new Date(year, month - 1, day))
}

export default function StatsPage() {
  const [stats, setStats] = useState<Stats | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    api.stats().then(setStats, (e: Error) => setError(e.message))
  }, [])

  if (error) return <p className="error">{error}</p>
  if (!stats) return <p className="muted">Loading…</p>
  if (stats.games_played === 0) {
    return <p className="secondary">No verified games yet. Review or add games to see stats.</p>
  }

  return (
    <div className="stack">
      <div className="tiles">
        <div className="card tile hero">
          <div className="label">Average</div>
          <div className="value">{stats.average?.toFixed(1)}</div>
          <div className="sub">over {stats.games_played} games</div>
        </div>
        <div className="card tile">
          <div className="label">High game</div>
          <div className="value">{stats.high}</div>
        </div>
        <div className="card tile">
          <div className="label">Low game</div>
          <div className="value">{stats.low}</div>
        </div>
        <div className="card tile">
          <div className="label">Strike rate</div>
          <div className="value">{pct(stats.strike_rate)}</div>
          <div className="sub">
            {stats.strikes} of {stats.strike_chances} full racks
          </div>
        </div>
        <div className="card tile">
          <div className="label">Spare conversion</div>
          <div className="value">{pct(stats.spare_rate)}</div>
          <div className="sub">
            {stats.spares} of {stats.spare_chances} chances
          </div>
        </div>
        <div className="card tile">
          <div className="label">Open frames</div>
          <div className="value">{pct(stats.open_rate)}</div>
          <div className="sub">
            {stats.open_frames} of {stats.frames} frames
          </div>
        </div>
      </div>

      <div className="card">
        <h2>Scores over time</h2>
        <TrendChart trend={stats.trend} />
        <details className="table-details">
          <summary className="secondary">Show all {stats.trend.length} games as a table</summary>
          <div className="table-wrap tall">
            <table className="data-table games-table">
              <colgroup>
                <col className="col-game" />
                <col className="col-date" />
                <col className="col-num" />
                <col className="col-num" />
              </colgroup>
              <thead>
                <tr>
                  <th scope="col">Game</th>
                  <th scope="col">Date</th>
                  <th scope="col" className="num">Score</th>
                  <th scope="col" className="num">10-game average</th>
                </tr>
              </thead>
              <tbody>
                {stats.trend.map((point, i) => (
                  <tr key={point.game_id} className="clickable" onClick={() => openGame(point.game_id)}>
                    <td className="muted">{i + 1}</td>
                    <td>
                      <a href={gameHref(point.game_id)} onClick={(e) => e.stopPropagation()}>
                        {formatDate(point.played_on)}
                      </a>
                    </td>
                    <td className="num score">{point.total}</td>
                    <td className="num">{point.rolling_average.toFixed(1)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
      </div>
    </div>
  )
}
