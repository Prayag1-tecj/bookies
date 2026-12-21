import { useEffect, useRef, type UIEvent } from 'react'
import type { Message } from '@/types/chat'
import { groupMessages } from '@/utils/groupMessages'
import MessageGroup from './MessageGroup'
import TypingIndicator from './TypingIndicator'
import ChatEmptyState from './ChatEmptyState'

interface MessageListProps {
  messages: Message[]
  isTyping: boolean
  bookTitle?: string
  suggestions: string[]
  onSuggestionClick: (text: string) => void
}

function MessageList({
  messages,
  isTyping,
  bookTitle,
  suggestions,
  onSuggestionClick,
}: MessageListProps) {
  const bottomRef = useRef<HTMLDivElement>(null)

  const isFollowing = useRef(true)
  const lastScrollTop = useRef(0)

  // A new message always scrolls into view
  useEffect(() => {
    isFollowing.current = true
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages.length, isTyping])

  // A growing answer keeps the view at the bottom, unless the reader scrolled up. Not smoothly:
  // the answer grows many times a second, and each time a smooth scroll would start again.
  useEffect(() => {
    if (isFollowing.current) bottomRef.current?.scrollIntoView()
  }, [messages])

  const handleScroll = (e: UIEvent<HTMLDivElement>) => {
    const { scrollTop, scrollHeight, clientHeight } = e.currentTarget
    const toBottom = scrollHeight - scrollTop - clientHeight
    // At the very bottom, the view only moved up because the text got shorter (finished Markdown)
    if (scrollTop < lastScrollTop.current && toBottom > 1) isFollowing.current = false
    else if (toBottom < 40) isFollowing.current = true
    lastScrollTop.current = scrollTop
  }

  if (messages.length === 0 && !isTyping) {
    return (
      <ChatEmptyState
        bookTitle={bookTitle}
        suggestions={suggestions}
        onSuggestionClick={onSuggestionClick}
      />
    )
  }

  const groups = groupMessages(messages)

  return (
    <div onScroll={handleScroll} className="flex-1 space-y-5 overflow-y-auto p-4 md:p-6">
      {/* NOTE: for very long histories, this is the spot to introduce
          virtualization (e.g. react-window) or paginated loading instead
          of rendering every message at once. Not needed for current mock
          conversation lengths. */}
      {groups.map((group, index) => (
        <MessageGroup key={`${group.role}-${index}-${group.messages[0].id}`} group={group} />
      ))}
      {isTyping && <TypingIndicator />}
      <div ref={bottomRef} />
    </div>
  )
}

export default MessageList