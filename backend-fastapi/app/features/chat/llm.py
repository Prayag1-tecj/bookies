"""Question + passages → an answer from Gemini. The only file that knows about Gemini."""
import logging
from collections.abc import Iterator
from functools import cache

from google import genai
from google.genai import types

from app.core.config import get_settings

logger = logging.getLogger(__name__)

MODEL = "gemini-2.5-flash"
TIMEOUT_MS = 25_000  # the frontend gives up after 30 s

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
    return genai.Client(
        api_key=get_settings().gemini_api_key,
        http_options=types.HttpOptions(timeout=TIMEOUT_MS),
    )


def generate_answer(question: str, context: str) -> str:
    try:
        response = get_client().models.generate_content(**request(question, context))
    except Exception as error:  # no key, no network, timeout, quota used up, Gemini down
        logger.exception("Gemini request failed")
        raise AnswerFailed from error
    reason = finish_reason(response)
    text = response.text or ""
    check_complete(text, reason)
    return text


def stream_answer(question: str, context: str) -> Iterator[str]:
    """The answer in pieces, as Gemini writes them. Can still fail after some pieces."""
    text = ""
    reason = None
    try:
        for response in get_client().models.generate_content_stream(**request(question, context)):
            reason = finish_reason(response) or reason
            if response.text:
                text += response.text
                yield response.text
    except AnswerRefused:
        raise
    except Exception as error:
        logger.exception("Gemini request failed")
        raise AnswerFailed from error
    check_complete(text, reason)
    if reason is None:  # Gemini always ends with a reason, so the connection broke
        logger.warning("Gemini's answer stopped halfway")
        raise AnswerFailed


def request(question: str, context: str) -> dict:
    return {
        "model": MODEL,
        "contents": PROMPT.format(context=context, question=question),
        "config": GENERATION,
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
