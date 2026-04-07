"""Helpers for turning preprocessing output into Discovery Engine inputs.

The preprocessor stays intentionally backend-agnostic. This module bridges its
structured output to Google Cloud Discovery Engine by converting:

* `processed_query` into the request query
* `recognized_entities` into filter / boost clauses
* `term_records` into synonym control candidates

The helpers are intentionally lightweight and keep Google Cloud imports lazy so
the package remains usable even when the Discovery Engine SDK is not installed.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from .preprocessor import EntityRecord, PreprocessResult, TermRecord

try:
    from typing import Literal
except ImportError:  # pragma: no cover
    from typing_extensions import Literal  # type: ignore


EntityPolicy = Literal["filter", "boost", "ignore"]


def _escape_filter_value(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"')


def _normalize_term(value: str) -> str:
    return value.strip().lower() if value.isascii() else value.strip()


def _stable_control_id(prefix: str, left: str, right: str) -> str:
    digest = hashlib.sha1(f"{left}\0{right}".encode("utf-8")).hexdigest()[:10]
    safe_prefix = prefix.strip("-_") or "synonym"
    return f"{safe_prefix}-{digest}"


@dataclass(frozen=True)
class DiscoveryEngineSearchPlan:
    """A backend-friendly summary of how to use preprocessing output."""

    query: str
    filter_expression: Optional[str]
    boost_clauses: Tuple[Tuple[str, float], ...]
    synonym_pairs: Tuple[Tuple[str, str], ...]
    unmapped_entities: Tuple[EntityRecord, ...]

    def to_search_request(
        self,
        *,
        serving_config: str,
        location: str,
        page_size: int = 10,
        language_code: str = "zh-CN",
        use_query_expansion: bool = True,
        use_spell_correction: bool = True,
    ):
        """Build a Discovery Engine SearchRequest object.

        Imports are lazy so callers can still use the adapter in environments
        without `google-cloud-discoveryengine` installed.
        """

        from google.api_core.client_options import ClientOptions
        from google.cloud import discoveryengine_v1 as discoveryengine

        query_expansion_spec = None
        if use_query_expansion:
            query_expansion_spec = discoveryengine.SearchRequest.QueryExpansionSpec(
                condition=discoveryengine.SearchRequest.QueryExpansionSpec.Condition.AUTO
            )

        spell_correction_spec = None
        if use_spell_correction:
            spell_correction_spec = discoveryengine.SearchRequest.SpellCorrectionSpec(
                mode=discoveryengine.SearchRequest.SpellCorrectionSpec.Mode.AUTO
            )

        boost_spec = None
        if self.boost_clauses:
            boost_spec = discoveryengine.SearchRequest.BoostSpec(
                condition_boost_specs=[
                    discoveryengine.SearchRequest.BoostSpec.ConditionBoostSpec(
                        condition=condition,
                        boost=boost,
                    )
                    for condition, boost in self.boost_clauses
                ]
            )

        return discoveryengine.SearchRequest(
            serving_config=serving_config,
            query=self.query,
            filter=self.filter_expression,
            page_size=page_size,
            language_code=language_code,
            query_expansion_spec=query_expansion_spec,
            spell_correction_spec=spell_correction_spec,
            boost_spec=boost_spec,
        )

    def build_synonym_controls(
        self,
        *,
        parent: str,
        control_id_prefix: str = "synonym",
    ) -> List[Tuple[str, object]]:
        """Build Discovery Engine synonym controls for long-lived mappings.

        Returns `(control_id, control)` pairs so the caller can persist them
        with the ControlService API.
        """

        from google.cloud import discoveryengine_v1 as discoveryengine

        controls: List[Tuple[str, object]] = []
        for left, right in self.synonym_pairs:
            control_id = _stable_control_id(control_id_prefix, left, right)
            control = discoveryengine.Control(
                display_name=f"{left} <-> {right}",
                solution_type=discoveryengine.SolutionType.SOLUTION_TYPE_SEARCH,
                synonyms_action=discoveryengine.Control.SynonymsAction(
                    synonyms=[left, right]
                ),
            )
            controls.append((control_id, control))
        return controls


def build_discoveryengine_search_plan(
    result: PreprocessResult,
    *,
    entity_field_map: Optional[Mapping[str, str]] = None,
    entity_policies: Optional[Mapping[str, EntityPolicy]] = None,
    boost_weights: Optional[Mapping[str, float]] = None,
) -> DiscoveryEngineSearchPlan:
    """Convert preprocessing output into a Discovery Engine search plan.

    Args:
        result: Output returned by `EnterpriseQueryPreprocessor.process(...)`.
        entity_field_map: Maps `entity_type` to the Discovery Engine field name
            that should be used in filters or boosts.
        entity_policies: Optional per-entity policy override. Supported values:
            `filter`, `boost`, and `ignore`.
        boost_weights: Optional per-entity boost weight, only used when the
            chosen policy is `boost`.
    """

    field_map = dict(entity_field_map or {})
    policies = dict(entity_policies or {})
    weights = dict(boost_weights or {})

    filter_clauses: List[str] = []
    boost_clauses: List[Tuple[str, float]] = []
    unmapped_entities: List[EntityRecord] = []

    for entity in result["recognized_entities"]:
        field_name = field_map.get(entity["entity_type"])
        if not field_name:
            unmapped_entities.append(entity)
            continue

        clause = f'{field_name}:ANY("{_escape_filter_value(entity["text"])}")'
        policy = policies.get(entity["entity_type"], "filter")
        if policy == "ignore":
            continue
        if policy == "boost":
            boost_clauses.append((clause, float(weights.get(entity["entity_type"], 1.0))))
            continue
        filter_clauses.append(clause)

    synonym_pairs: List[Tuple[str, str]] = []
    seen_synonyms = set()
    for record in result["term_records"]:
        left = _normalize_term(record["source"])
        right = _normalize_term(record["target"])
        if not left or not right or left == right:
            continue
        key = (left, right)
        if key in seen_synonyms:
            continue
        seen_synonyms.add(key)
        synonym_pairs.append((record["source"], record["target"]))

    filter_expression = " AND ".join(filter_clauses) if filter_clauses else None
    return DiscoveryEngineSearchPlan(
        query=result["processed_query"],
        filter_expression=filter_expression,
        boost_clauses=tuple(boost_clauses),
        synonym_pairs=tuple(synonym_pairs),
        unmapped_entities=tuple(unmapped_entities),
    )

