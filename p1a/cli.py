from __future__ import annotations
import argparse, csv, json, sys
from pathlib import Path
from .analysis import analyze
from .features import ValidationError, load_and_engineer
from .generate import generate

def main():
    parser = argparse.ArgumentParser(description="P1A retrospective diagnostic (no trading advice)")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("generate").add_argument("--output-dir", default="data")
    run = sub.add_parser("analyze"); run.add_argument("csv_path"); run.add_argument("--output", default=None)
    args = parser.parse_args()
    if args.command == "generate":
        print("\n".join(map(str, generate(args.output_dir))))
    else:
        try:
            trades, quality = load_and_engineer(args.csv_path)
            result = analyze(trades)
            result["data_quality"] = quality
        except (ValidationError, UnicodeError, csv.Error) as error:
            print(json.dumps(dict(result_status="invalid_input", reason=str(error))), file=sys.stderr)
            return 2
        except (OSError, ValueError) as error:
            print(json.dumps(dict(result_status="analysis_failed", reason=str(error))), file=sys.stderr)
            return 1
        rendered = json.dumps(result, indent=2)
        if args.output: Path(args.output).write_text(rendered, encoding="utf-8")
        print(rendered)
if __name__ == "__main__": raise SystemExit(main())
