export type BookStatus = 'ready' | 'processing' | 'failed' | 'uploaded'

// What the server is doing while the status is 'processing'
export type BookStage = 'queued' | 'converting' | 'embedding'

export interface Book {
  id: string
  title: string
  fileType: 'PDF' | 'EPUB' | 'TXT' | 'DOCX'
  fileSizeMb: number
  status: BookStatus
  stage: BookStage | null
  error: string | null // why a 'failed' book failed
  uploadedAt: string
  coverColorClass: string
}