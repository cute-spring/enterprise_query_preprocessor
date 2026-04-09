"""Helpers for building prompt reminders from preprocessing output."""

from __future__ import annotations

import copy
import json
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Sequence, TypedDict

from .preprocessor import ConfigurationError, PreprocessResult


SUPPORTED_SCHEMA_VERSION = 1
EMPTY_PROMPT_REMINDER_CONFIG = {
    "schema_version": SUPPORTED_SCHEMA_VERSION,
    "reminder_rules": [],
}


class PromptReminder(TypedDict):
    type: str
    term: str
    canonical_name: str
    message: str
    confusable_with: List[str]


class PromptReminderResult(TypedDict):
    original_query: str
    processed_query: str
    recognized_entities: list
    term_records: list
    ambiguous_terms: list
    ambiguity_decisions: list
    prompt_reminders: List[PromptReminder]


@dataclass(frozen=True)
class _PromptReminderRule:
    type: str
    term: str
    canonical_name: str
    message: str
    confusable_with: tuple[str, ...]
    priority: int = 0
    aliases: tuple[str, ...] = ()
    profiles: tuple[str, ...] = ()
    enabled: bool = True


def load_prompt_reminder_config(path: str) -> dict:
    config_path = Path(path)
    try:
        with config_path.open("r", encoding="utf-8") as handle:
            return json.load(handle)
    except FileNotFoundError as exc:
        raise ConfigurationError(f"configuration file not found: {config_path}") from exc
    except json.JSONDecodeError as exc:
        raise ConfigurationError(f"invalid JSON in configuration file: {config_path}") from exc


def empty_prompt_reminder_config() -> dict:
    return copy.deepcopy(EMPTY_PROMPT_REMINDER_CONFIG)


def validate_prompt_reminder_config(config: dict) -> dict:
    _parse_prompt_reminder_rules(config)
    return copy.deepcopy(config)


def build_prompt_reminders(
    result: PreprocessResult,
    reminder_config: dict,
    context: Optional[dict] = None,
    max_prompt_reminders: Optional[int] = None,
) -> List[PromptReminder]:
    if not isinstance(result, dict):
        raise TypeError("result must be a preprocessing result dictionary")
    if context is not None and not isinstance(context, dict):
        raise TypeError("context must be a dictionary or None")

    rules = _parse_prompt_reminder_rules(reminder_config)
    if not rules:
        return []

    active_profile = _resolve_active_profile(context)
    original_query = str(result.get("original_query", ""))
    processed_query = str(result.get("processed_query", ""))
    term_records = result.get("term_records", [])
    ambiguous_terms = result.get("ambiguous_terms", [])

    if max_prompt_reminders is not None:
        if isinstance(max_prompt_reminders, bool) or not isinstance(max_prompt_reminders, int):
            raise TypeError("max_prompt_reminders must be an integer or None")
        if max_prompt_reminders < 0:
            raise ValueError("max_prompt_reminders must be greater than or equal to 0")
        if max_prompt_reminders == 0:
            return []

    reminders_with_rank: List[tuple[int, int, PromptReminder]] = []
    seen_terms = set()

    for index, rule in enumerate(rules):
        if not rule.enabled:
            continue
        if rule.profiles and active_profile not in rule.profiles:
            continue
        if not _rule_matches(rule, original_query, processed_query, term_records, ambiguous_terms):
            continue
        if rule.term in seen_terms:
            continue
        seen_terms.add(rule.term)
        prompt_reminder: PromptReminder = {
            "type": rule.type,
            "term": rule.term,
            "canonical_name": rule.canonical_name,
            "message": rule.message,
            "confusable_with": list(_dedupe_preserve_order(rule.confusable_with)),
        }
        reminders_with_rank.append((rule.priority, index, prompt_reminder))

    reminders_with_rank.sort(key=lambda item: (-item[0], item[1]))
    selected = [item[2] for item in reminders_with_rank]
    if max_prompt_reminders is not None:
        selected = selected[:max_prompt_reminders]
    return selected


def attach_prompt_reminders(
    result: PreprocessResult,
    reminder_config: dict,
    context: Optional[dict] = None,
    max_prompt_reminders: Optional[int] = None,
) -> PromptReminderResult:
    merged = dict(result)
    merged["prompt_reminders"] = build_prompt_reminders(
        result,
        reminder_config,
        context=context,
        max_prompt_reminders=max_prompt_reminders,
    )
    return merged  # type: ignore[return-value]


def render_prompt_reminders(reminders: Sequence[PromptReminder]) -> str:
    if not reminders:
        return ""

    lines = ["[Reminder]"]
    for reminder in reminders:
        message = reminder.get("message", "").strip()
        if message:
            lines.append(f"- {message}")
    return "\n".join(lines) if len(lines) > 1 else ""


