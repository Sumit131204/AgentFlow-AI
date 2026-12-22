import argparse
import json

from pydantic import ValidationError

from app.contracts import Review, RunRequest
from app.live import ConfiguredProvider
from app.providers import Message, ProviderError, ProviderRequest
from app.runtime import Settings, initialize_database, open_workflow


def main() -> None:
    parser = argparse.ArgumentParser(description="AgentFlow development harness")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("init-db", help="Migrate application and checkpointer tables")
    smoke = commands.add_parser("smoke", help="Make one paid request to a configured live model")
    smoke.add_argument("model")
    smoke.add_argument("--allow-paid", action="store_true", required=True)
    run = commands.add_parser("run", help="Create and execute an offline fixture run")
    run.add_argument("objective")
    for name in ("execute", "show", "rebuild-memory"):
        command = commands.add_parser(name)
        command.add_argument("run_id")
    args = parser.parse_args()
    settings = Settings()  # type: ignore[call-arg]
    if args.command == "smoke":
        if not settings.models.key(args.model):
            parser.error("Live model unavailable")
        limits = settings.limits
        request = ProviderRequest(
            "reviewer",
            args.model,
            (
                Message("system", "Check an empty draft. Give one short issue."),
                Message("user", '{"writer":{}}'),
            ),
            Review,
            min(10, limits.call_timeout, limits.max_active_seconds),
            min(128, limits.max_output_tokens),
        )
        if request.input_estimate + request.output_limit > limits.max_tokens:
            parser.error("Smoke request exceeds token budget")
        try:
            result = ConfiguredProvider(settings.models).invoke(request)
            Review.model_validate(result.payload)
            if not (
                type(result.input_tokens) is int
                and 0 <= result.input_tokens <= request.input_estimate
                and type(result.output_tokens) is int
                and 0 <= result.output_tokens <= request.output_limit
            ):
                parser.error("Missing or out-of-bounds usage")
        except (ProviderError, ValidationError):
            parser.error("Provider smoke check failed")
        print("Validated structured response and usage")
        return
    if args.command == "init-db":
        initialize_database(settings)
        return
    with open_workflow(settings) as workflow:
        if args.command == "run":
            run_id = workflow.create(RunRequest(objective=args.objective), settings.limits)
            print(json.dumps(workflow.execute(run_id), indent=2, default=str))
        elif args.command == "rebuild-memory":
            stored = workflow.store.get(args.run_id)
            workflow.memory.search(workflow.store, stored, 1, rebuild=True)
            print("Run index rebuilt")
        elif args.command == "execute":
            print(json.dumps(workflow.execute(args.run_id), indent=2, default=str))
        else:
            print(json.dumps(workflow.store.details(args.run_id), indent=2, default=str))


if __name__ == "__main__":
    main()
