# Configuration Examples

This directory shows a few ready-to-copy JSON configuration patterns for different output presets.

## Files

- `regex_config.json`: shared entity rules example
- `term_mapping.json`: shared term dictionary example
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