def _parse_prompt_reminder_rules(config: dict) -> List[_PromptReminderRule]:
    if not isinstance(config, dict):
        raise ConfigurationError("prompt reminder config must be an object")

    schema_version = config.get("schema_version")
    if not isinstance(schema_version, int):
        raise ConfigurationError("prompt reminder config must define integer schema_version")
    if schema_version != SUPPORTED_SCHEMA_VERSION:
        raise ConfigurationError(
            f"unsupported prompt reminder config schema_version: {schema_version}, expected {SUPPORTED_SCHEMA_VERSION}"
        )

    raw_rules = config.get("reminder_rules")
    if not isinstance(raw_rules, list):
        raise ConfigurationError("prompt reminder config must contain a list field: reminder_rules")

    parsed_rules: List[_PromptReminderRule] = []
    for index, item in enumerate(raw_rules):
        if not isinstance(item, dict):
            raise ConfigurationError(f"reminder_rules[{index}] must be an object")

        rule_type = _require_non_empty_string(item.get("type"), f"reminder_rules[{index}].type")
        term = _require_non_empty_string(item.get("term"), f"reminder_rules[{index}].term")
        canonical_name = _require_non_empty_string(
            item.get("canonical_name"), f"reminder_rules[{index}].canonical_name"
        )
        message = _require_non_empty_string(item.get("message"), f"reminder_rules[{index}].message")
        confusable_with = _parse_string_list(
            item.get("confusable_with"), f"reminder_rules[{index}].confusable_with", required=True
        )
        aliases = _parse_string_list(item.get("aliases", []), f"reminder_rules[{index}].aliases")
        profiles = tuple(
            value.strip()
            for value in _parse_string_list(item.get("profiles", []), f"reminder_rules[{index}].profiles")
        )
        priority = _parse_optional_int(item.get("priority", 0), f"reminder_rules[{index}].priority")

        parsed_rules.append(
            _PromptReminderRule(
                type=rule_type.strip(),
                term=term.strip(),
                canonical_name=canonical_name.strip(),
                message=message.strip(),
                confusable_with=tuple(value.strip() for value in confusable_with),
                priority=priority,
                aliases=tuple(value.strip() for value in aliases),
                profiles=profiles,
                enabled=bool(item.get("enabled", True)),
            )
        )

    return parsed_rules


def _rule_matches(
    rule: _PromptReminderRule,
    original_query: str,
    processed_query: str,
    term_records: object,
    ambiguous_terms: object,
) -> bool:
    terms_to_match = (rule.term, rule.canonical_name, *rule.aliases)
    normalized_terms = tuple(term for term in terms_to_match if term)

    if any(term in original_query for term in normalized_terms):
        return True
    if any(term in processed_query for term in normalized_terms):
        return True

    if isinstance(term_records, list):
        for record in term_records:
            if not isinstance(record, dict):
                continue
            source = str(record.get("source", ""))
            target = str(record.get("target", ""))
            if source in normalized_terms or target in normalized_terms:
                return True

    if isinstance(ambiguous_terms, list):
        for ambiguous in ambiguous_terms:
            if not isinstance(ambiguous, dict):
                continue
            source = str(ambiguous.get("source", ""))
            if source in normalized_terms:
                return True
            candidates = ambiguous.get("candidates", [])
            if not isinstance(candidates, list):
                continue
            for candidate in candidates:
                if not isinstance(candidate, dict):
                    continue
                target = str(candidate.get("target", ""))
                if target in normalized_terms:
                    return True

    return False


def _resolve_active_profile(context: Optional[dict]) -> Optional[str]:
    if not isinstance(context, dict):
        return None
    for key in ("profile", "profile_name"):
        value = context.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def _dedupe_preserve_order(values: Sequence[str]) -> List[str]:
    deduped: List[str] = []
    seen = set()
    for value in values:
        if value in seen:
            continue
        seen.add(value)
        deduped.append(value)
    return deduped


def _require_non_empty_string(value: object, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ConfigurationError(f"{label} must be a non-empty string")
    return value


def _parse_string_list(value: object, label: str, required: bool = False) -> List[str]:
    if value is None:
        if required:
            raise ConfigurationError(f"{label} must be a list of non-empty strings")
        return []
    if not isinstance(value, list):
        raise ConfigurationError(f"{label} must be a list of non-empty strings")

    parsed: List[str] = []
    for index, item in enumerate(value):
        if not isinstance(item, str) or not item.strip():
            raise ConfigurationError(f"{label}[{index}] must be a non-empty string")
        parsed.append(item)
    return parsed


def _parse_optional_int(value: object, label: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ConfigurationError(f"{label} must be an integer")
    return value
