"""Command-line interface for snapshot creation and backtests."""

import argparse
import sys
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from .calendar import cutoff_month, month_end, prior_month_end
from .daily import NAMES, run_from_files
from .data import freeze_snapshot, open_snapshot, staged_directory
from .dca import DEFAULT_CONTRIBUTION, generate_dca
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
    run.add_argument("--proxy-only", action="store_true", help="用历史输入全期计算国开债、黄金和有色金属代理")
    run.add_argument("--output", type=Path, default=Path("out/backtest"))

    dca = commands.add_parser("dca", help="回测五种策略的一次投入和每日定投")
    dca.add_argument("--snapshot", type=Path, required=True)
    dca.add_argument("--ndx", type=Path, required=True, help="FRED 纳指 100 日线 CSV")
    dca.add_argument("--end", metavar="YYYY-MM[-DD]", help="回测截止日，按最近完整月末取样")
    dca.add_argument("--amount", type=float, default=DEFAULT_CONTRIBUTION, help="每交易日投入的人民币金额")
    dca.add_argument("--output", type=Path, default=Path("out/daily-dca"))

    demo = commands.add_parser("demo", help="生成确定性的合成行情快照和示例报告")
    demo.add_argument("--output", type=Path, default=Path("out/demo"))

    daily = commands.add_parser("daily", help="用真实日线计算组合日级最大回撤（混合日频）")
    daily.add_argument("--ndx", type=Path, required=True, help="FRED 纳指 100 日线 CSV（observation_date,NASDAQ100）")
    daily.add_argument("--pink", type=Path, required=True, help="世界银行 Pink Sheet 月均价工作簿 xlsx")
    daily.add_argument("--deposit", type=Path, default=Path("data/reference/deposit.csv"))
    daily.add_argument("--fx", type=float, default=8.28, help="美元兑人民币，缺省用盯住汇率 8.28")
    daily.add_argument("--end", default="2025-12-31", help="回测截止日 YYYY-MM[-DD]")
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
        if args.command == "daily":
            end = date.fromisoformat(args.end + "-01") if len(args.end) == 7 \
                else date.fromisoformat(args.end)
            end = min(end, prior_month_end(datetime.now(ZoneInfo("Asia/Shanghai")).date()))
            result = run_from_files(args.ndx, args.pink, args.deposit, args.fx, month_end(end))
            print(f"{'策略':<8}{'月末最大回撤':>12}{'日级最大回撤':>12}{'日级峰值':>12}{'日级谷底':>12}")
            print("-" * 60)
            for strategy in NAMES:
                mdd = result["monthly"][strategy][1]
                _, ddd, peak, trough = result["daily"][strategy]
                trough_label = trough.isoformat() if trough else "—"
                print(f"{NAMES[strategy]:<8}{mdd:>11.2%}{ddd:>12.2%}"
                      f"{peak.isoformat():>14}{trough_label:>14}")
            return 0
        today = datetime.now(ZoneInfo("Asia/Shanghai")).date()
        cutoff = cutoff_month(args.end, today)
        snapshot = open_snapshot(args.snapshot)
        if args.command == "dca":
            market = generate_dca(snapshot, args.ndx, cutoff, args.output, args.amount)
            print(f"每日定投回测 {market.days[0]} 至 {market.days[-1]}，报告 {args.output / 'report.md'}")
            return 0
        market = generate(snapshot, cutoff, args.end, args.risk_free, args.output, proxy_only=args.proxy_only)
        kind = "合成数据" if snapshot.kind == "synthetic" else "历史数据"
        if market.proxy_only:
            kind = "历史数据代理"
        print(f"{kind}回测 {market.months[0]} 至 {market.months[-1]}，报告 {args.output / 'report.md'}")
        return 0
    except (OSError, ValueError, ArithmeticError) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2
