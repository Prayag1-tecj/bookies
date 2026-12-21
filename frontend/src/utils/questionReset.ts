// The daily question count starts again at midnight UTC. Returns that moment in local time.
export function questionResetTime(): string {
  const reset = new Date()
  reset.setUTCHours(24, 0, 0, 0)
  return reset.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' })
}
