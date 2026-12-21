import type { Book } from '@/types/book'

const STAGE_LABELS = {
  queued: 'Waiting for its turn...',
  converting: 'Converting to text...',
  embedding: 'Making it searchable...',
}

export function stageLabel(stage: Book['stage']): string {
  return (stage && STAGE_LABELS[stage]) || 'Processing your book...'
}

export function failureReason(book: Book): string {
  return book.error ?? 'We could not process this book.'
}
