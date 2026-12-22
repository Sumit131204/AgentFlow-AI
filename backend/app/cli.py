import argparse
import json

from app.contracts import RunRequest
from app.runtime import Settings, initialize_database, open_workflow


def main() -> None:
    parser = argparse.ArgumentParser(description="Offline Phase 2 workflow development harness")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("init-db", help="Migrate application and checkpointer tables")
    run = commands.add_parser("run", help="Create and execute an offline fixture run")
    run.add_argument("objective")
    for name in ("execute", "show"):
        command = commands.add_parser(name)
        command.add_argument("run_id")
    args = parser.parse_args()
    settings = Settings()  # type: ignore[call-arg]
    if args.command == "init-db":
        initialize_database(settings)
        return
    with open_workflow(settings) as workflow:
        if args.command == "run":
            run_id = workflow.create(RunRequest(objective=args.objective), settings.limits)
            print(json.dumps(workflow.execute(run_id), indent=2))
        elif args.command == "execute":
            print(json.dumps(workflow.execute(args.run_id), indent=2))
        else:
            print(json.dumps(workflow.store.details(args.run_id), indent=2))


if __name__ == "__main__":
    main()
