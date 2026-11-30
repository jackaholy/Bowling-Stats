import { useCallback, useEffect, useState } from 'react'
import { api } from './api'
import AddGamePage from './pages/AddGamePage'
import AliasesPage from './pages/AliasesPage'
import GameBrowser from './pages/GameBrowser'
import GamePage from './pages/GamePage'
import HomePage from './pages/HomePage'
import StatsPage from './pages/StatsPage'
import TrashPage from './pages/TrashPage'
import UploadPage from './pages/UploadPage'

const PAGES = ['home', 'review', 'stats', 'games', 'add', 'upload', 'names', 'trash'] as const
type Page = (typeof PAGES)[number]
/** Home is reached from the "Bowling Stats" name, so it has no tab of its own. */
const NAV = PAGES.filter((p) => p !== 'home')

const TITLES: Record<Page, string> = {
  home: 'Home',
  review: 'Review',
  stats: 'Stats',
  games: 'All games',
  add: 'Add game',
  upload: 'Upload',
  names: 'Your names',
  trash: 'Trash',
}

/** `#stats` is a page; `#game/12` is one game, opened from any page. No hash is Home. */
interface Route {
  page: Page
  gameId: number | null
  /** The game was opened from a page here, so Back can return through browser history. */
  fromApp: boolean
}

function routeFromHash(previous?: Route): Route {
  const hash = window.location.hash.slice(1)
  const game = /^game\/(\d+)$/.exec(hash)
  // A game keeps the page it was opened from highlighted, so Back has somewhere to go.
  if (game) return { page: previous?.page ?? 'games', gameId: Number(game[1]), fromApp: !!previous }
  const page = (PAGES as readonly string[]).includes(hash) ? (hash as Page) : 'home'
  return { page, gameId: null, fromApp: false }
}

export default function App() {
  const [route, setRoute] = useState<Route>(() => routeFromHash())
  const { page, gameId, fromApp } = route
  const [reviewCount, setReviewCount] = useState<number | null>(null)
  // Bumped whenever games change, so pages that cache data reload.
  const [version, setVersion] = useState(0)

  const refreshCount = useCallback(() => {
    api.games().then(
      (games) =>
        setReviewCount(games.filter((g) => g.status === 'needs_review' || g.status === 'pending').length),
      () => setReviewCount(null),
    )
  }, [])
  useEffect(refreshCount, [refreshCount, version])

  useEffect(() => {
    const onHash = () => setRoute((previous) => routeFromHash(previous))
    window.addEventListener('hashchange', onHash)
    return () => window.removeEventListener('hashchange', onHash)
  }, [])

  const gamesChanged = useCallback(() => setVersion((v) => v + 1), [])
  const go = (next: Page) => {
    window.location.hash = next
    setRoute({ page: next, gameId: null, fromApp: false })
  }

  return (
    <div className="app">
      <header className="topbar">
        <a
          className="brand"
          href="#home"
          aria-current={page === 'home' && gameId === null ? 'page' : undefined}
          onClick={(e) => {
            e.preventDefault()
            go('home')
          }}
        >
          Bowling Stats
        </a>
        <nav aria-label="Pages">
          {NAV.map((p) => (
            <button key={p} aria-current={p === page ? 'page' : undefined} onClick={() => go(p)}>
              {TITLES[p]}
              {p === 'review' && reviewCount !== null && reviewCount > 0 && (
                <span className="count" aria-label={`${reviewCount} to review`}>
                  {reviewCount}
                </span>
              )}
            </button>
          ))}
        </nav>
      </header>
      <main>
        {gameId !== null ? (
          <GamePage
            key={gameId}
            gameId={gameId}
            backLabel={TITLES[page]}
            onBack={() => (fromApp ? window.history.back() : go(page))}
            onGamesChanged={gamesChanged}
          />
        ) : (
          <>
            {page === 'home' && <HomePage key={version} reviewCount={reviewCount} />}
            {page === 'review' && <GameBrowser key="review" review onGamesChanged={gamesChanged} />}
            {page === 'games' && <GameBrowser key="games" review={false} onGamesChanged={gamesChanged} />}
            {page === 'stats' && <StatsPage key={version} />}
            {page === 'add' && <AddGamePage onGamesChanged={gamesChanged} />}
            {page === 'upload' && <UploadPage onGamesChanged={gamesChanged} />}
            {page === 'names' && <AliasesPage onGamesChanged={gamesChanged} />}
            {page === 'trash' && <TrashPage key={version} onGamesChanged={gamesChanged} />}
          </>
        )}
      </main>
    </div>
  )
}
