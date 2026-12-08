"""Generate multiple-choice questions from published discipline materials.

The generator collects text from published materials of a discipline,
asks an OpenAI-compatible provider for questions and falls back to a
local generator when the provider is unavailable. Task queues, the AI
assistant, summaries and the interactive exam UI are out of scope
(US-10).
"""

import json
import random
import re
from collections import namedtuple
from urllib import error, request

from django.conf import settings

from .extraction import (
    EMPTY_TEXT_MESSAGE,
    READ_ERROR_MESSAGE,
    UNSUPPORTED_FORMAT_MESSAGE,
    extract_text,
)
from .models import Material

QUESTION_COUNT = 5
OPTION_COUNT = 4
MIN_QUESTION_CHARS = 8
MIN_SENTENCE_CHARS = 40
DEFAULT_TIMEOUT_SECONDS = 30.0
DEFAULT_CONTEXT_CHARS = 12_000

NO_CONTEXT_MESSAGE = (
    "Нет опубликованных материалов с извлечённым текстом по этой дисциплине."
)
FALLBACK_NOTICE = "Провайдер недоступен, вопросы сгенерированы локально."
FALLBACK_FAILED_MESSAGE = (
    "Не удалось сгенерировать вопросы: провайдер недоступен, а материалов "
    "для локальной генерации недостаточно."
)
INSUFFICIENT_TEXT_MESSAGE = "Недостаточно текста для локальной генерации."

_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+")
_WORD = re.compile(r"[A-Za-zА-Яа-яЁё]{5,}")

_NO_TEXT_RESULTS = (
    EMPTY_TEXT_MESSAGE,
    READ_ERROR_MESSAGE,
    UNSUPPORTED_FORMAT_MESSAGE,
)

ContextSource = namedtuple("ContextSource", "material_id title text")
Question = namedtuple(
    "Question",
    "text options correct explanation material_id",
)


class ProviderError(Exception):
    """Raised when the external provider cannot produce a usable answer."""


class GenerationError(Exception):
    """Raised when neither the provider nor the fallback yields questions."""

    def __init__(self, message):
        super().__init__(message)
        self.message = message


