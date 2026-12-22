"""Command line: python -m faultline investigate FOLDER [FOLDER ...] [--out runs] [--model]"""
import argparse
import json
import sys
from pathlib import Path

from . import guard
from .agent import investigate
from .model import Model
from .report import VERDICTS, markdown


def main(argv=None):
    parser = argparse.ArgumentParser(prog="faultline", description="Read-only incident investigation.")
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("investigate", help="investigate one or more incident folders")
    run.add_argument("folders", nargs="+", type=Path)
    run.add_argument("--out", type=Path, default=Path("runs"), help="where reports go (default: runs)")
    run.add_argument("--model", action="store_true", help="also ask the language model set in FAULTLINE_MODEL")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    out = args.out.resolve()
    for folder in args.folders:
        if not folder.is_dir():
            print(f"Not a folder: {folder}", file=sys.stderr)
            return 2
        if out == folder.resolve() or folder.resolve() in out.parents:
            print(f"Refusing to write inside the evidence folder. Choose another --out than {args.out}.", file=sys.stderr)
            return 2
    out.mkdir(parents=True, exist_ok=True)
    guard.install(out, hosts={Model().host} if args.model else ())

    for folder in args.folders:
        model = Model() if args.model else None
        report, trace = investigate(folder, model)
        if model:
            report["usage"]["declaration"] = model.declaration()
        target = out / report["incident"]
        target.mkdir(exist_ok=True)
        (target / "diagnosis.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), "utf-8")
        (target / "report.md").write_text(markdown(report), "utf-8")
        (target / "trace.jsonl").write_text("".join(json.dumps(s, ensure_ascii=False) + "\n" for s in trace), "utf-8")
        rc = report["root_cause"]
        print(f"{report['incident']}: {VERDICTS[report['verdict']['decision']]}, {report['severity']['level']}, {report['failure_domain_label']}")
        print(f"  {rc['level']} confidence ({rc['confidence']:.0%}): {rc['statement']}" if rc else
              "  No root cause named: " + ("nothing is wrong." if report["verdict"]["decision"] == "false_alarm" else "the evidence is too weak."))
        print(f"  Report: {target / 'report.md'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
