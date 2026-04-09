"""Rule-based enterprise query preprocessor.

This module keeps the public API small while splitting responsibilities internally:
1. Configuration loading and validation.
2. Rule registry construction and compilation.
3. Query processing pipeline.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Callable, List, Optional, Pattern, Protocol, Sequence, Tuple, TypedDict

if TYPE_CHECKING:
    from .profile_repository import ConfigProfileRepository, ProfileResolver


SUPPORTED_SCHEMA_VERSION = 1

_ENHANCEMENT_PRESET_DEFAULTS = {
    "inline": {
        "label": "术语映射",
        "prefix": "【",
        "suffix": "】",
        "label_separator": "：",
        "item_separator": "，",
        "item_template": "{source}={target}",
        "before_items_newline": False,
    },
    "single_line": {
        "label": "术语映射",
        "prefix": "【",
        "suffix": "】",
        "label_separator": "：",
        "item_separator": "；",
        "item_template": "{source}={target}",
        "before_items_newline": False,
    },
    "multiline": {
        "label": "术语映射",
        "prefix": "【",
        "suffix": "】",
        "label_separator": "：",
        "item_separator": "\n",
        "item_template": "- {source} => {target}",
        "before_items_newline": True,
    },
    "bullet_list": {
        "label": "术语映射",
        "prefix": "【",
        "suffix": "】",
        "label_separator": "：",
        "item_separator": "\n",
        "item_template": "- {source} => {target}",
        "before_items_newline": True,
    },
    "compact": {
        "label": "",
        "prefix": "【",
        "suffix": "】",
        "label_separator": "",
        "item_separator": "；",
        "item_template": "{source}={target}",
        "before_items_newline": False,
    },
}


@dataclass(frozen=True)
class _EntityRule:
    name: str
    regex: str
    enabled: bool = True
    priority: int = 0
    boundary_mode: str = "none"
    negative_keywords: Tuple[str, ...] = ()


@dataclass(frozen=True)
class _TermMapping:
    source: str
    target: str
    remark: str = ""
    scope: str = "global"
    priority: int = 0
    enabled: bool = True


@dataclass(frozen=True)
class _EntityMatch:
    start: int
    end: int
    text: str
    rule: _EntityRule
    priority: int = 0


@dataclass(frozen=True)
class _TermMatch:
    start: int
    end: int
    text: str
    mapping: _TermMapping


@dataclass(frozen=True)
class _ResolvedTermMatch:
    start: int
    end: int
    text: str
    mapping: _TermMapping
    scope_rank: int


@dataclass(frozen=True)
class _Segment:
    text: str
    protected: bool = False


@dataclass(frozen=True)
class _EnhancementConfig:
    label: str
    style: str
    prefix: str
    suffix: str
    label_separator: str
    item_separator: str
    item_template: str
    before_items_newline: bool


class EntityRecord(TypedDict):
    text: str
    entity_type: str
    start: int
    end: int
    rule_name: str


class TermRecord(TypedDict):
    source: str
    target: str


class AmbiguousCandidateRecord(TypedDict):
    target: str
    scope: str
    priority: int


class AmbiguousTermRecord(TypedDict):
    source: str
    matched_scope: Optional[str]
    candidates: List[AmbiguousCandidateRecord]


class AmbiguityDecisionRecord(TypedDict, total=False):
    source: str
    action: str
    target: str
    reason: str


class PreprocessResult(TypedDict):
    original_query: str
    processed_query: str
    recognized_entities: List[EntityRecord]
    term_records: List[TermRecord]
    ambiguous_terms: List[AmbiguousTermRecord]
    ambiguity_decisions: List[AmbiguityDecisionRecord]


class ConfigurationError(ValueError):
    """Raised when preprocessing configuration is missing or malformed."""


AmbiguityResolver = Callable[[AmbiguousTermRecord, Optional[dict]], Optional[dict]]


class EntityDetectionStrategy(Protocol):
    """Optional extension point for custom entity detection."""

    priority: int

    def detect(self, query: str, context: Optional[dict] = None) -> Sequence[EntityRecord]:
        """Return candidate entity records detected in `query`."""


class EnterpriseQueryPreprocessor:
    """Enterprise query preprocessing entry point."""

    def __init__(
        self,
        regex_config_path: str,
        term_config_path: str,
        enhance_config_path: str,
        entity_detection_strategies: Optional[Sequence[EntityDetectionStrategy]] = None,
    ):
        self._profile_repository = None
        self._profile_resolver = None
        self._entity_detection_strategies = self._normalize_entity_detection_strategies(
            entity_detection_strategies
        )
        registry = _ConfigurationLoader.load_from_paths(
            regex_config_path,
            term_config_path,
            enhance_config_path,
        )
        self._pipeline = _PreprocessPipeline(registry, self._entity_detection_strategies)

    @classmethod
    def from_config_dicts(
        cls,
        regex_config: dict,
        term_config: dict,
        enhance_config: dict,
        entity_detection_strategies: Optional[Sequence[EntityDetectionStrategy]] = None,
    ) -> "EnterpriseQueryPreprocessor":
        """Build a preprocessor directly from loaded configuration dictionaries."""

        instance = cls.__new__(cls)
        instance._entity_detection_strategies = cls._normalize_entity_detection_strategies(
            entity_detection_strategies
        )
        instance._pipeline = _PreprocessPipeline(
            _RuleRegistry.from_configs(regex_config, term_config, enhance_config),
            instance._entity_detection_strategies,
        )
        instance._profile_repository = None
        instance._profile_resolver = None
        return instance

    @classmethod
    def from_profile_repository(
        cls,
        repository: "ConfigProfileRepository",
        profile_resolver: Optional["ProfileResolver"] = None,
        entity_detection_strategies: Optional[Sequence[EntityDetectionStrategy]] = None,
    ) -> "EnterpriseQueryPreprocessor":
        """Build a preprocessor that resolves runtime profiles from a repository."""

        instance = cls.__new__(cls)
        instance._pipeline = None
        instance._profile_repository = repository
        instance._profile_resolver = profile_resolver
        instance._entity_detection_strategies = cls._normalize_entity_detection_strategies(
            entity_detection_strategies
        )
        return instance

    @classmethod
    def from_profile_configs(
        cls,
        regex_config: dict,
        term_config: dict,
        enhance_config: dict,
        profile_name: str = "default",
        scope_chain: Optional[Tuple[str, ...]] = None,
        profile_resolver=None,
        entity_detection_strategies: Optional[Sequence[EntityDetectionStrategy]] = None,
    ) -> "EnterpriseQueryPreprocessor":
        """Build a profile-based preprocessor from a single config bundle."""

        from .profile_repository import ConfigProfileRepository

        repository = ConfigProfileRepository.from_single_configs(
            regex_config=regex_config,
            term_config=term_config,
            enhance_config=enhance_config,
            profile_name=profile_name,
            scope_chain=scope_chain,
        )
        return cls.from_profile_repository(
            repository,
            profile_resolver=profile_resolver,
            entity_detection_strategies=entity_detection_strategies,
        )

    def process(
        self,
        query: str,
        context: Optional[dict] = None,
        mode: str = "full",
        ambiguity_resolver: Optional[AmbiguityResolver] = None,
        include_prompt_reminders: bool = False,
        reminder_config: Optional[dict] = None,
        max_prompt_reminders: Optional[int] = None,
    ) -> PreprocessResult:
        if context is not None and not isinstance(context, dict):
            raise TypeError("context must be a dictionary or None")
        if self._profile_repository is not None:
            runtime = self._profile_repository.resolve(
                context=context,
                resolver=self._profile_resolver,
            )
            effective_context = dict(context or {})
            effective_context.setdefault("profile", runtime.profile_name)
            effective_context.setdefault("scope_chain", list(runtime.scope_chain))
            result = _PreprocessPipeline(runtime.registry, self._entity_detection_strategies).process(
                query,
                context=effective_context,
                mode=mode,
                ambiguity_resolver=ambiguity_resolver,
            )
            if include_prompt_reminders:
                from .prompt_reminder import attach_prompt_reminders

                effective_reminder_config = reminder_config or runtime.prompt_reminder_config

                return attach_prompt_reminders(
                    result,
                    effective_reminder_config,
                    context=effective_context,
                    max_prompt_reminders=max_prompt_reminders,
                )
            return result

        result = self._pipeline.process(
            query,
            context=context,
            mode=mode,
            ambiguity_resolver=ambiguity_resolver,
        )
        if include_prompt_reminders:
            if reminder_config is None:
                raise ValueError("reminder_config is required when no profile repository is configured")
            from .prompt_reminder import attach_prompt_reminders

            return attach_prompt_reminders(
                result,
                reminder_config,
                context=context,
                max_prompt_reminders=max_prompt_reminders,
            )
        return result

    def build_prompt_reminders(
        self,
        result: PreprocessResult,
        context: Optional[dict] = None,
        reminder_config: Optional[dict] = None,
        max_prompt_reminders: Optional[int] = None,
    ) -> List[dict]:
        if context is not None and not isinstance(context, dict):
            raise TypeError("context must be a dictionary or None")

        from .prompt_reminder import build_prompt_reminders

        effective_context = dict(context or {})
        effective_config = reminder_config
        if effective_config is None:
            if self._profile_repository is None:
                raise ValueError("reminder_config is required when no profile repository is configured")
            runtime = self._profile_repository.resolve(
                context=context,
                resolver=self._profile_resolver,
            )
            effective_context.setdefault("profile", runtime.profile_name)
            effective_context.setdefault("scope_chain", list(runtime.scope_chain))
            effective_config = runtime.prompt_reminder_config

        return build_prompt_reminders(
            result,
            effective_config,
            context=effective_context or context,
            max_prompt_reminders=max_prompt_reminders,
        )

    def attach_prompt_reminders(
        self,
        result: PreprocessResult,
        context: Optional[dict] = None,
        reminder_config: Optional[dict] = None,
        max_prompt_reminders: Optional[int] = None,
    ) -> dict:
        from .prompt_reminder import attach_prompt_reminders

        effective_context = dict(context or {}) if isinstance(context, dict) else context
        effective_config = reminder_config
        if effective_config is None:
            if self._profile_repository is None:
                raise ValueError("reminder_config is required when no profile repository is configured")
            runtime = self._profile_repository.resolve(
                context=context,
                resolver=self._profile_resolver,
            )
            effective_context = dict(context or {})
            effective_context.setdefault("profile", runtime.profile_name)
            effective_context.setdefault("scope_chain", list(runtime.scope_chain))
            effective_config = runtime.prompt_reminder_config

        return attach_prompt_reminders(
            result,
            effective_config,
            context=effective_context,
            max_prompt_reminders=max_prompt_reminders,
        )

    @staticmethod
    def _normalize_entity_detection_strategies(
        entity_detection_strategies: Optional[Sequence[EntityDetectionStrategy]],
    ) -> Tuple[EntityDetectionStrategy, ...]:
        if entity_detection_strategies is None:
            return ()
        if isinstance(entity_detection_strategies, (str, bytes)):
            raise TypeError("entity_detection_strategies must be a sequence of strategy objects or None")

        strategies: List[EntityDetectionStrategy] = []
        for index, strategy in enumerate(entity_detection_strategies):
            detect = getattr(strategy, "detect", None)
            if not callable(detect):
                raise TypeError(
                    f"entity_detection_strategies[{index}] must define a callable detect(query, context=None)"
                )
            strategies.append(strategy)
        return tuple(strategies)


class _ConfigurationLoader:
    """Load raw configuration files from disk."""

    @staticmethod
    def load_from_paths(
        regex_config_path: str,
        term_config_path: str,
        enhance_config_path: str,
    ) -> "_RuleRegistry":
        regex_config = _ConfigurationLoader._load_json(Path(regex_config_path))
        term_config = _ConfigurationLoader._load_json(Path(term_config_path))
        enhance_config = _ConfigurationLoader._load_json(Path(enhance_config_path))
        return _RuleRegistry.from_configs(regex_config, term_config, enhance_config)

    @staticmethod
    def _load_json(path: Path) -> dict:
        try:
            with path.open("r", encoding="utf-8") as handle:
                return json.load(handle)
        except FileNotFoundError as exc:
            raise ConfigurationError(f"configuration file not found: {path}") from exc
        except json.JSONDecodeError as exc:
            raise ConfigurationError(f"invalid JSON in configuration file: {path}") from exc


class _RuleRegistry:
    """Hold compiled rules and the logic needed by the pipeline."""

    def __init__(
        self,
        entity_rules: Sequence[_EntityRule],
        term_mappings: Sequence[_TermMapping],
        enhancement: _EnhancementConfig,
    ):
        self._entity_rules = tuple(entity_rules)
        self._term_mappings = tuple(term_mappings)
        self._enhancement = enhancement
        self._compiled_entity_rules: Tuple[Tuple[_EntityRule, Pattern[str]], ...] = tuple(
            (rule, re.compile(rule.regex)) for rule in self._entity_rules if rule.enabled
        )
        self._compiled_term_mappings: Tuple[_TermMapping, ...] = tuple(
            sorted(
                (mapping for mapping in self._term_mappings if mapping.enabled),
                key=lambda item: len(item.source),
                reverse=True,
            )
        )

    @property
    def enhancement(self) -> _EnhancementConfig:
        return self._enhancement

    @classmethod
    def from_configs(
        cls,
        regex_config: dict,
        term_config: dict,
        enhance_config: dict,
    ) -> "_RuleRegistry":
        _validate_schema_version(regex_config, "regex config")
        _validate_schema_version(term_config, "term config")
        _validate_schema_version(enhance_config, "enhance config")
        entity_rules = cls._parse_entity_rules(regex_config)
        term_mappings = cls._parse_term_mappings(term_config)
        enhancement = cls._parse_enhancement_config(enhance_config)
        return cls(entity_rules, term_mappings, enhancement)

    def extract_entities(
        self,
        query: str,
        context: Optional[dict] = None,
        entity_detection_strategies: Sequence[EntityDetectionStrategy] = (),
    ) -> Tuple[List[EntityRecord], List[_Segment]]:
        candidates = self._collect_entity_candidates(query)
        candidates.extend(self._collect_strategy_candidates(query, context, entity_detection_strategies))
        filtered_candidates = self._filter_entity_candidates(candidates, query)
        selected = self._select_non_overlapping(filtered_candidates)
        if not selected:
            return [], [_Segment(query)]

        return self._build_entity_result(query, selected)

    def _collect_entity_candidates(self, query: str) -> List[_EntityMatch]:
        candidates: List[_EntityMatch] = []
        for rule, pattern in self._compiled_entity_rules:
            for match in pattern.finditer(query):
                candidates.append(
                    _EntityMatch(
                        start=match.start(),
                        end=match.end(),
                        text=match.group(0),
                        rule=rule,
                        priority=rule.priority,
                    )
                )
        return candidates

    def _collect_strategy_candidates(
        self,
        query: str,
        context: Optional[dict],
        entity_detection_strategies: Sequence[EntityDetectionStrategy],
    ) -> List[_EntityMatch]:
        candidates: List[_EntityMatch] = []
        for strategy_index, strategy in enumerate(entity_detection_strategies):
            strategy_priority = getattr(strategy, "priority", 0)
            detected_entities = strategy.detect(query, context)
            if not detected_entities:
                continue
            if isinstance(detected_entities, (str, bytes)):
                raise ConfigurationError(
                    f"entity_detection_strategies[{strategy_index}].detect() must return a sequence of entity records"
                )

            for entity_index, entity in enumerate(detected_entities):
                candidates.append(
                    self._coerce_strategy_entity(
                        entity,
                        query=query,
                        strategy_index=strategy_index,
                        entity_index=entity_index,
                        strategy_priority=strategy_priority,
                    )
                )
        return candidates

    @staticmethod
    def _coerce_strategy_entity(
        entity: object,
        *,
        query: str,
        strategy_index: int,
        entity_index: int,
        strategy_priority: int,
    ) -> _EntityMatch:
        if not isinstance(entity, dict):
            raise ConfigurationError(
                f"entity_detection_strategies[{strategy_index}].detect() returned a non-object entity at index {entity_index}"
            )

        text = entity.get("text")
        entity_type = entity.get("entity_type")
        start = entity.get("start")
        end = entity.get("end")
        rule_name = entity.get("rule_name", entity_type)

        if not isinstance(text, str) or not text:
            raise ConfigurationError(
                f"entity_detection_strategies[{strategy_index}].detect() returned an invalid text field at index {entity_index}"
            )
        if not isinstance(entity_type, str) or not entity_type:
            raise ConfigurationError(
                f"entity_detection_strategies[{strategy_index}].detect() returned an invalid entity_type field at index {entity_index}"
            )
        if not isinstance(rule_name, str) or not rule_name:
            raise ConfigurationError(
                f"entity_detection_strategies[{strategy_index}].detect() returned an invalid rule_name field at index {entity_index}"
            )
        if isinstance(start, bool) or not isinstance(start, int):
            raise ConfigurationError(
                f"entity_detection_strategies[{strategy_index}].detect() returned an invalid start field at index {entity_index}"
            )
        if isinstance(end, bool) or not isinstance(end, int):
            raise ConfigurationError(
                f"entity_detection_strategies[{strategy_index}].detect() returned an invalid end field at index {entity_index}"
            )
        if start < 0 or end < start or end > len(query):
            raise ConfigurationError(
                f"entity_detection_strategies[{strategy_index}].detect() returned an out-of-range span at index {entity_index}"
            )
        if query[start:end] != text:
            raise ConfigurationError(
                f"entity_detection_strategies[{strategy_index}].detect() returned text that does not match the query span at index {entity_index}"
            )

        priority = entity.get("priority", strategy_priority)
        if isinstance(priority, bool) or not isinstance(priority, int):
            raise ConfigurationError(
                f"entity_detection_strategies[{strategy_index}].detect() returned an invalid priority at index {entity_index}"
            )

        synthetic_rule = _EntityRule(
            name=rule_name,
            regex="",
            enabled=True,
            priority=priority,
            boundary_mode="none",
            negative_keywords=(),
        )
        return _EntityMatch(
            start=start,
            end=end,
            text=text,
            rule=synthetic_rule,
            priority=priority,
        )

    def _filter_entity_candidates(
        self,
        candidates: Sequence[_EntityMatch],
        query: str,
    ) -> List[_EntityMatch]:
        filtered: List[_EntityMatch] = []
        for candidate in candidates:
            if not self._passes_boundary_check(candidate, query):
                continue
            if not self._passes_negative_context_check(candidate, query):
                continue
            filtered.append(candidate)
        return filtered

    @staticmethod
    def _passes_boundary_check(candidate: _EntityMatch, query: str) -> bool:
        mode = candidate.rule.boundary_mode
        left_char = query[candidate.start - 1] if candidate.start > 0 else ""
        right_char = query[candidate.end] if candidate.end < len(query) else ""

        if mode == "digit":
            return not left_char.isdigit() and not right_char.isdigit()

        if mode == "word":
            return not _RuleRegistry._is_ascii_word_char(left_char) and not _RuleRegistry._is_ascii_word_char(
                right_char
            )

        return True

    @staticmethod
    def _passes_negative_context_check(candidate: _EntityMatch, query: str) -> bool:
        negative_keywords = candidate.rule.negative_keywords
        if not negative_keywords:
            return True

        window_start = max(0, candidate.start - 6)
        window_end = min(len(query), candidate.end + 6)
        context_window = query[window_start:window_end]
        return not any(keyword in context_window for keyword in negative_keywords)

    @staticmethod
    def _is_ascii_word_char(value: str) -> bool:
        return bool(value) and (value.isascii() and (value.isalnum() or value == "_"))

    @staticmethod
    def _build_entity_result(query: str, selected: Sequence[_EntityMatch]) -> Tuple[List[EntityRecord], List[_Segment]]:
        selected.sort(key=lambda item: (item.start, item.end))
        entities: List[EntityRecord] = []
        segments: List[_Segment] = []
        cursor = 0

        for candidate in selected:
            if candidate.start > cursor:
                segments.append(_Segment(query[cursor:candidate.start]))
            segments.append(_Segment(candidate.text, protected=True))
            entities.append(
                EntityRecord(
                    text=candidate.text,
                    entity_type=candidate.rule.name,
                    start=candidate.start,
                    end=candidate.end,
                    rule_name=candidate.rule.name,
                )
            )
            cursor = candidate.end

        if cursor < len(query):
            segments.append(_Segment(query[cursor:]))

        return entities, segments

    def replace_terms(
        self,
        segments: Sequence[_Segment],
        context: Optional[dict] = None,
        ambiguity_resolver: Optional[AmbiguityResolver] = None,
    ) -> Tuple[List[_Segment], List[TermRecord], List[AmbiguousTermRecord], List[AmbiguityDecisionRecord]]:
        processed_segments: List[_Segment] = []
        term_records: List[TermRecord] = []
        ambiguous_terms: List[AmbiguousTermRecord] = []
        ambiguity_decisions: List[AmbiguityDecisionRecord] = []

        for segment in segments:
            if segment.protected:
                processed_segments.append(segment)
                continue

            replaced_text, records, ambiguous, decisions = self._replace_terms_in_text(
                segment.text,
                context=context,
                ambiguity_resolver=ambiguity_resolver,
            )
            processed_segments.append(_Segment(replaced_text))
            term_records.extend(records)
            ambiguous_terms.extend(ambiguous)
            ambiguity_decisions.extend(decisions)

        return processed_segments, term_records, ambiguous_terms, ambiguity_decisions

    def render_enhancement(self, term_records: Sequence[TermRecord]) -> str:
        if not term_records:
            return ""

        items = self._render_enhancement_items(term_records)
        if not items:
            return ""

        body = self._enhancement.item_separator.join(items)
        header = ""
        if self._enhancement.label:
            header = f"{self._enhancement.prefix}{self._enhancement.label}{self._enhancement.label_separator}"
        else:
            header = self._enhancement.prefix

        if self._enhancement.before_items_newline and self._enhancement.label:
            return f"{header}\n{body}{self._enhancement.suffix}"

        return (
            f"{header}{body}{self._enhancement.suffix}"
        )

    def _replace_terms_in_text(
        self,
        text: str,
        context: Optional[dict] = None,
        ambiguity_resolver: Optional[AmbiguityResolver] = None,
    ) -> Tuple[str, List[TermRecord], List[AmbiguousTermRecord], List[AmbiguityDecisionRecord]]:
        raw_candidates: List[_TermMatch] = []
        scope_chain = self._resolve_scope_chain(context)

        for mapping in self._compiled_term_mappings:
            if not mapping.enabled:
                continue

            for match in re.finditer(re.escape(mapping.source), text):
                raw_candidates.append(
                    _TermMatch(
                        start=match.start(),
                        end=match.end(),
                        text=match.group(0),
                        mapping=mapping,
                    )
                )

        if not raw_candidates:
            return text, [], [], []

        resolved_candidates: List[_ResolvedTermMatch] = []
        ambiguous_terms: List[AmbiguousTermRecord] = []
        ambiguity_decisions: List[AmbiguityDecisionRecord] = []

        for _, group in self._group_term_candidates(raw_candidates):
            resolved = self._resolve_term_group(group, scope_chain)
            if resolved is None:
                ambiguous_record = self._build_ambiguous_term_record(group, scope_chain)
                if ambiguity_resolver is not None:
                    decision = ambiguity_resolver(ambiguous_record, context)
                    normalized_decision = self._normalize_ambiguity_decision(
                        decision,
                        ambiguous_record,
                        group,
                        scope_chain,
                    )
                    if normalized_decision is not None:
                        ambiguity_decisions.append(normalized_decision)
                        if normalized_decision["action"] == "replace":
                            resolved_candidate = self._resolve_group_by_target(
                                group,
                                normalized_decision["target"],
                                scope_chain,
                            )
                            if resolved_candidate is not None:
                                resolved_candidates.append(resolved_candidate)
                                continue
                ambiguous_terms.append(ambiguous_record)
                continue
            resolved_candidates.append(resolved)

        selected = self._select_non_overlapping_term_candidates(resolved_candidates)
        if not selected:
            return text, [], ambiguous_terms, ambiguity_decisions

        selected.sort(key=lambda item: (item.start, item.end))
        pieces: List[str] = []
        cursor = 0
        records: List[TermRecord] = []

        for candidate in selected:
            pieces.append(text[cursor:candidate.start])
            pieces.append(candidate.mapping.target)
            cursor = candidate.end
            records.append({"source": candidate.mapping.source, "target": candidate.mapping.target})

        pieces.append(text[cursor:])
        return "".join(pieces), records, ambiguous_terms, ambiguity_decisions

    def _render_enhancement_items(self, term_records: Sequence[TermRecord]) -> List[str]:
        seen = set()
        rendered: List[str] = []

        for record in term_records:
            key = (record["source"], record["target"])
            if key in seen:
                continue
            seen.add(key)
            rendered.append(
                self._enhancement.item_template.format(source=record["source"], target=record["target"])
            )

        return rendered

    @staticmethod
    def _select_non_overlapping(candidates: Sequence[_EntityMatch]) -> List[_EntityMatch]:
        selected: List[_EntityMatch] = []
        occupied: List[Tuple[int, int]] = []

        for candidate in sorted(
            candidates,
            key=lambda item: (item.start, -item.priority, -(item.end - item.start), item.text),
        ):
            if any(not (candidate.end <= start or candidate.start >= end) for start, end in occupied):
                continue
            selected.append(candidate)
            occupied.append((candidate.start, candidate.end))

        return selected

    @staticmethod
    def _select_non_overlapping_term_candidates(
        candidates: Sequence["_ResolvedTermMatch"],
    ) -> List["_ResolvedTermMatch"]:
        selected: List[_ResolvedTermMatch] = []
        occupied: List[Tuple[int, int]] = []

        for candidate in sorted(
            candidates,
            key=lambda item: (
                item.start,
                -(item.end - item.start),
                -item.scope_rank,
                -item.mapping.priority,
                item.text,
            ),
        ):
            if any(not (candidate.end <= start or candidate.start >= end) for start, end in occupied):
                continue
            selected.append(candidate)
            occupied.append((candidate.start, candidate.end))

        return selected

    @staticmethod
    def _group_term_candidates(
        candidates: Sequence[_TermMatch],
    ) -> List[Tuple[Tuple[int, int, str], List[_TermMatch]]]:
        grouped: dict = {}
        order: List[Tuple[int, int, str]] = []
        for candidate in candidates:
            key = (candidate.start, candidate.end, candidate.text)
            if key not in grouped:
                grouped[key] = []
                order.append(key)
            grouped[key].append(candidate)
        return [(key, grouped[key]) for key in order]

    def _resolve_term_group(
        self,
        group: Sequence[_TermMatch],
        scope_chain: Sequence[str],
    ) -> Optional["_ResolvedTermMatch"]:
        scored: List[_ResolvedTermMatch] = [
            _ResolvedTermMatch(
                start=candidate.start,
                end=candidate.end,
                text=candidate.text,
                mapping=candidate.mapping,
                scope_rank=self._scope_rank(candidate.mapping.scope, scope_chain),
            )
            for candidate in group
        ]

        if not scored:
            return None

        scored.sort(
            key=lambda item: (
                item.scope_rank,
                item.mapping.priority,
                len(item.mapping.source),
            ),
            reverse=True,
        )
        top_score = (
            scored[0].scope_rank,
            scored[0].mapping.priority,
            len(scored[0].mapping.source),
        )
        winners = [
            item
            for item in scored
            if (
                item.scope_rank,
                item.mapping.priority,
                len(item.mapping.source),
            )
            == top_score
        ]
        if len(winners) != 1:
            return None
        return winners[0]

    @staticmethod
    def _build_ambiguous_term_record(
        group: Sequence[_TermMatch],
        scope_chain: Sequence[str],
    ) -> AmbiguousTermRecord:
        candidates: List[AmbiguousCandidateRecord] = []
        for candidate in sorted(
            group,
            key=lambda item: (
                _RuleRegistry._scope_rank(item.mapping.scope, scope_chain),
                item.mapping.priority,
                len(item.mapping.source),
                item.mapping.target,
            ),
            reverse=True,
        ):
            candidates.append(
                {
                    "target": candidate.mapping.target,
                    "scope": candidate.mapping.scope,
                    "priority": candidate.mapping.priority,
                }
            )

        matched_scope = None
        if len(candidates) == 1:
            matched_scope = candidates[0]["scope"]

        return {
            "source": group[0].text,
            "matched_scope": matched_scope,
            "candidates": candidates,
        }

    @staticmethod
    def _normalize_ambiguity_decision(
        decision: Optional[dict],
        ambiguous_record: AmbiguousTermRecord,
        group: Sequence[_TermMatch],
        scope_chain: Sequence[str],
    ) -> Optional[AmbiguityDecisionRecord]:
        if not isinstance(decision, dict):
            return None

        action = str(decision.get("action", "")).strip().lower()
        if action not in ("replace", "keep_original"):
            return None

        normalized: AmbiguityDecisionRecord = {
            "source": ambiguous_record["source"],
            "action": action,
        }
        reason = decision.get("reason")
        if isinstance(reason, str) and reason.strip():
            normalized["reason"] = reason.strip()

        if action == "replace":
            target = decision.get("target")
            if not isinstance(target, str) or not target.strip():
                return None
            normalized["target"] = target.strip()
        return normalized

    @staticmethod
    def _resolve_group_by_target(
        group: Sequence[_TermMatch],
        target: str,
        scope_chain: Sequence[str],
    ) -> Optional[_ResolvedTermMatch]:
        target = target.strip()
        if not target:
            return None

        matched = [
            candidate
            for candidate in group
            if candidate.mapping.target == target
        ]
        if not matched:
            return None

        matched.sort(
            key=lambda item: (
                _RuleRegistry._scope_rank(item.mapping.scope, scope_chain),
                item.mapping.priority,
                len(item.mapping.source),
            ),
            reverse=True,
        )
        candidate = matched[0]
        return _ResolvedTermMatch(
            start=candidate.start,
            end=candidate.end,
            text=candidate.text,
            mapping=candidate.mapping,
            scope_rank=_RuleRegistry._scope_rank(candidate.mapping.scope, scope_chain),
        )

    @staticmethod
    def _normalize_scope(scope: str) -> str:
        return scope.strip().lower()

    @staticmethod
    def _resolve_scope_chain(context: Optional[dict]) -> Tuple[str, ...]:
        default_chain = ("global", "domain", "profile", "local")
        if not isinstance(context, dict):
            return default_chain

        raw_chain = context.get("scope_chain")
        if raw_chain is None:
            return default_chain

        if isinstance(raw_chain, str):
            scopes = [raw_chain]
        elif isinstance(raw_chain, (list, tuple)):
            scopes = [item for item in raw_chain if isinstance(item, str) and item.strip()]
        else:
            raise ConfigurationError("context.scope_chain must be a string or a list of strings")

        normalized = tuple(_RuleRegistry._normalize_scope(scope) for scope in scopes if scope.strip())
        return normalized or default_chain

    @staticmethod
    def _scope_rank(scope: str, scope_chain: Sequence[str]) -> int:
        normalized_scope = _RuleRegistry._normalize_scope(scope)
        for index, item in enumerate(scope_chain):
            if _RuleRegistry._normalize_scope(item) == normalized_scope:
                return index
        return -1

    @staticmethod
    def _parse_entity_rules(config: dict) -> List[_EntityRule]:
        raw_rules = config.get("entity_rules")
        if not isinstance(raw_rules, list):
            raise ConfigurationError("regex config must contain a list field: entity_rules")

        parsed_rules: List[_EntityRule] = []
        for index, item in enumerate(raw_rules):
            if not isinstance(item, dict):
                raise ConfigurationError(f"entity_rules[{index}] must be an object")

            name = item.get("name")
            regex = item.get("regex")
            if not isinstance(name, str) or not name.strip():
                raise ConfigurationError(f"entity_rules[{index}].name must be a non-empty string")
            if not isinstance(regex, str) or not regex.strip():
                raise ConfigurationError(f"entity_rules[{index}].regex must be a non-empty string")

            try:
                re.compile(regex)
            except re.error as exc:
                raise ConfigurationError(f"invalid regex in entity_rules[{index}]: {regex}") from exc

            parsed_rules.append(
                _EntityRule(
                    name=name,
                    regex=regex,
                    enabled=bool(item.get("enabled", True)),
                    priority=_RuleRegistry._parse_entity_priority(item, index),
                    boundary_mode=_RuleRegistry._parse_entity_boundary_mode(item, index),
                    negative_keywords=_RuleRegistry._parse_entity_negative_keywords(item, index),
                )
            )

        return parsed_rules

    @staticmethod
    def _parse_entity_priority(item: dict, index: int) -> int:
        priority = item.get("priority", 0)
        if isinstance(priority, bool) or not isinstance(priority, int):
            raise ConfigurationError(f"entity_rules[{index}].priority must be an integer")
        return priority

    @staticmethod
    def _parse_entity_boundary_mode(item: dict, index: int) -> str:
        boundary_mode = str(item.get("boundary_mode", "none")).strip().lower() or "none"
        if boundary_mode not in ("none", "digit", "word"):
            raise ConfigurationError(
                f"entity_rules[{index}].boundary_mode must be one of: none, digit, word"
            )
        return boundary_mode

    @staticmethod
    def _parse_entity_negative_keywords(item: dict, index: int) -> Tuple[str, ...]:
        raw_keywords = item.get("negative_keywords", ())
        if raw_keywords in (None, ()):
            return ()
        if not isinstance(raw_keywords, list):
            raise ConfigurationError(f"entity_rules[{index}].negative_keywords must be a list of strings")

        keywords: List[str] = []
        for keyword_index, keyword in enumerate(raw_keywords):
            if not isinstance(keyword, str) or not keyword.strip():
                raise ConfigurationError(
                    f"entity_rules[{index}].negative_keywords[{keyword_index}] must be a non-empty string"
                )
            keywords.append(keyword.strip())
        return tuple(keywords)

    @staticmethod
    def _parse_term_mappings(config: dict) -> List[_TermMapping]:
        raw_mappings = config.get("mapping_list")
        if not isinstance(raw_mappings, list):
            raise ConfigurationError("term config must contain a list field: mapping_list")

        parsed_mappings: List[_TermMapping] = []
        for index, item in enumerate(raw_mappings):
            if not isinstance(item, dict):
                raise ConfigurationError(f"mapping_list[{index}] must be an object")

            source = item.get("source")
            target = item.get("target")
            if not isinstance(source, str) or not source.strip():
                raise ConfigurationError(f"mapping_list[{index}].source must be a non-empty string")
            if not isinstance(target, str) or not target.strip():
                raise ConfigurationError(f"mapping_list[{index}].target must be a non-empty string")

            scope = str(item.get("scope", "global")).strip() or "global"
            priority = item.get("priority", 0)
            if isinstance(priority, bool) or not isinstance(priority, int):
                raise ConfigurationError(f"mapping_list[{index}].priority must be an integer")

            parsed_mappings.append(
                _TermMapping(
                    source=source,
                    target=target,
                    remark=str(item.get("remark", "")),
                    scope=_RuleRegistry._normalize_scope(scope),
                    priority=priority,
                    enabled=bool(item.get("enabled", True)),
                )
            )

        return parsed_mappings

    @staticmethod
    def _parse_enhancement_config(config: dict) -> _EnhancementConfig:
        style = str(config.get("enhance_style", "inline"))
        if style not in _ENHANCEMENT_PRESET_DEFAULTS:
            raise ConfigurationError(
                "enhance_style must be one of: inline, single_line, multiline, bullet_list, compact"
            )

        defaults = _ENHANCEMENT_PRESET_DEFAULTS[style]
        label = str(config.get("enhance_label", defaults["label"]))
        prefix = str(config.get("enhance_prefix", defaults["prefix"]))
        suffix = str(config.get("enhance_suffix", defaults["suffix"]))
        label_separator = str(config.get("enhance_label_separator", defaults["label_separator"]))
        item_template = str(config.get("enhance_item_template", defaults["item_template"]))
        item_separator = config.get("enhance_item_separator", defaults["item_separator"])
        if not isinstance(item_separator, str) or not item_separator:
            raise ConfigurationError("enhance_item_separator must be a non-empty string")

        return _EnhancementConfig(
            label=label,
            style=style,
            prefix=prefix,
            suffix=suffix,
            label_separator=label_separator,
            item_separator=item_separator,
            item_template=item_template,
            before_items_newline=bool(config.get("enhance_before_items_newline", defaults["before_items_newline"])),
        )


class _PreprocessPipeline:
    """Orchestrate entity extraction, term replacement, and query enhancement."""

    def __init__(
        self,
        registry: _RuleRegistry,
        entity_detection_strategies: Sequence[EntityDetectionStrategy] = (),
    ):
        self._registry = registry
        self._entity_detection_strategies = tuple(entity_detection_strategies)

    def process(
        self,
        query: str,
        context: Optional[dict] = None,
        mode: str = "full",
        ambiguity_resolver: Optional[AmbiguityResolver] = None,
    ) -> PreprocessResult:
        if not isinstance(query, str):
            raise TypeError("query must be a string")
        if context is not None and not isinstance(context, dict):
            raise TypeError("context must be a dictionary or None")
        if not isinstance(mode, str):
            raise TypeError("mode must be a string")
        if mode not in ("full", "identify_only"):
            raise ValueError("mode must be one of: full, identify_only")

        if not query:
            return {
                "original_query": query,
                "processed_query": query,
                "recognized_entities": [],
                "term_records": [],
                "ambiguous_terms": [],
                "ambiguity_decisions": [],
            }

        recognized_entities, segments = self._registry.extract_entities(
            query,
            context=context,
            entity_detection_strategies=self._entity_detection_strategies,
        )

        if mode == "identify_only":
            return {
                "original_query": query,
                "processed_query": query,
                "recognized_entities": recognized_entities,
                "term_records": [],
                "ambiguous_terms": [],
                "ambiguity_decisions": [],
            }

        processed_segments, term_records, ambiguous_terms, ambiguity_decisions = self._registry.replace_terms(
            segments,
            context=context,
            ambiguity_resolver=ambiguity_resolver,
        )
        processed_query = "".join(segment.text for segment in processed_segments)

        if term_records:
            processed_query = f"{processed_query}{self._registry.render_enhancement(term_records)}"

        return {
            "original_query": query,
            "processed_query": processed_query,
            "recognized_entities": recognized_entities,
            "term_records": term_records,
            "ambiguous_terms": ambiguous_terms,
            "ambiguity_decisions": ambiguity_decisions,
        }


def _validate_schema_version(config: dict, label: str) -> None:
    version = config.get("schema_version")
    if not isinstance(version, int):
        raise ConfigurationError(f"{label} must define integer schema_version")
    if version != SUPPORTED_SCHEMA_VERSION:
        raise ConfigurationError(
            f"unsupported {label} schema_version: {version}, expected {SUPPORTED_SCHEMA_VERSION}"
        )
