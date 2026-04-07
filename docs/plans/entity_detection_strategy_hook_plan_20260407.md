# Entity Detection Strategy Hook Plan

## Goal

Add a lightweight, optional extension point that lets callers inject one or more custom entity detection strategies for phone numbers, error codes, product codes, and other structured entities.

The design should:

- preserve current default behavior when no custom strategy is provided
- stay small and easy to maintain
- avoid turning the library into a heavy plugin framework
- let custom strategies participate in entity detection alongside built-in regex rules

## Current State

The current implementation already supports:

- built-in regex entity extraction
- entity filtering for false-positive reduction
- entity overlap resolution
- structured `recognized_entities` output

Current gaps:

- callers cannot inject custom entity detection logic
- there is no formal contract for external detector implementations
- all entity recognition is still owned by built-in regex rules

## Recommended Target Shape

Introduce a very small strategy interface:

- `EntityDetectionStrategy`
- method: `detect(query, context=None) -> Sequence[EntityRecord]`

Support a sequence of strategies so callers can register one or more detectors.

Recommended merge model:

1. run built-in regex detectors
2. run custom strategies
3. normalize all results into the same internal entity candidate shape
4. apply existing filtering and overlap resolution
5. return a single merged `recognized_entities` list

This keeps the library in control of the final result while still allowing caller-owned logic.

## Proposed Public API Changes

Add a new optional parameter to the main entry points:

- `EnterpriseQueryPreprocessor(..., entity_detection_strategies=None)`
- `EnterpriseQueryPreprocessor.from_config_dicts(..., entity_detection_strategies=None)`
- `EnterpriseQueryPreprocessor.from_profile_repository(..., entity_detection_strategies=None)`
- `EnterpriseQueryPreprocessor.from_profile_configs(..., entity_detection_strategies=None)`

The new parameter should accept:

- a sequence of strategy objects
- each strategy object implements the detection interface

Optional future convenience:

- allow a simple callable adapter internally, but keep the first public contract class-based for clarity

## Candidate Contract

Each strategy should return structured entity records with the same shape the library already uses:

- `text`
- `entity_type`
- `start`
- `end`
- `rule_name`

Recommended optional strategy metadata:

- `strategy_name`
- `priority`

If `priority` is not present, the library should default to the existing rule priority behavior.

## Internal Integration Point

The least invasive integration point is inside `_RuleRegistry.extract_entities()`.

Proposed flow:

1. collect built-in regex candidates
2. collect strategy candidates
3. validate strategy candidates against the original query
4. convert them into the same internal candidate structure
5. apply existing filtering and overlap selection

This preserves the current pipeline and keeps the strategy hook localized.

## Phased Migration Plan

### Phase 1

Add failing tests for:

- default behavior remains unchanged when no strategy is configured
- a custom strategy can inject an additional entity
- multiple strategies can coexist
- strategy output participates in overlap resolution

### Phase 2

Add the strategy protocol and constructor wiring.

### Phase 3

Integrate strategy candidate collection into entity extraction with minimal merge logic.

### Phase 4

Document the extension point in the README and a short example.

## Risks

Main risks:

- external strategies may return invalid offsets
- custom detectors may duplicate built-in regex output
- too much configurability could make behavior hard to reason about

Mitigations:

- validate entity spans against the original query
- deduplicate or resolve overlap using existing rules
- keep the public API small and opinionated

## Test Strategy

Add tests for:

- no-strategy compatibility
- single strategy injection
- multiple strategy injection
- overlap and priority interaction
- invalid strategy output handling

## Recommendation

Implement this as a narrow, class-based strategy hook first. Avoid adding a plugin registry, external module loading, or a broader middleware system in the first version.

If later needed, a callable adapter can be added without changing the public strategy contract.

## Implementation Summary

Completed changes:

- added `EntityDetectionStrategy` as a public protocol in `enterprise_query_preprocessor.preprocessor`
- added optional `entity_detection_strategies` parameters to the main constructor and class constructors
- merged custom strategy candidates into the existing entity extraction pipeline
- validated strategy output spans against the original query before merging
- preserved existing regex extraction, filtering, and overlap resolution behavior
- exported `EntityDetectionStrategy` from the package root
- added regression tests for strategy injection and overlap priority

Validation:

- `python run_tests.py`

Result:

- all tests passing

Follow-up suggestions:

- document the hook with one small example in README or examples
- if user demand grows, add an optional callable adapter later without widening the public contract
- keep rejecting malformed strategy output early so bad external implementations fail fast
