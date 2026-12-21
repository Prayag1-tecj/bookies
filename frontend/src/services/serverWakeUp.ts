import api from './api'

// Render's free plan puts the server to sleep after 15 quiet minutes. Waking it took 54 s when
// measured, longer than the usual 30 s limit. For the first requests a visitor makes.
export const WAKE_UP_TIMEOUT_MS = 90000

// Sent as soon as the page loads, so the server is already waking while the visitor types.
// Settles when the server answers or gives up; it never rejects.
export const serverAwake: Promise<unknown> = api
  .get('/api/health/', { timeout: WAKE_UP_TIMEOUT_MS })
  .catch(() => undefined)
