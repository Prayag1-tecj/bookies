import axios from 'axios'
import api from './api'
import { ServerError } from '@/utils/errorMessage'
import type { Message } from '@/types/chat'

interface MessageResponse {
  role: 'USER' | 'AI'
  content: string
  created_at: string
}

interface AnswerEvent {
  text?: string
  restart?: true
  error?: string
  done?: true
}

function transformMessage(
  raw: MessageResponse,
  sessionId: string,
  index: number
): Message {
  return {
    id: `msg-${sessionId}-${index}`,
    sessionId,
    role: raw.role === 'USER' ? 'user' : 'assistant',
    content: raw.content,
    status: 'sent',
    createdAt: raw.created_at,
  }
}

export async function fetchMessages(sessionId: string): Promise<Message[]> {
  const { data } = await api.get<MessageResponse[]>(
    `/api/chat/history/${sessionId}/`
  )
  return data.map((msg, i) => transformMessage(msg, sessionId, i))
}

// Calls onText with each piece of the answer as it is written. If the AI breaks off and writes
// a new answer, onRestart says that the next piece replaces the text so far. Resolves when the answer is
// complete and saved. Aborting only stops the reading: the server still saves the answer.
export async function streamAnswer(
  sessionId: string,
  question: string,
  onText: (text: string) => void,
  onRestart: () => void,
  signal: AbortSignal
): Promise<void> {
  const stream = await openAnswerStream(sessionId, question, signal)
  const reader = stream.pipeThrough(new TextDecoderStream()).getReader()
  let buffer = ''

  while (true) {
    const { done, value } = await reader.read()
    if (done) throw new Error('The answer stopped halfway')

    // An event ends with an empty line. The last part may still be incomplete.
    const events = (buffer + value).split('\n\n')
    buffer = events.pop() ?? ''
    for (const line of events) {
      const event: AnswerEvent = JSON.parse(line.replace('data: ', ''))
      if (event.error) throw new ServerError(event.error)
      if (event.done) return
      if (event.restart) onRestart()
      if (event.text) onText(event.text)
    }
  }
}

async function openAnswerStream(sessionId: string, question: string, signal: AbortSignal) {
  try {
    const { data } = await api.post<ReadableStream<BufferSource>>(
      '/api/chat/ask/stream/',
      { session_id: Number(sessionId), question },
      // The time limit covers the whole answer, so it is longer than for other requests.
      { adapter: 'fetch', responseType: 'stream', timeout: 60000, signal }
    )
    return data
  } catch (err) {
    // With responseType 'stream', the body of an error is a stream too.
    if (axios.isAxiosError(err) && err.response?.data instanceof ReadableStream) {
      err.response.data = await new Response(err.response.data).json().catch(() => null)
    }
    throw err
  }
}
