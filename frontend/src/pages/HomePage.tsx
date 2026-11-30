import { useEffect, useState } from 'react'
import { api, type Stats } from '../api'
import { formatDate } from '../format'
import { gameHref, openGame } from '../routes'

const RECENT = 5

/** The landing page: headline numbers, anything waiting for review, and recent games.
 * Every number comes from the backend's stats; nothing is computed here. */
export default function HomePage({ reviewCount }: { reviewCount: number | null }) {
  const [stats, setStats] = useState<Stats | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    api.stats().then(setStats, (e: Error) => setError(e.message))
  }, [])

  if (error) return <p className="error">{error}</p>
  if (!stats) return <p className="muted">Loading…</p>

  const review = reviewCount !== null && reviewCount > 0 && (
    <div className="card callout">
      <div>
        <strong>
          {reviewCount} {reviewCount === 1 ? 'game needs' : 'games need'} review
        </strong>
        <div className="secondary">
          They don't count towards your stats until you check them.
        </div>
      </div>
      <a className="button primary" href="#review">
        Review now
      </a>
    </div>
  )

  if (stats.games_played === 0) {
    return (
      <div className="stack home">
        <div className="card welcome">
          <h1>Welcome to Bowling Stats</h1>
          <p className="secondary">
            Upload photos of your scoreboards and Claude reads your row, or enter a game by hand.
            Your stats show up here once a game is verified.
          </p>
          <div className="row">
            <a className="button primary" href="#upload">
              Upload photos
            </a>
            <a className="button" href="#add">
              Add a game by hand
            </a>
          </div>
        </div>
        {review}
      </div>
    )
  }

  const last = stats.trend[stats.trend.length - 1]
  const recent = stats.trend.slice(-RECENT).reverse()

  return (
    <div className="stack home">
      {review}

      <div className="tiles">
        <div className="card tile hero">
          <div className="label">Average</div>
          <div className="value">{stats.average?.toFixed(1)}</div>
          <div className="sub">over {stats.games_played} games</div>
        </div>
        <div className="card tile">
          <div className="label">Last 10 games</div>
          <div className="value">{last.rolling_average.toFixed(1)}</div>
          <div className="sub">average</div>
        </div>
        <div className="card tile">
          <div className="label">High game</div>
          <div className="value">{stats.high}</div>
        </div>
        <div className="card tile">
          <div className="label">Last played</div>
          <div className="value small">{formatDate(last.played_on)}</div>
          <div className="sub">scored {last.total}</div>
        </div>
      </div>

      <div className="home-grid">
        <div className="card">
          <div className="row card-head">
            <h2>Recent games</h2>
            <a href="#games">All games →</a>
          </div>
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th scope="col">Date</th>
                  <th scope="col" className="num">
                    Score
                  </th>
                </tr>
              </thead>
              <tbody>
                {recent.map((point) => (
                  <tr key={point.game_id} className="clickable" onClick={() => openGame(point.game_id)}>
                    <td>
                      <a href={gameHref(point.game_id)} onClick={(e) => e.stopPropagation()}>
                        {formatDate(point.played_on)}
                      </a>
                    </td>
                    <td className="num">
                      <strong>{point.total}</strong>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        <div className="card stack">
          <h2>Shortcuts</h2>
          <a className="action" href="#upload">
            <strong>Upload photos</strong>
            <span className="secondary">Claude reads your row from each scoreboard photo.</span>
          </a>
          <a className="action" href="#add">
            <strong>Add a game by hand</strong>
            <span className="secondary">Type in the rolls from any game.</span>
          </a>
          <a className="action" href="#stats">
            <strong>See all your stats</strong>
            <span className="secondary">Trend, strikes, spares and open frames.</span>
          </a>
        </div>
      </div>
    </div>
  )
}
