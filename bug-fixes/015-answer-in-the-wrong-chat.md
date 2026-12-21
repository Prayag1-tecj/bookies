# 015. A late answer appeared in the wrong chat

**Status:** Fixed in the frontend (Phase 7, streaming), live since 21 Dec 2026 | **Found:** 15 Dec 2026, reading the code before adding streaming

## Symptom
Ask a question, then open another chat before the answer arrives. The answer is added to the chat that is now open. It is only on the screen: the database has it in the right chat, so a reload "fixes" it.

## Root cause
When the answer arrived, the page added it to whatever list of messages was showing, without checking that it still belonged to the same chat:

```tsx
const answer = await askQuestion(activeSessionId, text)   // takes seconds
setMessages((prev) => [...prev, assistantMsg])            // prev may be another chat by now
```

## Fix
Opening another chat, or leaving the page, stops the reading of the old answer:

```tsx
answerReading.current?.abort()
...
if (reading.signal.aborted) return   // another chat is open now
```

The server writes each answer in its own thread, so it is still finished, saved and counted once.

## Result
Checked in the browser: opening a new chat in the middle of an answer showed 0 messages there, and the full answer (1,011 characters) was saved in the first chat.

## Concept
**Stale async result:** a slow request can finish after the screen has moved on. Cancel it, or check that its result is still wanted.

## How I'd say it
"If you switched chats while the AI was answering, the answer appeared in the wrong conversation, because the code added it to whatever was on the screen. I cancel the old request when the user moves on, and the server still saves the answer where it belongs."
