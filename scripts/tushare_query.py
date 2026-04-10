#!/Users/jingyuan/miniconda3/envs/tushare/bin/python3
"""Tushare Pro query interface for market-analyst skill.

Usage:
    ./scripts/tushare_query.py <command> [options]

Commands:
    stock-info   --ts_code CODE | --name NAME
    daily        --ts_code CODE --start YYYYMMDD --end YYYYMMDD [--limit N]
    financials   --ts_code CODE [--periods N] [--type income|balance|cashflow]
    indicators   --ts_code CODE [--periods N]
    index        --ts_code CODE --start YYYYMMDD --end YYYYMMDD [--limit N]
    concept      [--name NAME]  (list all if no name; show members if name given)

Token: reads TUSHARE_TOKEN from environment variable.
Output: JSON to stdout. On error, returns {"error": ..., "fallback": [...]}.
"""

import argparse
import json
import os
import sys


def _out(obj):
    print(json.dumps(obj, ensure_ascii=False, default=str))


def err(msg: str, fallback=None):
    out = {"error": msg}
    if fallback:
        out["fallback"] = fallback
    _out(out)
    sys.exit(1)


def _fallback_for(command, **kw):
    code = kw.get("ts_code", "")
    name = kw.get("name", "")
    label = name or code

    mapping = {
        "stock-info": [
            f'site:eastmoney.com "{label}" 基本信息 行业',
            f'site:cninfo.com.cn "{label}" 公司简介',
        ],
        "daily": [
            f'site:eastmoney.com "{label}" 日K 行情',
            f'site:finance.sina.com.cn "{label}" 历史行情',
        ],
        "financials": [
            f'site:eastmoney.com "{label}" 财务报表 年报',
            f'site:cninfo.com.cn "{label}" 年度报告',
        ],
        "indicators": [
            f'site:eastmoney.com "{label}" ROE 毛利率 财务指标',
            f'site:cninfo.com.cn "{label}" 主要财务指标',
        ],
        "index": [
            f'site:eastmoney.com "{label}" 指数行情',
        ],
        "concept": [
            f'site:eastmoney.com "{label}" 概念板块 成分股',
        ],
    }
    return mapping.get(command, [f'site:eastmoney.com "{label}"'])


def init_api():
    token = os.environ.get("TUSHARE_TOKEN")
    if not token:
        err("TUSHARE_TOKEN not set. Run: export TUSHARE_TOKEN='your_token'")
    try:
        import tushare as ts
    except ImportError:
        err("tushare not installed. Run: pip3 install tushare")
    return ts.pro_api(token)


def safe_call(func, command, fallback_kw, *args, **kwargs):
    try:
        return func(*args, **kwargs)
    except Exception as e:
        msg = str(e)
        if "积分" in msg or "权限" in msg:
            hint = f"Tushare permission denied (insufficient points): {msg}"
        elif "频率" in msg or "limit" in msg.lower():
            hint = f"Tushare rate limit exceeded: {msg}"
        elif "timed out" in msg.lower() or "timeout" in msg.lower():
            hint = f"Tushare request timed out: {msg}"
        else:
            hint = f"Tushare API error: {msg}"
        err(hint, fallback=_fallback_for(command, **fallback_kw))


def to_json(df, limit=None):
    if df is None or df.empty:
        return {"data": [], "count": 0}
    if limit:
        df = df.head(limit)
    records = df.to_dict(orient="records")
    return {"data": records, "count": len(records)}


# ── Commands ──────────────────────────────────────────────

def cmd_stock_info(pro, args):
    params = {"fields": "ts_code,symbol,name,area,industry,market,list_date,list_status"}
    if args.ts_code:
        params["ts_code"] = args.ts_code
    if args.name:
        params["name"] = args.name
    if not args.ts_code and not args.name:
        params["list_status"] = "L"
    fb = {"ts_code": args.ts_code or "", "name": args.name or ""}
    df = safe_call(pro.stock_basic, "stock-info", fb, **params)
    _out(to_json(df, args.limit))


