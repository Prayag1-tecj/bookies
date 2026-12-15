import axios from 'axios'

// The message to show for a failed request. The API explains expected problems as
// { error: "..." }; anything else gets the fallback.
export function errorMessage(err: unknown, fallback: string): string {
  if (!axios.isAxiosError(err)) return fallback
  if (err.code === 'ECONNABORTED') return 'The server took too long to answer. Please try again.'
  if (!err.response) return 'Cannot reach the server. Check your connection and try again.'
  const message: unknown = err.response.data?.error
  return typeof message === 'string' && message ? message : fallback
}
