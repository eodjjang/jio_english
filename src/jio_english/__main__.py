from __future__ import annotations

import argparse
import sys
from pathlib import Path

from jio_english.pipeline import run_daily


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="jio_english")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_run = sub.add_parser("run", help="데일리 파이프라인 1회 실행")
    p_run.add_argument(
        "--project-root",
        type=Path,
        default=None,
        help="저장소 루트(기본: 이 패키지 기준 자동 추정)",
    )

    args = parser.parse_args(argv)
    if args.cmd == "run":
        return run_daily(project_root=args.project_root)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
