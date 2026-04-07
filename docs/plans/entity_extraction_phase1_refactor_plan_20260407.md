# Entity Extraction Phase 1 Refactor Plan

## Scope

Refactor entity extraction in `enterprise_query_preprocessor/preprocessor.py` to reduce false-positive phone matches without introducing a full scoring engine.

This phase keeps the public API stable and focuses on:

- candidate collection
- boundary validation
- negative-context filtering for phone numbers
- explicit entity priority during overlap resolution

## Current Responsibilities And Pain Points

Current entity extraction lives inside `_RuleRegistry.extract_entities()` and follows a direct flow:

1. run every entity regex with `re.finditer`
2. push every match into `_EntityMatch`
3. select non-overlapping candidates
4. build protected segments and `recognized_entities`

Pain points:

- phone numbers are matched from raw digit strings without context checks
- overlap resolution only uses position and match length
- entity rules support only `name`, `regex`, and `enabled`
- there is no clean seam for incremental filtering

## Target Structure

Keep all changes inside `enterprise_query_preprocessor/preprocessor.py` for this phase.

Introduce private helper seams:

- `_collect_entity_candidates(query)`
- `_filter_entity_candidates(candidates, query)`
- `_passes_boundary_check(candidate, query)`
- `_passes_negative_context_check(candidate, query)`
- `_build_entity_result(query, selected)`

Extend `_EntityRule` with small optional metadata:

- `priority`
- `boundary_mode`
- `negative_keywords`

## Phased Migration Plan

### Phase 1

Add failing tests for:

- amount-like phone false positives
- embedded-long-number false positives
- overlap priority between error code and product code
- backward compatibility for rules without new fields

### Phase 2

Add rule metadata parsing with default values and keep old configs valid.

### Phase 3

Split `extract_entities()` into collection, filtering, and result building.

### Phase 4

Use explicit entity priority in `_select_non_overlapping()`.

## Risk Assessment

Main risks:

- boundary checks may accidentally reject legitimate edge cases
- negative keyword filtering may become too aggressive if the window is too large
- overlap priority may change existing behavior for some mixed code patterns

Mitigations:

- keep boundary modes small and explicit
- start with phone-focused negative keywords only
- cover compatibility and overlap behavior with focused tests

## Test Strategy

Regression tests in `tests/test_enterprise_query_preprocessor.py` will protect:

- existing phone recognition
- new phone false-positive suppression
- overlap precedence
- old configuration compatibility

## Rollout Recommendation

Ship this as a single small refactor PR. Do not add scoring, context-driven weighting, or public debug output in this phase.

## Implementation Summary

Completed changes:

- extended `_EntityRule` with optional `priority`, `boundary_mode`, and `negative_keywords`
- split entity extraction into candidate collection, filtering, and result building helpers
- added boundary filtering for `digit` and `word` modes
- added negative-context filtering with a small character window
- updated overlap resolution to prefer higher-priority entity candidates
- updated default regex config with minimal metadata for phone, landline, error code, and product code rules
- added regression tests for phone false positives and overlap priority

## Deviations From Original Plan

No functional deviations. The implementation stayed within `enterprise_query_preprocessor/preprocessor.py`, config, and tests.

## Validation Results

Validation command:

- `python run_tests.py`

Result:

- all tests passing
- new false-positive phone tests passing
- existing behavior preserved for current entity and term flows

## Follow-Up Suggestions

- if more phone false positives appear, expand `negative_keywords` conservatively from production examples
- if entity ambiguity grows beyond hard filters, add a small soft-scoring layer only for unresolved edge cases
