/** Link to one game's page (the shared GameEditor), from anywhere in the app. */
export const gameHref = (gameId: number) => `#game/${gameId}`

export function openGame(gameId: number) {
  window.location.hash = gameHref(gameId)
}
