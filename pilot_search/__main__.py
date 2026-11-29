import argparse
import json
from dataclasses import asdict

from pilot_search.search import search
from pilot_search.query import DEFAULT_ROUTER, DEFAULT_SLOTS, analyze
from pilot_search.query.experiments import download_models
from pilot_search.transport import DataSourceError
from pilot_search.web import serve


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Acemap search with related papers")
    subcommands = parser.add_subparsers(dest="command", required=True)
    search_parser = subcommands.add_parser("search", help="search and print JSON")
    search_parser.add_argument("query")
    search_parser.add_argument("--choose", action="append", default=[], metavar="INDEX=AUTHOR_ID")
    search_parser.add_argument("--keyword-anchors", action="store_true")
    analyze_parser = subcommands.add_parser("analyze", help="show stage 1 without calling the search APIs")
    analyze_parser.add_argument("query")
    for command in (search_parser, analyze_parser):
        command.add_argument("--slots", choices=("spacy", "rules"), default=DEFAULT_SLOTS)
        command.add_argument("--router", choices=("rules", "bart"), default=DEFAULT_ROUTER)
    models = subcommands.add_parser("models", help="download optional local transformer weights")
    models.add_argument("kind", choices=("bart", "encoder", "all"))
    serve_parser = subcommands.add_parser("serve", help="start the local web demo")
    serve_parser.add_argument("--port", type=int, default=8000)
    serve_parser.add_argument("--open-browser", action="store_true", help="open the local web page after startup")
    args = parser.parse_args(argv)

    if args.command == "serve":
        serve(args.port, open_browser=args.open_browser)
        return 0
    if args.command == "models":
        try:
            download_models(args.kind)
        except ImportError:
            parser.exit(1, "请先安装 requirements-models.txt 中的模型依赖。\n")
        return 0

    try:
        options = {"slots": args.slots, "router": args.router}
        if args.command == "analyze":
            result = analyze(args.query, **options)
        else:
            choices = {}
            for choice in args.choose:
                index, separator, author_id = choice.partition("=")
                if not separator or not index.isdecimal() or not author_id:
                    raise ValueError("--choose 必须为 INDEX=AUTHOR_ID")
                choices[index] = author_id
            result = search(
                args.query, author_choices=choices, semantic=not args.keyword_anchors, **options,
            )
    except ValueError as error:
        parser.error(str(error))
    except DataSourceError as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps(asdict(result), ensure_ascii=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
