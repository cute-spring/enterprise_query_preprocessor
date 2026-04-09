"""Example: build prompt reminders without changing the processed query."""

from enterprise_query_preprocessor import (
    ConfigProfileRepository,
    EnterpriseQueryPreprocessor,
    render_prompt_reminders,
)


def main() -> None:
    repository = ConfigProfileRepository.from_manifest_path("examples/profile_repository.json")
    preprocessor = EnterpriseQueryPreprocessor.from_profile_repository(repository)
    context = {"profile_name": "default"}
    enriched = preprocessor.process(
        "E005报错，CRM登不上怎么办",
        context=context,
        include_prompt_reminders=True,
    )

    print(enriched)
    print(render_prompt_reminders(enriched["prompt_reminders"]))


if __name__ == "__main__":
    main()