def cmd_daily(pro, args):
    params = {"ts_code": args.ts_code}
    if args.start:
        params["start_date"] = args.start
    if args.end:
        params["end_date"] = args.end
    fb = {"ts_code": args.ts_code}
    df = safe_call(pro.daily, "daily", fb, **params)
    _out(to_json(df, args.limit))


def cmd_financials(pro, args):
    api_map = {"income": "income", "balance": "balancesheet", "cashflow": "cashflow"}
    report_type = args.type or "income"
    api_name = api_map.get(report_type)
    if not api_name:
        err(f"Unknown type: {report_type}. Use income|balance|cashflow")
    fb = {"ts_code": args.ts_code}
    df = safe_call(pro.query, "financials", fb, api_name, ts_code=args.ts_code)
    if df is not None and not df.empty:
        df = df.head(args.periods or 4)
    _out(to_json(df))


def cmd_indicators(pro, args):
    fb = {"ts_code": args.ts_code}
    df = safe_call(pro.fina_indicator, "indicators", fb, ts_code=args.ts_code)
    if df is not None and not df.empty:
        df = df.head(args.periods or 4)
    _out(to_json(df))


def cmd_index(pro, args):
    params = {"ts_code": args.ts_code}
    if args.start:
        params["start_date"] = args.start
    if args.end:
        params["end_date"] = args.end
    fb = {"ts_code": args.ts_code}
    df = safe_call(pro.index_daily, "index", fb, **params)
    _out(to_json(df, args.limit))


def cmd_concept(pro, args):
    fb = {"name": args.name or ""}
    if args.name:
        concepts = safe_call(pro.concept, "concept", fb, src="ts")
        if concepts is None or concepts.empty:
            err("Failed to fetch concept list", fallback=_fallback_for("concept", name=args.name))
        match = concepts[concepts["name"].str.contains(args.name, na=False)]
        if match.empty:
            err(f"Concept '{args.name}' not found", fallback=_fallback_for("concept", name=args.name))
        concept_id = match.iloc[0]["code"]
        df = safe_call(pro.concept_detail, "concept", fb, id=concept_id, fields="ts_code,name,in_date,out_date")
        _out(to_json(df))
    else:
        df = safe_call(pro.concept, "concept", fb, src="ts")
        _out(to_json(df))


# ── CLI ───────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="Tushare query for market-analyst")
    sub = parser.add_subparsers(dest="command")

    p_info = sub.add_parser("stock-info")
    p_info.add_argument("--ts_code")
    p_info.add_argument("--name")
    p_info.add_argument("--limit", type=int, default=20)

    p_daily = sub.add_parser("daily")
    p_daily.add_argument("--ts_code", required=True)
    p_daily.add_argument("--start")
    p_daily.add_argument("--end")
    p_daily.add_argument("--limit", type=int, default=60)

    p_fin = sub.add_parser("financials")
    p_fin.add_argument("--ts_code", required=True)
    p_fin.add_argument("--periods", type=int, default=4)
    p_fin.add_argument("--type", default="income", choices=["income", "balance", "cashflow"])

    p_ind = sub.add_parser("indicators")
    p_ind.add_argument("--ts_code", required=True)
    p_ind.add_argument("--periods", type=int, default=4)

    p_idx = sub.add_parser("index")
    p_idx.add_argument("--ts_code", required=True)
    p_idx.add_argument("--start")
    p_idx.add_argument("--end")
    p_idx.add_argument("--limit", type=int, default=60)

    p_concept = sub.add_parser("concept")
    p_concept.add_argument("--name")

    args = parser.parse_args()
    if not args.command:
        parser.print_help()
        sys.exit(1)

    pro = init_api()
    dispatch = {
        "stock-info": cmd_stock_info,
        "daily": cmd_daily,
        "financials": cmd_financials,
        "indicators": cmd_indicators,
        "index": cmd_index,
        "concept": cmd_concept,
    }
    dispatch[args.command](pro, args)


if __name__ == "__main__":
    main()
