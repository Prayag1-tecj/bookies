import axios from 'axios'

// An error the server explained in the middle of a streamed answer.
export class ServerError extends Error {}

// The message to show for a failed request. The API explains expected problems as
// { error: "..." }; anything else gets the fallback.
export function errorMessage(err: unknown, fallback: string): string {
  if (err instanceof ServerError) return err.message
  if (!axios.isAxiosError(err)) return fallback
  if (err.code === 'ECONNABORTED' || err.code === 'ETIMEDOUT') return 'The server took too long to answer. Please try again.'
  if (!err.response) return 'Cannot reach the server. Check your connection and try again.'
  const message: unknown = err.response.data?.error
  return typeof message === 'string' && message ? message : fallback
}
