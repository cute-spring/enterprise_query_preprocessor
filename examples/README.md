# Configuration Examples

This directory shows a few ready-to-copy JSON configuration patterns for different output presets.

If you are just getting started, begin with these three files:

1. `ambiguity_resolver_minimal_example.py`
2. `quickstart_end_to_end.py`
3. `context_profile_name_example.py`

If you only want the most basic path, use:

- `quickstart_end_to_end.py`
- `context_profile_name_example.py`
- `ambiguity_resolver_minimal_example.py`

## Files

- `regex_config.json`: shared entity rules example
- `term_mapping.json`: shared term dictionary example
- `term_mapping_scoped.json`: layered term dictionary example with `scope` and `priority`
- `profile_repository.json`: multi-profile repository example
- `ambiguity_resolver_minimal_example.py`: 30-second minimal ambiguity hook example
- `context_profile_name_example.py`: resolve profile with `context.profile_name`
- `custom_profile_resolver_example.py`: custom resolver hook example
- `custom_config_loader_example.py`: custom config loader integration example
- `ambiguity_resolver_hook_example.py`: library-side ambiguity resolver hook example
- `ambiguity_policy_template.py`: application-side ambiguous term handling template
- `prompt_reminder_example.py`: build prompt reminders for the final LLM prompt step
- `quickstart_end_to_end.py`: end-to-end quickstart example
- `enhance_config_inline.json`: default inline suffix
- `enhance_config_single_line.json`: single-line preset
- `enhance_config_multiline.json`: multiline preset
- `enhance_config_bullet_list.json`: bullet-list preset
- `enhance_config_compact.json`: compact preset

## How to use

Pick one `regex_config.json`, one `term_mapping.json`, and one `enhance_config_*.json`, then pass them to:

```python
EnterpriseQueryPreprocessor(regex_config_path, term_config_path, enhance_config_path)
```

You can also copy any of these files into your own system and tweak:

- `enhance_style`
- `enhance_label`
- `enhance_item_template`
- `enhance_item_separator`
- `enhance_before_items_newline`

If you want to test layered selection, use `term_mapping_scoped.json` together with a `context` that provides `scope_chain`, for example:

```python
context = {"scope_chain": ["global", "domain", "profile", "local"]}
```

For the canonical terminology behind `scope`, `profile`, and `context`, see [../docs/terminology.md](../docs/terminology.md).
For a full multi-profile setup, see [../docs/profile_repository_guide.md](../docs/profile_repository_guide.md) and `profile_repository.json`.

## Result Fields

When you call `process(...)`, the basic result is a JSON object with these common fields:

| Field | Type | Meaning |
| --- | --- | --- |
| `original_query` | string | The raw input query, kept as-is |
| `processed_query` | string | The normalized query after term replacement and enhancement |
| `recognized_entities` | array | Structured entity matches with position and rule info |
| `term_records` | array | Every real term replacement occurrence |
| `ambiguity_decisions` | array | Decisions made by an optional ambiguity hook |
| `ambiguous_terms` | array | Terms that still remain ambiguous |

If you only need the first pass result, focus on:

- `processed_query`
- `recognized_entities`
- `term_records`

The Python examples in this directory are ordered from basic to advanced:

- `ambiguity_resolver_minimal_example.py`: shortest copy/paste version for business teams
- `context_profile_name_example.py`: simplest profile selection by context
- `custom_profile_resolver_example.py`: custom routing logic owned by your system
- `custom_config_loader_example.py`: how to plug in your own config loading layer
- `ambiguity_resolver_hook_example.py`: how to plug a lightweight ambiguity hook into the library
- `entity_detection_strategy_hook_example.py`: how to plug a custom entity detection strategy into the library
- `ambiguity_policy_template.py`: how to experiment with ambiguous term decisions outside the library
- `prompt_reminder_example.py`: how to generate extra prompt reminder payloads without changing `processed_query`
- `quickstart_end_to_end.py`: full path from profile selection to `identify_only`
- `discoveryengine_integration_example.py`: convert preprocessing output into Discovery Engine search inputs
