"""Direct official Decisions API transport and strict answer validation."""

import math
import os
import time
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime

import httpx

DECISIONS_URL = "https://api.openai.com/v1/decisions"
RATE_LIMIT_RETRY_DELAYS = (5, 15)
MAX_RATE_LIMIT_WAIT_SECONDS = 60
PERMANENT_RATE_LIMIT_CODES = {"billing_hard_limit_reached", "insufficient_quota"}


class DecisionsRateLimitError(ValueError):
    def __init__(self, reason):
        super().__init__(f"OpenAI Decisions API failed with HTTP 429 ({reason})")


def _require_direct_mode():
    if (
        os.getenv("SEC_BENCHMARK_USAGE_DIR")
        or os.getenv("SEC_CLASSIFICATION_PROVIDER") == "oauth-responses"
    ):
        raise ValueError("Direct Decisions is disabled in the SEC OAuth classification profile")


def decisions_api_key():
    _require_direct_mode()
    key = os.getenv("SEC_DECISIONS_API_KEY") or os.getenv("OPENAI_API_KEY", "")
    if not key.startswith("sk-"):
        raise ValueError(
            "SEC modeling requires SEC_DECISIONS_API_KEY or OPENAI_API_KEY with an OpenAI API key"
        )
    return key


def probability(value):
    if (
        type(value) not in (int, float)
        or not math.isfinite(value)
        or not 0 <= value <= 1
    ):
        raise ValueError("Invalid Decisions API probability")
    return float(value)


def validate_answers(raw, count, categories, model):
    if (
        not isinstance(raw, dict)
        or raw.get("model") != model
        or not isinstance(raw.get("answers"), list)
    ):
        raise ValueError("Invalid Decisions API response")
    expected = {
        f"c{i}_{kind}": kind
        for i in range(count)
        for kind in ("importance", "category")
    }
    answers = {}
    for answer in raw["answers"]:
        if (
            not isinstance(answer, dict)
            or not isinstance(answer.get("name"), str)
            or answer.get("name") not in expected
            or answer["name"] in answers
        ):
            raise ValueError("Unknown or duplicate Decisions API answer")
        name = answer["name"]
        if answer.get("type") == "refusal":
            answers[name] = answer
            continue
        if expected[name] == "importance":
            if answer.get("type") != "predicate":
                raise ValueError("Importance answer must be predicate")
            probability(answer.get("probability"))
        else:
            if answer.get("type") != "choice" or answer.get("choice") not in categories:
                raise ValueError("Category answer must be an allowed choice")
            probability(answer.get("confidence"))
            values = answer.get("probabilities")
            if not isinstance(values, list) or len(values) != len(categories):
                raise ValueError("Category answer needs every probability")
            distribution = {}
            for value in values:
                if (
                    not isinstance(value, dict)
                    or value.get("value") not in categories
                    or value["value"] in distribution
                ):
                    raise ValueError("Invalid category probability keys")
                distribution[value["value"]] = probability(value.get("probability"))
            if not math.isclose(sum(distribution.values()), 1.0, abs_tol=0.001):
                raise ValueError("Category probabilities must sum to one")
        answers[name] = answer
    if set(answers) != set(expected):
        raise ValueError("Decisions API must answer each question exactly once")
    usage = raw.get("usage", {})
    if not isinstance(usage, dict):
        raise ValueError("Invalid Decisions API usage object")  # noqa: TRY004
    for key in ("input_tokens", "output_tokens", "total_tokens"):
        if key in usage and (type(usage[key]) is not int or usage[key] < 0):
            raise ValueError("Invalid Decisions API token usage")
    return answers


def _rate_limit_delay(response, default):
    try:
        payload = response.json()
    except ValueError:
        payload = None
    error = payload.get("error") if isinstance(payload, dict) else None
    if isinstance(error, dict) and any(
        error.get(field) in PERMANENT_RATE_LIMIT_CODES
        for field in ("code", "type")
        if isinstance(error.get(field), str)
    ):
        raise DecisionsRateLimitError("quota exhausted")

    retry_after = response.headers.get("Retry-After")
    if not retry_after:
        return default
    try:
        delay = float(retry_after)
    except ValueError:
        try:
            retry_at = parsedate_to_datetime(retry_after)
            if retry_at.tzinfo is None:
                return default
            delay = (retry_at - datetime.now(UTC)).total_seconds()
        except (ValueError, TypeError, OverflowError):
            return default
    if not math.isfinite(delay):
        return default
    if delay > MAX_RATE_LIMIT_WAIT_SECONDS:
        raise DecisionsRateLimitError("retry window exceeds 60 seconds")
    return max(1, delay)


def request_decisions(client, body):
    _require_direct_mode()
    response = client.post(DECISIONS_URL, json=body)
    for default_delay in RATE_LIMIT_RETRY_DELAYS:
        if response.status_code != 429:
            break
        delay = _rate_limit_delay(response, default_delay)
        time.sleep(delay)
        response = client.post(DECISIONS_URL, json=body)
    if response.status_code == 429:
        _rate_limit_delay(response, RATE_LIMIT_RETRY_DELAYS[-1])
        raise DecisionsRateLimitError("transient retries exhausted")
    if not response.is_success:
        # Never include upstream bodies/headers, credentials, or filing payloads in errors.
        raise ValueError(
            f"OpenAI Decisions API failed with HTTP {response.status_code}"
        )
    try:
        return response.json()
    except ValueError as error:
        raise ValueError("OpenAI Decisions API returned invalid JSON") from error


def decisions_http_client():
    return httpx.Client(
        headers={"Authorization": "Bearer " + decisions_api_key()},
        timeout=httpx.Timeout(180, connect=15),
        follow_redirects=False,
    )
