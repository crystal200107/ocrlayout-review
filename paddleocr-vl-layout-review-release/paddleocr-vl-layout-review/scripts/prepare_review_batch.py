#!/usr/bin/env python3
"""Build review packets for many PaddleOCR-VL result JSON files."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Dict, List, Optional, Sequence

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

import prepare_review_pack  # noqa: E402


def safe_dir_name(path: Path) -> str:
    stem = re.sub(r"\s+\(\d+\)$", "", path.stem)
    stem = re.sub(r"[^A-Za-z0-9_.\-\u4e00-\u9fff]+", "_", stem).strip("_")
    return stem[:120] or "page"


def discover_jsons(directory: Path, pattern: str, limit: Optional[int]) -> List[Path]:
    jsons = sorted(p for p in directory.glob(pattern) if p.is_file())
    if limit is not None:
        jsons = jsons[:limit]
    return jsons


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dir", required=True, dest="directory", help="Directory containing PaddleOCR-VL result JSON files.")
    parser.add_argument("--out", required=True, help="Output directory for per-page review packets.")
    parser.add_argument("--pattern", default="*_result*.json", help="Glob pattern for result files.")
    parser.add_argument("--limit", type=int, help="Maximum files to process.")
    parser.add_argument("--max-crops", type=int, default=0, help="Maximum crops per page. Defaults to 0 for fast batch runs.")
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)
    directory = Path(args.directory).expanduser().resolve()
    out_dir = Path(args.out).expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    results: List[Dict[str, object]] = []
    for json_path in discover_jsons(directory, args.pattern, args.limit):
        page_out = out_dir / safe_dir_name(json_path)
        try:
            prepare_review_pack.main([
                "--json",
                str(json_path),
                "--out",
                str(page_out),
                "--max-crops",
                str(args.max_crops),
            ])
            manifest_path = page_out / "manifest.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            results.append(
                {
                    "json": str(json_path),
                    "out": str(page_out),
                    "blocks": manifest.get("block_count", 0),
                    "image_role": manifest.get("image_role"),
                    "source_image": manifest.get("source_image"),
                    "warning_count": len(manifest.get("warnings") or []),
                    "warnings": manifest.get("warnings") or [],
                }
            )
        except SystemExit as exc:
            results.append({"json": str(json_path), "out": str(page_out), "error": f"SystemExit: {exc}"})
        except Exception as exc:
            results.append({"json": str(json_path), "out": str(page_out), "error": f"{type(exc).__name__}: {exc}"})

    summary = {
        "input_dir": str(directory),
        "pattern": args.pattern,
        "count": len(results),
        "results": results,
    }
    (out_dir / "batch_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    lines = [
        "# PaddleOCR-VL Review Batch Summary",
        "",
        f"- Input dir: `{directory}`",
        f"- Pattern: `{args.pattern}`",
        f"- Files processed: {len(results)}",
        "",
        "| file | blocks | image role | warnings | output |",
        "|---|---:|---|---:|---|",
    ]
    for item in results:
        filename = Path(str(item["json"])).name
        out = item.get("out", "")
        if "error" in item:
            error = str(item.get("error", "")).replace("|", "\\|")
            lines.append(f"| {filename} |  | error: {error} | 1 | `{out}` |")
        else:
            lines.append(f"| {filename} | {item.get('blocks', 0)} | {item.get('image_role', '')} | {item.get('warning_count', 0)} | `{out}` |")
    (out_dir / "batch_summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(json.dumps({"out": str(out_dir), "count": len(results)}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
