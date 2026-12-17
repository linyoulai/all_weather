"""Command-line interface for snapshot creation and backtests."""

import argparse
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from .calendar import cutoff_month
from .data import freeze_snapshot, open_snapshot, staged_directory
from .demo import DEMO_END, create_demo_snapshot
from .report import generate


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(prog="all-weather", description="人民币四资产月度回测")
    commands = root.add_subparsers(dest="command", required=True)

    snapshot = commands.add_parser("snapshot", help="从已有行情导出文件生成有校验和的本地快照")
    snapshot.add_argument("--config", type=Path, required=True)
    snapshot.add_argument("--output", type=Path, required=True)

    run = commands.add_parser("run", help="用指定快照计算策略和代理验证")
    run.add_argument("--snapshot", type=Path, required=True)
    run.add_argument("--end", metavar="YYYY-MM[-DD]", help="回测截止日，按最近完整月末取样")
    run.add_argument("--risk-free", type=float, default=0.0, help="年化无风险利率（小数，默认 0）")
    run.add_argument("--output", type=Path, default=Path("out/backtest"))

    demo = commands.add_parser("demo", help="生成确定性的合成行情快照和示例报告")
    demo.add_argument("--output", type=Path, default=Path("out/demo"))
    return root


def main(argv: list[str] | None = None) -> int:
    root = parser()
    args = root.parse_args(argv)
    try:
        if args.command == "snapshot":
            freeze_snapshot(args.config, args.output)
            print(f"快照已生成 {args.output}")
            return 0
        if args.command == "demo":
            with staged_directory(args.output) as work:
                create_demo_snapshot(work / "snapshot")
                snapshot = open_snapshot(work / "snapshot")
                generate(snapshot, DEMO_END, str(DEMO_END), 0.0, work / "results")
            print(f"合成数据演示报告 {args.output / 'results' / 'report.md'}")
            return 0
        today = datetime.now(ZoneInfo("Asia/Shanghai")).date()
        cutoff = cutoff_month(args.end, today)
        snapshot = open_snapshot(args.snapshot)
        market = generate(snapshot, cutoff, args.end, args.risk_free, args.output)
        kind = "合成数据" if snapshot.kind == "synthetic" else "历史数据"
        print(f"{kind}回测 {market.months[0]} 至 {market.months[-1]}，报告 {args.output / 'report.md'}")
        return 0
    except (OSError, ValueError, ArithmeticError) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2
