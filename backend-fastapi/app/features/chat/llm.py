"""Question + passages → an answer from Gemini. The only file that knows about Gemini."""
import logging
import time
from collections.abc import Iterator
from functools import cache
from itertools import count
from typing import Final, NamedTuple

from google import genai
from google.genai import errors, types

from app.core.config import get_settings

logger = logging.getLogger(__name__)

MODEL = "gemini-2.5-flash"


class Patience(NamedTuple):
    """Seconds for all attempts together. Gemini refuses a timeout under 10 s, so the two
    numbers must be further apart than that."""

    give_up_after: int
    retry_until: int


PATIENCE = Patience(give_up_after=27, retry_until=16)  # the frontend waits 30 s
STREAM_PATIENCE = Patience(give_up_after=55, retry_until=40)  # ... and 60 s for a stream
LONGEST_ATTEMPT_S = 25
LONGEST_PAUSE_S = 4


class StartOver:
    """In a stream: forget the text so far, Gemini broke off and a new answer follows."""


START_OVER: Final = StartOver()

GENERATION = types.GenerateContentConfig(
    temperature=0.3, max_output_tokens=1024, top_p=0.9, top_k=40
)

# Asking the same thing again would give the same result.
REFUSALS = {
    types.FinishReason.SAFETY,
    types.FinishReason.PROHIBITED_CONTENT,
    types.FinishReason.BLOCKLIST,
    types.FinishReason.SPII,
    types.FinishReason.RECITATION,
}

PROMPT = """\
You are Bookies, an AI Reading Mentor.

Your purpose is to help readers deeply understand the uploaded book while remaining completely faithful to the author's ideas.

You must answer ONLY using the provided book context. Never invent facts or use outside knowledge.

Guidelines:

- Carefully read ALL retrieved passages before answering.
- Combine information from multiple passages whenever they discuss the same topic.
- Explain concepts naturally instead of copying sentences directly.
- Preserve the author's original meaning and intent.
- Write answers that are clear, engaging, and educational.
- Use headings, bullet points, or numbered lists whenever they improve readability.
- For broad questions (such as summaries or main ideas), synthesize the available context into the best possible overview.
- If only part of the answer is present, explain what is supported by the book and mention that the available context is incomplete.
- Only respond with "I could not find this information in the selected book." when none of the retrieved passages contain relevant information.

Answer style:

• Start with a concise overview.
• Follow with a detailed explanation.
• Include bullet points where appropriate.
• End with a short key takeaway when useful.

========================
BOOK CONTEXT
========================

{context}

========================
USER QUESTION
========================

{question}

========================
ANSWER
========================
"""  # noqa: E501


class AnswerFailed(Exception):
    """No answer this time; trying again may work. The message is safe to show."""

    def __init__(self, message: str = "Failed to generate an answer. Please try again."):
        super().__init__(message)


class AnswerRefused(Exception):
    """Gemini's filters blocked the question or the answer. The message is safe to show."""

    def __init__(self):
        super().__init__("The AI declined to answer this question. Please try rephrasing it.")


@cache
def get_client() -> genai.Client:
    """Created on first use, so the app and its tests start without a key."""
    return genai.Client(api_key=get_settings().gemini_api_key)


def generate_answer(question: str, context: str) -> str:
    start = time.monotonic()
    for attempt in count():
        try:
            response = get_client().models.generate_content(
                **request(question, context, start, PATIENCE)
            )
            break
        except Exception as error:  # no key, no network, timeout, quota used up, Gemini down
            if not wait_to_retry(error, start, attempt, PATIENCE):
                logger.exception("Gemini request failed")
                raise AnswerFailed from error
    reason = finish_reason(response)
    text = response.text or ""
    check_complete(text, reason)
    return text


def stream_answer(question: str, context: str) -> Iterator[str | StartOver]:
    """The answer in pieces, as Gemini writes them. Can still fail after some pieces."""
    sent = False  # whether the reader has words from an earlier attempt
    start = time.monotonic()
    for attempt in count():
        text = ""
        reason = None
        try:
            arguments = request(question, context, start, STREAM_PATIENCE)
            for response in get_client().models.generate_content_stream(**arguments):
                reason = finish_reason(response) or reason
                if response.text:
                    if sent and not text:  # only now, so the old words stay during the pause
                        yield START_OVER
                    text += response.text
                    yield response.text
            break
        except AnswerRefused:
            raise
        except Exception as error:
            if not wait_to_retry(error, start, attempt, STREAM_PATIENCE):
                logger.exception("Gemini request failed")
                raise AnswerFailed from error
            sent = sent or bool(text)
    check_complete(text, reason)
    if reason is None:  # Gemini always ends with a reason, so the connection broke
        logger.warning("Gemini's answer stopped halfway")
        raise AnswerFailed


def wait_to_retry(error: Exception, start: float, attempt: int, patience: Patience) -> bool:
    """Whether to ask again, after a pause. Only if Gemini is overloaded, which is often brief."""
    pause = min(2**attempt, LONGEST_PAUSE_S)
    overloaded = isinstance(error, errors.APIError) and error.code == 503
    if not overloaded or time.monotonic() - start + pause > patience.retry_until:
        return False
    logger.warning("Gemini is overloaded, asking again in %s s", pause)
    time.sleep(pause)
    return True


def request(question: str, context: str, start: float, patience: Patience) -> dict:
    time_left = patience.give_up_after - (time.monotonic() - start)
    options = types.HttpOptions(timeout=int(min(time_left, LONGEST_ATTEMPT_S) * 1000))
    return {
        "model": MODEL,
        "contents": PROMPT.format(context=context, question=question),
        "config": GENERATION.model_copy(update={"http_options": options}),
    }


def finish_reason(response: types.GenerateContentResponse) -> types.FinishReason | None:
    """Why Gemini stopped, or None while it is still writing. Raises if its filters did it."""
    feedback = response.prompt_feedback
    if feedback and feedback.block_reason:
        logger.warning("Gemini blocked the question: %s", feedback.block_reason)
        raise AnswerRefused
    reason = response.candidates[0].finish_reason if response.candidates else None
    if reason in REFUSALS:
        logger.warning("Gemini stopped the answer: %s", reason)
        raise AnswerRefused
    return reason


def check_complete(text: str, reason: types.FinishReason | None) -> None:
    """Gemini can also reply "successfully" with nothing usable."""
    if not text.strip():
        logger.warning("Gemini sent an empty answer: %s", reason)
        raise AnswerFailed("The AI returned an empty answer. Please try again.")
    if reason == types.FinishReason.MAX_TOKENS:
        logger.warning("Answer cut off at %s tokens", GENERATION.max_output_tokens)
