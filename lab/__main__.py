"""python -m lab [--set dev|heldout|all] [--out incidents]"""
import argparse

from .build import build

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--set", default="all", choices=["dev", "heldout", "all"])
    parser.add_argument("--out", default="incidents")
    args = parser.parse_args()
    build(args.set, args.out)
