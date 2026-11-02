from __future__ import annotations

import argparse
import json

from book_agent.config import get_settings


def cmd_scrape(args: argparse.Namespace) -> None:
    from book_agent.ingestion.load import freeze_snapshot
    from book_agent.ingestion.scrape import scrape_catalogue_sync

    raw = scrape_catalogue_sync(max_pages=args.max_pages, concurrency=args.concurrency)
    records, manifest = freeze_snapshot(raw, snapshot_id=args.snapshot_id)
    print(json.dumps({"rows": len(records), **manifest.model_dump()}, indent=2))


def cmd_load(_args: argparse.Namespace) -> None:
    from book_agent.ingestion.load import load_snapshot_to_postgres

    count = load_snapshot_to_postgres()
    print(f"loaded {count} books")


def cmd_build_eval(_args: argparse.Namespace) -> None:
    from book_agent.evaluation.upload_dataset import write_questions

    path = write_questions()
    print(f"wrote {path}")


def cmd_upload_eval(_args: argparse.Namespace) -> None:
    from book_agent.evaluation.upload_dataset import upload_dataset

    dataset_id = upload_dataset()
    print(dataset_id)


def cmd_experiment(args: argparse.Namespace) -> None:
    from book_agent.evaluation.run_experiment import run_langsmith_experiment, run_local_experiment

    if args.langsmith:
        result = run_langsmith_experiment(args.prompt, split=args.split, include_judge=args.judge)
        print(result)
    else:
        result = run_local_experiment(
            args.prompt, split=args.split, include_judge=args.judge, limit=args.limit
        )
        print(json.dumps({"path": result["path"], "n": result["n"]}, indent=2))


def cmd_export(_args: argparse.Namespace) -> None:
    from book_agent.evaluation.export_results import export_from_reports

    export_from_reports()
    print("wrote reports/comparison.csv and reports/evaluation_report.md")


def cmd_chat(args: argparse.Namespace) -> None:
    from book_agent.agent.graph import invoke_agent

    result = invoke_agent(args.question, prompt_name=args.prompt)
    print(json.dumps(result["response"], indent=2, ensure_ascii=False))


def cmd_categories(_args: argparse.Namespace) -> None:
    from book_agent.db import PostgresCatalogue

    print("\n".join(PostgresCatalogue().list_categories()))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="book-agent")
    sub = parser.add_subparsers(dest="command", required=True)

    scrape = sub.add_parser("scrape", help="Scrape Books to Scrape and freeze a snapshot")
    scrape.add_argument("--max-pages", type=int, default=None)
    scrape.add_argument("--concurrency", type=int, default=None)
    scrape.add_argument("--snapshot-id", default=None)
    scrape.set_defaults(func=cmd_scrape)

    load = sub.add_parser("load", help="Load the frozen snapshot into PostgreSQL")
    load.set_defaults(func=cmd_load)

    build_eval = sub.add_parser("build-eval", help="Create questions_v1.jsonl from the frozen snapshot")
    build_eval.set_defaults(func=cmd_build_eval)

    upload = sub.add_parser("upload-eval", help="Upload the evaluation dataset to LangSmith")
    upload.set_defaults(func=cmd_upload_eval)

    experiment = sub.add_parser("experiment", help="Run baseline or improved evaluation")
    experiment.add_argument("--prompt", choices=["baseline", "improved"], required=True)
    experiment.add_argument("--split", choices=["dev", "heldout"], default=None)
    experiment.add_argument("--langsmith", action="store_true")
    experiment.add_argument("--judge", action="store_true")
    experiment.add_argument("--limit", type=int, default=None)
    experiment.set_defaults(func=cmd_experiment)

    export = sub.add_parser("export", help="Write comparison.csv and evaluation_report.md")
    export.set_defaults(func=cmd_export)

    chat = sub.add_parser("chat", help="Ask the agent one question")
    chat.add_argument("question")
    chat.add_argument("--prompt", choices=["baseline", "improved"], default="improved")
    chat.set_defaults(func=cmd_chat)

    cats = sub.add_parser("categories", help="List catalogue categories")
    cats.set_defaults(func=cmd_categories)
    return parser


def main() -> None:
    get_settings()
    parser = build_parser()
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