class OpenAICompatibleProvider:
    """Minimal client for an OpenAI-compatible chat completions API."""

    def __init__(self, *, base_url, api_key, model, timeout):
        self.base_url = (base_url or "").rstrip("/")
        self.api_key = api_key or ""
        self.model = model or ""
        self.timeout = timeout

    @classmethod
    def from_settings(cls):
        """Build a provider from the AI_* environment settings."""
        return cls(
            base_url=settings.AI_API_BASE_URL,
            api_key=settings.AI_API_KEY,
            model=settings.AI_MODEL,
            timeout=settings.AI_TIMEOUT_SECONDS,
        )

    def complete(self, prompt):
        """Return the assistant message for a prompt.

        Raises ProviderError when the provider is not configured, times
        out, returns a transport error or answers in an unexpected shape.
        """
        if not self.base_url or not self.model:
            raise ProviderError("Провайдер ИИ не настроен.")
        payload = json.dumps(
            {
                "model": self.model,
                "temperature": 0.2,
                "messages": [{"role": "user", "content": prompt}],
            }
        ).encode("utf-8")
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        request_object = request.Request(
            f"{self.base_url}/chat/completions",
            data=payload,
            headers=headers,
            method="POST",
        )
        try:
            with request.urlopen(request_object, timeout=self.timeout) as response:
                body = response.read().decode("utf-8")
        except (error.URLError, TimeoutError, OSError) as exc:
            raise ProviderError("Провайдер ИИ недоступен.") from exc
        try:
            data = json.loads(body)
            return data["choices"][0]["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise ProviderError("Некорректный ответ провайдера.") from exc


def build_context(discipline, *, limit=None):
    """Collect text from published materials of a discipline.

    Only published materials of the given discipline are used. Materials
    without extractable text (unsupported formats, read errors, empty
    files) are skipped. The combined text is capped at ``limit``
    characters, ``AI_CONTEXT_CHARS`` by default.
    """
    if limit is None:
        limit = getattr(settings, "AI_CONTEXT_CHARS", DEFAULT_CONTEXT_CHARS)
    materials = (
        Material.objects.filter(
            status=Material.Status.PUBLISHED,
            curriculum_entry__discipline=discipline,
        )
        .select_related("curriculum_entry")
        .order_by("-published_at", "-created_at")
    )
    sources = []
    used = 0
    for material in materials:
        remaining = limit - used
        if remaining <= 0:
            break
        text = extract_text(material)
        if text in _NO_TEXT_RESULTS:
            continue
        chunk = text[:remaining]
        used += len(chunk)
        sources.append(
            ContextSource(
                material_id=material.pk,
                title=material.title,
                text=chunk,
            )
        )
    return sources


def build_prompt(discipline, sources):
    """Build the provider prompt from the collected sources."""
    blocks = [
        f"[Материал #{source.material_id}] {source.title}\n{source.text}"
        for source in sources
    ]
    return (
        f"Ты составляешь проверочные вопросы по дисциплине «{discipline.name}».\n"
        f"Сгенерируй ровно {QUESTION_COUNT} вопросов, в каждом {OPTION_COUNT} "
        "варианта ответа.\n"
        "Верни строгий JSON без пояснений: "
        '{"questions": [{"text": "...", "options": ["...", "...", "...", "..."], '
        '"correct": 0, "explanation": "...", "material_id": 1}]}.\n'
        "correct — индекс правильного варианта с нуля. material_id — id "
        "материала-источника из списка ниже. Опирайся только на эти "
        "материалы и не добавляй персональные данные.\n\n"
        "Материалы:\n" + "\n\n".join(blocks)
    )


def parse_questions(raw, valid_ids):
    """Validate a provider answer and return parsed questions.

    Raises ProviderError when the payload is not a list of exactly
    QUESTION_COUNT valid questions.
    """
    try:
        data = json.loads(raw)
    except (TypeError, ValueError) as exc:
        raise ProviderError("Провайдер вернул не JSON.") from exc
    items = data.get("questions") if isinstance(data, dict) else data
    if not isinstance(items, list) or len(items) != QUESTION_COUNT:
        raise ProviderError("Провайдер вернул неверное число вопросов.")
    return [_parse_question(item, valid_ids) for item in items]


def _parse_question(item, valid_ids):
    if not isinstance(item, dict):
        raise ProviderError("Вопрос имеет неверный формат.")
    text = str(item.get("text", "")).strip()
    options = item.get("options")
    correct = item.get("correct")
    explanation = str(item.get("explanation", "")).strip()
    material_id = item.get("material_id")
    if len(text) < MIN_QUESTION_CHARS:
        raise ProviderError("Вопрос слишком короткий.")
    if not isinstance(options, list) or len(options) != OPTION_COUNT:
        raise ProviderError("Нужно четыре варианта ответа.")
    options = [str(option).strip() for option in options]
    if any(not option for option in options):
        raise ProviderError("Пустой вариант ответа.")
    if len(set(options)) != OPTION_COUNT:
        raise ProviderError("Варианты ответа повторяются.")
    if isinstance(correct, bool) or not isinstance(correct, int):
        raise ProviderError("Неверный индекс правильного ответа.")
    if not 0 <= correct < OPTION_COUNT:
        raise ProviderError("Неверный индекс правильного ответа.")
    if not explanation:
        raise ProviderError("Нет объяснения ответа.")
    if material_id not in valid_ids:
        raise ProviderError("Вопрос не связан с исходным материалом.")
    return Question(
        text=text,
        options=options,
        correct=correct,
        explanation=explanation,
        material_id=material_id,
    )


class QuizResult:
    """Result of a generation attempt.

    ``source`` is ``"provider"`` or ``"fallback"``. A fallback result is
    never reported as a successful provider answer.
    """

    def __init__(self, questions, source, notice=""):
        self.questions = questions
        self.source = source
        self.notice = notice

    @property
    def is_fallback(self):
        return self.source == "fallback"


def _sentences(sources):
    """Return (sentence, material_id) pairs long enough for a question."""
    items = []
    for source in sources:
        for sentence in _SENTENCE_SPLIT.split(source.text):
            sentence = sentence.strip()
            if len(sentence) >= MIN_SENTENCE_CHARS:
                items.append((sentence, source.material_id))
    return items


def _unique(words, count):
    """Return the first ``count`` distinct words, case-insensitively."""
    seen = set()
    result = []
    for word in words:
        key = word.lower()
        if key in seen:
            continue
        seen.add(key)
        result.append(word)
        if len(result) == count:
            break
    return result


def _blank(sentence, word):
    """Replace the first whole-word occurrence of ``word`` with a blank."""
    return re.sub(rf"\b{re.escape(word)}\b", "____", sentence, count=1)


def build_fallback_questions(sources, *, rng=None):
    """Build questions locally when the provider is unavailable.

    Each question hides a key word in a sentence from a source material
    and asks to restore it; other words from the same context act as
    distractors. Raises ProviderError when there is not enough text.
    """
    rng = rng or random.Random(0)
    sentences = _sentences(sources)
    pool = sorted(
        {word for sentence, _ in sentences for word in _WORD.findall(sentence)}
    )
    if len(sentences) < QUESTION_COUNT or len(pool) < OPTION_COUNT:
        raise ProviderError(INSUFFICIENT_TEXT_MESSAGE)
    questions = []
    for sentence, material_id in sentences:
        if len(questions) == QUESTION_COUNT:
            break
        words = _WORD.findall(sentence)
        if not words:
            continue
        answer = max(words, key=len)
        candidates = [
            word for word in pool if word.lower() != answer.lower()
        ]
        rng.shuffle(candidates)
        distractors = _unique(candidates, OPTION_COUNT - 1)
        if len(distractors) < OPTION_COUNT - 1:
            continue
        options = [answer, *distractors]
        rng.shuffle(options)
        questions.append(
            Question(
                text="Восстановите пропущенное слово: "
                + _blank(sentence, answer),
                options=options,
                correct=options.index(answer),
                explanation="Пропущенное слово взято из исходного материала.",
                material_id=material_id,
            )
        )
    if len(questions) != QUESTION_COUNT:
        raise ProviderError(INSUFFICIENT_TEXT_MESSAGE)
    return questions


def generate_questions(discipline, *, provider=None, rng=None):
    """Return five questions for a discipline.

    Tries the configured provider first and falls back to local
    generation. Raises GenerationError when there is no usable text or
    when neither source can produce a full set of questions.
    """
    sources = build_context(discipline)
    if not sources:
        raise GenerationError(NO_CONTEXT_MESSAGE)
    valid_ids = {source.material_id for source in sources}
    if provider is None:
        provider = OpenAICompatibleProvider.from_settings()
    try:
        raw = provider.complete(build_prompt(discipline, sources))
        questions = parse_questions(raw, valid_ids)
    except ProviderError:
        try:
            questions = build_fallback_questions(sources, rng=rng)
        except ProviderError as exc:
            raise GenerationError(FALLBACK_FAILED_MESSAGE) from exc
        return QuizResult(questions, source="fallback", notice=FALLBACK_NOTICE)
    return QuizResult(questions, source="provider")
