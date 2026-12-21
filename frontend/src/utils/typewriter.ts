const TICK_MS = 30
const MIN_CHARS_PER_TICK = 2
// Each tick shows at least this part of the waiting text, so a long answer does not drag on.
const BACKLOG_SHARE = 1 / 40

// Gemini sends a whole answer within about a second, in pieces of a sentence or more.
// This shows it at a steady pace instead. onChange gets the complete text to show so far.
export function createTypewriter(onChange: (text: string) => void) {
  let text = ''
  let shown = 0
  let isStartingOver = false
  let timer: number | undefined
  let onFinished: (() => void) | undefined

  const showAtOnce = window.matchMedia('(prefers-reduced-motion: reduce)').matches

  const stop = () => {
    window.clearInterval(timer)
    timer = undefined
    onFinished?.()
  }

  const tick = () => {
    const waiting = text.length - shown
    // Browsers slow down timers in a hidden tab, so there is no point in typing there.
    shown += showAtOnce || document.hidden
      ? waiting
      : Math.min(waiting, Math.max(MIN_CHARS_PER_TICK, Math.ceil(waiting * BACKLOG_SHARE)))
    if (/[\uDC00-\uDFFF]/.test(text.charAt(shown))) shown++ // do not cut an emoji in half
    onChange(text.slice(0, shown))
    if (shown >= text.length) stop()
  }

  return {
    write(piece: string) {
      if (isStartingOver) {
        isStartingOver = false
        text = ''
        shown = 0
      }
      text += piece
      timer ??= window.setInterval(tick, TICK_MS)
    },
    // The text so far stays visible until the first new piece replaces it.
    startOver() {
      isStartingOver = true
    },
    // Resolves when everything is shown, or after stop().
    finished(): Promise<void> {
      if (timer === undefined) return Promise.resolve()
      return new Promise((resolve) => {
        onFinished = resolve
      })
    },
    stop,
  }
}
