"""Example: integrate a custom config loader with the preprocessor."""

import json
from pathlib import Path

from enterprise_query_preprocessor import ConfigProfileRepository, EnterpriseQueryPreprocessor


class ConfigLoader:
    def __init__(self, base_dir: str):
        self.base_dir = Path(base_dir)

    def load_regex_config(self) -> dict:
        return self._load_json(self.base_dir / "regex_config.json")

    def load_term_config(self) -> dict:
        return self._load_json(self.base_dir / "term_mapping.json")

    def load_enhance_config(self) -> dict:
        return self._load_json(self.base_dir / "enhance_config.json")

    def load_profile_manifest(self) -> dict:
        return self._load_json(self.base_dir / "profile_repository.json")

    @staticmethod
    def _load_json(path: Path) -> dict:
        with path.open("r", encoding="utf-8") as handle:
            return json.load(handle)


def main() -> None:
    loader = ConfigLoader("examples")

    # Single-config mode
    single = EnterpriseQueryPreprocessor.from_config_dicts(
        loader.load_regex_config(),
        loader.load_term_config(),
        loader.load_enhance_config(),
    )
    print(single.process("E005报错，CRM登不上怎么办"))

    # Multi-profile mode
    repository = ConfigProfileRepository.from_manifest_dict(loader.load_profile_manifest())
    multi = EnterpriseQueryPreprocessor.from_profile_repository(repository)
    print(
        multi.process(
            "回单崩了",
            context={"profile_name": "finance"},
        )
    )


if __name__ == "__main__":
    main()
