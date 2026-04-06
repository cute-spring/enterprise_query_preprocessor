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
from typing import List, Pattern, Sequence, Tuple, TypedDict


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


@dataclass(frozen=True)
class _TermMapping:
    source: str
    target: str
    remark: str = ""


@dataclass(frozen=True)
class _EntityMatch:
    start: int
    end: int
    text: str
    rule: _EntityRule


@dataclass(frozen=True)
class _TermMatch:
    start: int
    end: int
    text: str
    mapping: _TermMapping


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


class PreprocessResult(TypedDict):
    original_query: str
    processed_query: str
    recognized_entities: List[EntityRecord]
    term_records: List[TermRecord]


class ConfigurationError(ValueError):
    """Raised when preprocessing configuration is missing or malformed."""


class EnterpriseQueryPreprocessor:
    """Enterprise query preprocessing entry point."""

    def __init__(
        self,
        regex_config_path: str,
        term_config_path: str,
        enhance_config_path: str,
    ):
        registry = _ConfigurationLoader.load_from_paths(
            regex_config_path,
            term_config_path,
            enhance_config_path,
        )
        self._pipeline = _PreprocessPipeline(registry)

    @classmethod
    def from_config_dicts(
        cls,
        regex_config: dict,
        term_config: dict,
        enhance_config: dict,
    ) -> "EnterpriseQueryPreprocessor":
        """Build a preprocessor directly from loaded configuration dictionaries."""

        instance = cls.__new__(cls)
        instance._pipeline = _PreprocessPipeline(
            _RuleRegistry.from_configs(regex_config, term_config, enhance_config)
        )
        return instance

    def process(self, query: str) -> PreprocessResult:
        return self._pipeline.process(query)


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
            sorted(self._term_mappings, key=lambda item: len(item.source), reverse=True)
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

    def extract_entities(self, query: str) -> Tuple[List[EntityRecord], List[_Segment]]:
        candidates: List[_EntityMatch] = []
        for rule, pattern in self._compiled_entity_rules:
            for match in pattern.finditer(query):
                candidates.append(
                    _EntityMatch(
                        start=match.start(),
                        end=match.end(),
                        text=match.group(0),
                        rule=rule,
                    )
                )

        selected = self._select_non_overlapping(candidates)
        if not selected:
            return [], [_Segment(query)]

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

    def replace_terms(self, segments: Sequence[_Segment]) -> Tuple[List[_Segment], List[TermRecord]]:
        processed_segments: List[_Segment] = []
        term_records: List[TermRecord] = []

        for segment in segments:
            if segment.protected:
                processed_segments.append(segment)
                continue

            replaced_text, records = self._replace_terms_in_text(segment.text)
            processed_segments.append(_Segment(replaced_text))
            term_records.extend(records)

        return processed_segments, term_records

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

    def _replace_terms_in_text(self, text: str) -> Tuple[str, List[TermRecord]]:
        candidates: List[_TermMatch] = []
        for mapping in self._compiled_term_mappings:
            for match in re.finditer(re.escape(mapping.source), text):
                candidates.append(
                    _TermMatch(
                        start=match.start(),
                        end=match.end(),
                        text=match.group(0),
                        mapping=mapping,
                    )
                )

        selected = self._select_non_overlapping(candidates)
        if not selected:
            return text, []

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
        return "".join(pieces), records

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
            key=lambda item: (item.start, -(item.end - item.start), item.text),
        ):
            if any(not (candidate.end <= start or candidate.start >= end) for start, end in occupied):
                continue
            selected.append(candidate)
            occupied.append((candidate.start, candidate.end))

        return selected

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
                )
            )

        return parsed_rules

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

            parsed_mappings.append(
                _TermMapping(
                    source=source,
                    target=target,
                    remark=str(item.get("remark", "")),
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

    def __init__(self, registry: _RuleRegistry):
        self._registry = registry

    def process(self, query: str) -> PreprocessResult:
        if not isinstance(query, str):
            raise TypeError("query must be a string")

        if not query:
            return {
                "original_query": query,
                "processed_query": query,
                "recognized_entities": [],
                "term_records": [],
            }

        recognized_entities, segments = self._registry.extract_entities(query)
        processed_segments, term_records = self._registry.replace_terms(segments)
        processed_query = "".join(segment.text for segment in processed_segments)

        if term_records:
            processed_query = f"{processed_query}{self._registry.render_enhancement(term_records)}"

        return {
            "original_query": query,
            "processed_query": processed_query,
            "recognized_entities": recognized_entities,
            "term_records": term_records,
        }


def _validate_schema_version(config: dict, label: str) -> None:
    version = config.get("schema_version")
    if not isinstance(version, int):
        raise ConfigurationError(f"{label} must define integer schema_version")
    if version != SUPPORTED_SCHEMA_VERSION:
        raise ConfigurationError(
            f"unsupported {label} schema_version: {version}, expected {SUPPORTED_SCHEMA_VERSION}"
        )
