import argparse
import json
from dataclasses import asdict

from pilot_search.search import search
from pilot_search.transport import DataSourceError
from pilot_search.web import serve


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Acemap search with related papers")
    subcommands = parser.add_subparsers(dest="command", required=True)
    search_parser = subcommands.add_parser("search", help="search and print JSON")
    search_parser.add_argument("query")
    serve_parser = subcommands.add_parser("serve", help="start the local web demo")
    serve_parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args(argv)

    if args.command == "serve":
        serve(args.port)
        return 0

    try:
        result = search(args.query)
    except ValueError as error:
        parser.error(str(error))
    except DataSourceError as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps(asdict(result), ensure_ascii=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
