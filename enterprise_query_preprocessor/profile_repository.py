"""Multi-profile configuration repository and resolver hooks.

This module adds a higher-level enterprise layer on top of the single-registry
preprocessor. It lets callers group multiple configuration bundles into a
repository and select one at runtime via a resolver.
"""

from __future__ import annotations

import copy
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, Mapping, Optional, Tuple

from .preprocessor import ConfigurationError, _RuleRegistry
from .prompt_reminder import empty_prompt_reminder_config, validate_prompt_reminder_config


ProfileResolver = Callable[[Optional[dict], "ConfigProfileRepository"], Optional[str]]


def default_profile_resolver(
    context: Optional[dict],
    repository: "ConfigProfileRepository",
) -> Optional[str]:
    """Default resolver: honor explicit context profile, else fall back to default."""

    if isinstance(context, dict):
        for key in ("profile", "profile_name"):
            value = context.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
    return repository.default_profile


@dataclass(frozen=True)
class ProfileConfig:
    """Resolved profile bundle containing one compiled rule registry."""

    name: str
    registry: _RuleRegistry
    scope_chain: Tuple[str, ...]
    prompt_reminder_config: dict


@dataclass(frozen=True)
class ProfileRuntime:
    """Selected runtime profile for one process call."""

    profile_name: str
    registry: _RuleRegistry
    scope_chain: Tuple[str, ...]
    prompt_reminder_config: dict


class ConfigProfileRepository:
    """Repository of named configuration profiles."""

    def __init__(self, profiles: Mapping[str, ProfileConfig], default_profile: Optional[str] = None):
        if not isinstance(profiles, Mapping) or not profiles:
            raise ConfigurationError("profiles must contain at least one profile")

        normalized_profiles: Dict[str, ProfileConfig] = dict(profiles)
        self._profiles = normalized_profiles
        if default_profile is None:
            default_profile = next(iter(normalized_profiles))
        if default_profile not in normalized_profiles:
            raise ConfigurationError(f"default_profile not found in repository: {default_profile}")
        self._default_profile = default_profile

    @property
    def default_profile(self) -> str:
        return self._default_profile

    @property
    def profile_names(self) -> Tuple[str, ...]:
        return tuple(self._profiles.keys())

    def get_profile(self, profile_name: str) -> ProfileConfig:
        try:
            return self._profiles[profile_name]
        except KeyError as exc:
            raise ConfigurationError(f"profile not found in repository: {profile_name}") from exc

    def resolve(
        self,
        context: Optional[dict] = None,
        resolver: Optional[ProfileResolver] = None,
    ) -> ProfileRuntime:
        if resolver is None:
            resolver = default_profile_resolver
        profile_name = self._resolve_profile_name(context, resolver)
        profile = self.get_profile(profile_name)
        return ProfileRuntime(
            profile_name=profile.name,
            registry=profile.registry,
            scope_chain=profile.scope_chain,
            prompt_reminder_config=copy.deepcopy(profile.prompt_reminder_config),
        )

    def _resolve_profile_name(
        self,
        context: Optional[dict],
        resolver: Optional[ProfileResolver],
    ) -> str:
        if resolver is not None:
            resolved_name = resolver(context, self)
            if resolved_name:
                return resolved_name
        return default_profile_resolver(context, self)

    @classmethod
    def from_manifest_path(cls, manifest_path: str) -> "ConfigProfileRepository":
        path = Path(manifest_path)
        try:
            with path.open("r", encoding="utf-8") as handle:
                manifest = json.load(handle)
        except FileNotFoundError as exc:
            raise ConfigurationError(f"profile manifest not found: {path}") from exc
        except json.JSONDecodeError as exc:
            raise ConfigurationError(f"invalid JSON in profile manifest: {path}") from exc

        return cls.from_manifest_dict(manifest)

    @classmethod
    def from_manifest_dict(cls, manifest: dict) -> "ConfigProfileRepository":
        if not isinstance(manifest, dict):
            raise ConfigurationError("profile manifest must be a JSON object")
        _validate_schema_version(manifest, "profile manifest")

        raw_profiles = manifest.get("profiles")
        if not isinstance(raw_profiles, dict) or not raw_profiles:
            raise ConfigurationError("profile manifest must contain a non-empty profiles object")

        default_profile = manifest.get("default_profile")
        if default_profile is not None and (not isinstance(default_profile, str) or not default_profile.strip()):
            raise ConfigurationError("default_profile must be a non-empty string")

        resolved_definitions: Dict[str, dict] = {}
        resolving: set = set()

        def resolve_definition(name: str) -> dict:
            if name in resolved_definitions:
                return resolved_definitions[name]
            if name in resolving:
                raise ConfigurationError(f"cyclic profile inheritance detected at: {name}")
            if name not in raw_profiles:
                raise ConfigurationError(f"profile not found in manifest: {name}")

            resolving.add(name)
            raw_definition = raw_profiles[name]
            if not isinstance(raw_definition, dict):
                raise ConfigurationError(f"profile[{name}] must be an object")

            extends = raw_definition.get("extends")
            if extends is not None and (not isinstance(extends, str) or not extends.strip()):
                raise ConfigurationError(f"profile[{name}].extends must be a non-empty string")

            if extends:
                parent_definition = resolve_definition(extends.strip())
                merged_definition = _merge_profile_definition(parent_definition, raw_definition)
            else:
                merged_definition = copy.deepcopy(raw_definition)

            resolved_definitions[name] = merged_definition
            resolving.remove(name)
            return merged_definition

        profiles: Dict[str, ProfileConfig] = {}
        for profile_name in raw_profiles:
            definition = resolve_definition(profile_name)
            scope_chain = _parse_scope_chain(definition, profile_name)
            registry = _RuleRegistry.from_configs(
                definition.get("regex_config", {}),
                definition.get("term_config", {}),
                definition.get("enhance_config", {}),
            )
            prompt_reminder_config = validate_prompt_reminder_config(
                definition.get("prompt_reminder_config", empty_prompt_reminder_config())
            )
            profiles[profile_name] = ProfileConfig(
                name=profile_name,
                registry=registry,
                scope_chain=scope_chain,
                prompt_reminder_config=prompt_reminder_config,
            )

        return cls(profiles, default_profile=default_profile)

    @classmethod
    def from_single_configs(
        cls,
        regex_config: dict,
        term_config: dict,
        enhance_config: dict,
        prompt_reminder_config: Optional[dict] = None,
        profile_name: str = "default",
        scope_chain: Optional[Tuple[str, ...]] = None,
    ) -> "ConfigProfileRepository":
        """Convenience wrapper for repository mode using a single config bundle."""

        profile_name = profile_name.strip() if profile_name else "default"
        profile = ProfileConfig(
            name=profile_name,
            registry=_RuleRegistry.from_configs(regex_config, term_config, enhance_config),
            scope_chain=scope_chain or ("global", "domain", "profile", "local"),
            prompt_reminder_config=validate_prompt_reminder_config(
                prompt_reminder_config if prompt_reminder_config is not None else empty_prompt_reminder_config()
            ),
        )
        return cls({profile_name: profile}, default_profile=profile_name)


