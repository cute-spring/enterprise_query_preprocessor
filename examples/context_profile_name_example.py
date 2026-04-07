"""Example: resolve a profile using context.profile_name."""

from enterprise_query_preprocessor import ConfigProfileRepository, EnterpriseQueryPreprocessor


def main() -> None:
    repository = ConfigProfileRepository.from_manifest_path("examples/profile_repository.json")
    preprocessor = EnterpriseQueryPreprocessor.from_profile_repository(repository)

    result = preprocessor.process(
        "回单崩了",
        context={
            "profile_name": "finance",
        },
    )

    print(result)


if __name__ == "__main__":
    main()