def _merge_profile_definition(parent: dict, child: dict) -> dict:
    merged = copy.deepcopy(parent)
    for key in ("regex_config", "term_config", "enhance_config", "prompt_reminder_config"):
        if key in child:
            merged[key] = _merge_config_bundle(merged.get(key, {}), child[key])

    for key in ("scope_chain", "description", "metadata"):
        if key in child:
            merged[key] = copy.deepcopy(child[key])

    return merged


def _merge_config_bundle(base: dict, override: dict) -> dict:
    if not isinstance(base, dict):
        base = {}
    if not isinstance(override, dict):
        raise ConfigurationError("profile config bundle overrides must be JSON objects")

    merged = copy.deepcopy(base)
    for key, value in override.items():
        if key in ("entity_rules", "mapping_list", "reminder_rules") and isinstance(value, list):
            base_list = merged.get(key, [])
            if not isinstance(base_list, list):
                base_list = []
            merged[key] = copy.deepcopy(base_list) + copy.deepcopy(value)
        else:
            merged[key] = copy.deepcopy(value)
    return merged


def _parse_scope_chain(profile_definition: dict, profile_name: str) -> Tuple[str, ...]:
    raw_scope_chain = profile_definition.get("scope_chain")
    if raw_scope_chain is None:
        return ("global", "domain", "profile", "local")

    if isinstance(raw_scope_chain, str):
        raw_items = [raw_scope_chain]
    elif isinstance(raw_scope_chain, (list, tuple)):
        raw_items = list(raw_scope_chain)
    else:
        raise ConfigurationError(f"profile[{profile_name}].scope_chain must be a string or list of strings")

    parsed = []
    for index, item in enumerate(raw_items):
        if not isinstance(item, str) or not item.strip():
            raise ConfigurationError(
                f"profile[{profile_name}].scope_chain[{index}] must be a non-empty string"
            )
        parsed.append(item.strip().lower())

    return tuple(parsed)


def _validate_schema_version(config: dict, label: str) -> None:
    version = config.get("schema_version")
    if not isinstance(version, int):
        raise ConfigurationError(f"{label} must define integer schema_version")
    if version != 1:
        raise ConfigurationError(f"unsupported {label} schema_version: {version}, expected 1")
