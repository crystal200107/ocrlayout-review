#!/usr/bin/env python3
"""Prepare a multimodal review packet for PaddleOCR-VL layout/OCR audits."""

from __future__ import annotations

import argparse
import html
import json
import math
import os
import re
import sys
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

try:
    from PIL import Image, ImageDraw, ImageFont
except Exception:  # pragma: no cover - optional dependency
    Image = None
    ImageDraw = None
    ImageFont = None


Block = Dict[str, Any]


def load_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def clean_label(label: Any) -> str:
    return str(label or "unknown").strip() or "unknown"


def as_float_list(value: Any) -> List[float]:
    if value is None:
        return []
    if isinstance(value, str):
        value = re.sub(r"np\.float\d*\(([^)]+)\)", r"\1", value)
        nums = re.findall(r"-?\d+(?:\.\d+)?", value)
        return [float(x) for x in nums]
    if isinstance(value, Sequence) and not isinstance(value, (bytes, bytearray)):
        out: List[float] = []
        for item in value:
            try:
                out.append(float(item))
            except Exception:
                pass
        return out
    return []


def bbox_from_poly(poly: Sequence[float]) -> Optional[List[float]]:
    nums = as_float_list(poly)
    if len(nums) < 4:
        return None
    xs = nums[0::2]
    ys = nums[1::2]
    return [min(xs), min(ys), max(xs), max(ys)]


def normalize_bbox(value: Any) -> Optional[List[float]]:
    nums = as_float_list(value)
    if len(nums) < 4:
        return None
    x1, y1, x2, y2 = nums[:4]
    return [min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2)]


def clean_content(text: str) -> str:
    lines = []
    for line in text.splitlines():
        stripped = line.strip().strip(",")
        if re.fullmatch(r"#{5,}", stripped):
            continue
        lines.append(line.rstrip())
    return "\n".join(lines).strip()


def bbox_iou(a: Sequence[float], b: Sequence[float]) -> float:
    ax1, ay1, ax2, ay2 = a
    bx1, by1, bx2, by2 = b
    ix1, iy1 = max(ax1, bx1), max(ay1, by1)
    ix2, iy2 = min(ax2, bx2), min(ay2, by2)
    iw, ih = max(0.0, ix2 - ix1), max(0.0, iy2 - iy1)
    inter = iw * ih
    area_a = max(0.0, ax2 - ax1) * max(0.0, ay2 - ay1)
    area_b = max(0.0, bx2 - bx1) * max(0.0, by2 - by1)
    denom = area_a + area_b - inter
    return inter / denom if denom else 0.0


def parse_parsing_block(text: str) -> List[Block]:
    pattern = re.compile(
        r"label:\s*(?P<label>[^\n]+)\s*\n"
        r"bbox:\s*(?P<bbox>\[[^\]]+\])\s*\n"
        r"content:\s*(?P<content>.*?)(?=\n#{5,}|\Z)",
        re.DOTALL,
    )
    blocks: List[Block] = []
    for match in pattern.finditer(text):
        bbox = normalize_bbox(match.group("bbox"))
        if not bbox:
            continue
        content = clean_content(match.group("content"))
        blocks.append(
            {
                "label": clean_label(match.group("label")),
                "bbox": bbox,
                "text": content,
                "source": "parsing_res_list",
            }
        )
    return blocks


def parsing_blocks_from_value(value: Any) -> List[Block]:
    blocks: List[Block] = []
    if isinstance(value, list):
        for item in value:
            blocks.extend(parse_parsing_block(str(item)))
    elif isinstance(value, str):
        blocks.extend(parse_parsing_block(value))
    return blocks


def attach_text_from_parsing(blocks: List[Block], parsing_blocks: List[Block]) -> None:
    unused = parsing_blocks[:]
    for block in blocks:
        bbox = block.get("bbox")
        if not bbox:
            continue
        best_idx = None
        best_iou = 0.0
        for i, parsed in enumerate(unused):
            iou = bbox_iou(bbox, parsed["bbox"])
            if iou > best_iou:
                best_idx = i
                best_iou = iou
        if best_idx is not None and best_iou >= 0.80:
            parsed = unused.pop(best_idx)
            block.setdefault("text", parsed.get("text", ""))
            block.setdefault("text_match_iou", round(best_iou, 4))
    for parsed in unused:
        parsed["unmatched_parsing_block"] = True
        blocks.append(parsed)


def blocks_from_paddle_page(page: Dict[str, Any], warnings: List[str]) -> List[Block]:
    blocks: List[Block] = []
    layout = page.get("layout_det_res") or {}
    boxes = layout.get("boxes") if isinstance(layout, dict) else None
    if isinstance(boxes, list):
        for idx, box in enumerate(boxes):
            if not isinstance(box, dict):
                continue
            bbox = normalize_bbox(box.get("coordinate"))
            if not bbox and box.get("polygon_points"):
                bbox = bbox_from_poly(as_float_list(box.get("polygon_points")))
            if not bbox:
                warnings.append(f"Skipped box {idx}: missing coordinate.")
                continue
            poly = box.get("polygon_points")
            blocks.append(
                {
                    "label": clean_label(box.get("label")),
                    "bbox": bbox,
                    "polygon": as_float_list(poly) if poly else None,
                    "score": box.get("score"),
                    "cls_id": box.get("cls_id"),
                    "order": box.get("order"),
                    "source": "layout_det_res.boxes",
                }
            )
    parsing_blocks = parsing_blocks_from_value(page.get("parsing_res_list"))
    if blocks:
        attach_text_from_parsing(blocks, parsing_blocks)
    elif parsing_blocks:
        warnings.append("No layout_det_res.boxes found; using parsing_res_list blocks.")
        blocks = parsing_blocks
    return blocks


def blocks_from_omnidoc_page(page: Dict[str, Any], warnings: List[str]) -> List[Block]:
    blocks: List[Block] = []
    dets = page.get("layout_dets")
    if not isinstance(dets, list):
        return blocks
    for idx, det in enumerate(dets):
        if not isinstance(det, dict):
            continue
        if det.get("ignore") is True:
            continue
        poly = as_float_list(det.get("poly"))
        bbox = bbox_from_poly(poly)
        if not bbox:
            warnings.append(f"Skipped layout_dets[{idx}]: missing poly.")
            continue
        blocks.append(
            {
                "label": clean_label(det.get("category_type")),
                "bbox": bbox,
                "polygon": poly,
                "text": det.get("text", ""),
                "order": det.get("order"),
                "anno_id": det.get("anno_id"),
                "source": "layout_dets",
            }
        )
    return blocks


def blocks_from_serialized_dump(obj: Dict[str, Any], warnings: List[str]) -> List[Block]:
    texts: List[str] = []
    for key in ("_save_funcs",):
        value = obj.get(key)
        if isinstance(value, list):
            texts.extend(str(v) for v in value)
        elif value:
            texts.append(str(value))
    blocks: List[Block] = []
    for text in texts:
        blocks.extend(parse_parsing_block(text))
    deduped: List[Block] = []
    seen = set()
    for block in blocks:
        bbox = tuple(round(float(v), 2) for v in block.get("bbox", []))
        key = (block.get("label"), bbox, block.get("text", ""))
        if key in seen:
            continue
        seen.add(key)
        deduped.append(block)
    blocks = deduped
    if blocks:
        warnings.append("Recovered blocks from serialized PaddleOCR object dump.")
    return blocks


def normalize_pages(data: Any) -> Tuple[List[Dict[str, Any]], List[str]]:
    warnings: List[str] = []
    raw_pages = data if isinstance(data, list) else [data]
    pages: List[Dict[str, Any]] = []
    for page_index, raw in enumerate(raw_pages):
        if not isinstance(raw, dict):
            warnings.append(f"Skipped page {page_index}: expected object.")
            continue
        blocks = blocks_from_paddle_page(raw, warnings)
        if not blocks:
            blocks = blocks_from_omnidoc_page(raw, warnings)
        if not blocks:
            blocks = blocks_from_serialized_dump(raw, warnings)
        page_info = raw.get("page_info") if isinstance(raw.get("page_info"), dict) else {}
        pages.append(
            {
                "page_index": raw.get("page_index", page_index),
                "input_path": raw.get("input_path") or page_info.get("image_path"),
                "width": raw.get("width") or page_info.get("width"),
                "height": raw.get("height") or page_info.get("height"),
                "blocks": blocks,
            }
        )
    return pages, warnings


def strip_copy_suffix(stem: str) -> str:
    return re.sub(r"\s+\(\d+\)$", "", stem)


def image_candidates(json_path: Path, data: Any) -> Iterable[Path]:
    directory = json_path.parent
    stems = [json_path.stem, strip_copy_suffix(json_path.stem)]
    expanded: List[str] = []
    for stem in stems:
        expanded.append(stem)
        expanded.append(re.sub(r"_result$", "", stem))
        expanded.append(re.sub(r"_res$", "", stem))
    suffixes = [".png", ".jpg", ".jpeg", ".webp"]
    for stem in dict.fromkeys(expanded):
        variants = [
            stem,
            f"{stem}_res",
            f"{stem}_result_annotated",
            re.sub(r"_result$", "_res", stem),
            re.sub(r"_result$", "_result_annotated", stem),
        ]
        for variant in dict.fromkeys(variants):
            for suffix in suffixes:
                yield directory / f"{variant}{suffix}"
    raw_pages = data if isinstance(data, list) else [data]
    for raw in raw_pages:
        if isinstance(raw, dict) and raw.get("input_path"):
            p = Path(str(raw["input_path"]))
            yield p
            yield directory / p.name


def classify_image_role(path: Path, user_supplied: bool = False) -> str:
    if user_supplied:
        return "user_supplied"
    stem = path.stem.lower()
    preview_markers = (
        "_res",
        "_result_annotated",
        "annotated",
        "layout_det_res",
        "result_with_boxes",
        "masks_vis",
    )
    if any(marker in stem for marker in preview_markers):
        return "prediction_preview"
    return "source_candidate"


def existing_image_candidates(json_path: Path, data: Any) -> List[Dict[str, str]]:
    seen = set()
    found: List[Dict[str, str]] = []
    for candidate in image_candidates(json_path, data):
        if candidate.exists() and candidate.is_file():
            resolved = candidate.resolve()
            if resolved in seen:
                continue
            seen.add(resolved)
            found.append({"path": str(resolved), "role": classify_image_role(resolved)})
    return found


def find_image(json_path: Path, data: Any) -> Optional[Path]:
    candidates = existing_image_candidates(json_path, data)
    if not candidates:
        return None
    for candidate in candidates:
        if candidate["role"] == "source_candidate":
            return Path(candidate["path"])
    return Path(candidates[0]["path"])


def safe_name(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", text).strip("_")[:80] or "block"


def validate_blocks(blocks: List[Block], width: Optional[int], height: Optional[int]) -> List[str]:
    warnings: List[str] = []
    for i, block in enumerate(blocks, start=1):
        bbox = block.get("bbox") or []
        if len(bbox) != 4:
            warnings.append(f"block-{i:03d}: invalid bbox.")
            continue
        x1, y1, x2, y2 = bbox
        if x2 <= x1 or y2 <= y1:
            warnings.append(f"block-{i:03d}: non-positive bbox area.")
        if width and (x1 < 0 or x2 > width):
            warnings.append(f"block-{i:03d}: bbox exceeds image width.")
        if height and (y1 < 0 or y2 > height):
            warnings.append(f"block-{i:03d}: bbox exceeds image height.")
    duplicate_warnings = 0
    duplicate_cap = 50
    for i in range(len(blocks)):
        a = blocks[i].get("bbox")
        if not a:
            continue
        for j in range(i + 1, len(blocks)):
            b = blocks[j].get("bbox")
            if not b:
                continue
            iou = bbox_iou(a, b)
            if iou >= 0.85:
                duplicate_warnings += 1
                if duplicate_warnings <= duplicate_cap:
                    warnings.append(f"block-{i+1:03d} and block-{j+1:03d}: near-duplicate boxes, IoU={iou:.2f}.")
    if duplicate_warnings > duplicate_cap:
        warnings.append(f"Suppressed {duplicate_warnings - duplicate_cap} additional near-duplicate box warnings.")
    return warnings


def draw_overlay(image_path: Path, blocks: List[Block], out_path: Path) -> Optional[Tuple[int, int]]:
    if Image is None:
        return None
    img = Image.open(image_path).convert("RGB")
    draw = ImageDraw.Draw(img)
    font = ImageFont.load_default() if ImageFont else None
    palette = ["red", "blue", "green", "purple", "orange", "teal", "magenta", "brown"]
    for idx, block in enumerate(blocks, start=1):
        bbox = block.get("bbox")
        if not bbox:
            continue
        color = palette[(idx - 1) % len(palette)]
        x1, y1, x2, y2 = [float(v) for v in bbox]
        draw.rectangle([x1, y1, x2, y2], outline=color, width=3)
        label = f"{idx:03d} {block.get('label', 'unknown')}"
        draw.rectangle([x1, max(0, y1 - 14), x1 + min(220, 7 * len(label)), y1], fill=color)
        draw.text((x1 + 2, max(0, y1 - 13)), label, fill="white", font=font)
    img.save(out_path)
    return img.size


def read_png_size(path: Path) -> Optional[Tuple[int, int]]:
    with path.open("rb") as f:
        header = f.read(24)
    if header.startswith(b"\x89PNG\r\n\x1a\n") and len(header) >= 24:
        return (int.from_bytes(header[16:20], "big"), int.from_bytes(header[20:24], "big"))
    return None


def read_jpeg_size(path: Path) -> Optional[Tuple[int, int]]:
    sof_markers = set(range(0xC0, 0xC4)) | set(range(0xC5, 0xC8)) | set(range(0xC9, 0xCC)) | set(range(0xCD, 0xD0))
    with path.open("rb") as f:
        if f.read(2) != b"\xff\xd8":
            return None
        while True:
            marker_start = f.read(1)
            if not marker_start:
                return None
            if marker_start != b"\xff":
                continue
            marker = f.read(1)
            while marker == b"\xff":
                marker = f.read(1)
            if not marker:
                return None
            marker_int = marker[0]
            if marker_int in (0xD8, 0xD9):
                continue
            length_bytes = f.read(2)
            if len(length_bytes) != 2:
                return None
            length = int.from_bytes(length_bytes, "big")
            if marker_int in sof_markers:
                data = f.read(5)
                if len(data) != 5:
                    return None
                return (int.from_bytes(data[3:5], "big"), int.from_bytes(data[1:3], "big"))
            f.seek(max(0, length - 2), os.SEEK_CUR)


def read_image_size(path: Path) -> Optional[Tuple[int, int]]:
    suffix = path.suffix.lower()
    try:
        if suffix == ".png":
            return read_png_size(path)
        if suffix in {".jpg", ".jpeg"}:
            return read_jpeg_size(path)
    except Exception:
        return None
    return None


def draw_svg_overlay(
    image_path: Path,
    blocks: List[Block],
    out_path: Path,
    width: Optional[int],
    height: Optional[int],
) -> Optional[Tuple[int, int]]:
    size = read_image_size(image_path)
    if size:
        width, height = size
    if not width or not height:
        max_x = max((float((b.get("bbox") or [0, 0, 0, 0])[2]) for b in blocks), default=0)
        max_y = max((float((b.get("bbox") or [0, 0, 0, 0])[3]) for b in blocks), default=0)
        width = int(max_x) if max_x else 1000
        height = int(max_y) if max_y else 1000
    palette = ["#dc2626", "#2563eb", "#16a34a", "#9333ea", "#ea580c", "#0f766e", "#c026d3", "#92400e"]
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{int(width)}" height="{int(height)}" viewBox="0 0 {int(width)} {int(height)}">',
        f'<image href="{html.escape(image_path.as_uri())}" x="0" y="0" width="{int(width)}" height="{int(height)}" preserveAspectRatio="none"/>',
    ]
    for idx, block in enumerate(blocks, start=1):
        bbox = block.get("bbox")
        if not bbox:
            continue
        color = palette[(idx - 1) % len(palette)]
        x1, y1, x2, y2 = [float(v) for v in bbox]
        label = html.escape(f"{idx:03d} {block.get('label', 'unknown')}")
        text_width = min(260, max(50, 7 * len(label)))
        parts.append(f'<rect x="{x1:.2f}" y="{y1:.2f}" width="{max(0.0, x2 - x1):.2f}" height="{max(0.0, y2 - y1):.2f}" fill="none" stroke="{color}" stroke-width="3"/>')
        parts.append(f'<rect x="{x1:.2f}" y="{max(0.0, y1 - 18):.2f}" width="{text_width}" height="18" fill="{color}" opacity="0.92"/>')
        parts.append(f'<text x="{x1 + 3:.2f}" y="{max(12.0, y1 - 5):.2f}" fill="white" font-family="Arial, sans-serif" font-size="12">{label}</text>')
    parts.append("</svg>")
    out_path.write_text("\n".join(parts), encoding="utf-8")
    return (int(width), int(height))


def write_crops(image_path: Path, blocks: List[Block], out_dir: Path, max_crops: int, padding: int) -> None:
    if Image is None or max_crops <= 0:
        return
    img = Image.open(image_path).convert("RGB")
    out_dir.mkdir(parents=True, exist_ok=True)
    width, height = img.size
    for idx, block in enumerate(blocks[:max_crops], start=1):
        bbox = block.get("bbox")
        if not bbox:
            continue
        x1, y1, x2, y2 = [int(round(float(v))) for v in bbox]
        x1 = max(0, x1 - padding)
        y1 = max(0, y1 - padding)
        x2 = min(width, x2 + padding)
        y2 = min(height, y2 + padding)
        if x2 <= x1 or y2 <= y1:
            continue
        name = f"block-{idx:03d}_{safe_name(str(block.get('label', 'unknown')))}.png"
        img.crop((x1, y1, x2, y2)).save(out_dir / name)
        block["crop"] = str(Path("crops") / name)


def ordered_blocks(blocks: List[Block]) -> List[Block]:
    def key(item: Tuple[int, Block]) -> Tuple[float, float, int]:
        idx, block = item
        order = block.get("order")
        if isinstance(order, (int, float)) and not math.isnan(float(order)):
            return (float(order), 0.0, idx)
        bbox = block.get("bbox") or [0, 0, 0, 0]
        return (float(bbox[1]), float(bbox[0]), idx)

    return [block for _, block in sorted(enumerate(blocks), key=key)]


def block_text_snippet(block: Block, limit: int = 80) -> str:
    text = str(block.get("text", "") or "").replace("\n", " ").strip()
    return text[: limit - 1] + "..." if len(text) > limit else text


def write_blocks_md(out_path: Path, manifest: Dict[str, Any]) -> None:
    blocks = manifest.get("blocks", [])
    label_counts: Dict[str, int] = {}
    for block in blocks:
        label = str(block.get("label", "unknown"))
        label_counts[label] = label_counts.get(label, 0) + 1
    label_summary = ", ".join(f"{label}: {count}" for label, count in sorted(label_counts.items()))
    lines = [
        "# Normalized Blocks",
        "",
        f"- Source JSON: `{manifest.get('source_json')}`",
        f"- Paired image: `{manifest.get('source_image')}`",
        f"- Image role: `{manifest.get('image_role')}`",
        f"- Page size: {manifest.get('width')} x {manifest.get('height')}",
        f"- Block count: {manifest.get('block_count')}",
        f"- Label counts: {label_summary or 'none'}",
        "",
    ]
    warnings = manifest.get("warnings") or []
    if warnings:
        lines.extend(["## Warnings", ""])
        lines.extend(f"- {warning}" for warning in warnings)
        lines.append("")
    lines.extend([
        "## Blocks",
        "",
        "| id | label | score | bbox | text snippet |",
        "|---|---|---:|---|---|",
    ])
    for block in blocks:
        bbox = block.get("bbox") or []
        bbox_text = ", ".join(str(int(round(float(v)))) for v in bbox[:4])
        snippet = block_text_snippet(block).replace("|", "\\|")
        score = block.get("score")
        score_text = "" if score is None else f"{float(score):.3f}"
        lines.append(f"| {block.get('id')} | {block.get('label')} | {score_text} | [{bbox_text}] | {snippet} |")
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_review_prompt(out_path: Path, manifest_name: str, overlay_name: Optional[str], image_role: str) -> None:
    overlay_line = f"- Inspect `{overlay_name}` for numbered predicted regions." if overlay_name else "- No overlay was rendered; inspect the source image and manifest coordinates."
    image_role_line = "- The paired image is likely a model-rendered prediction preview; do not treat colored boxes or labels as document content." if image_role == "prediction_preview" else "- The paired image is expected to be a clean source candidate unless the manifest says otherwise."
    text = f"""# PaddleOCR-VL Layout/OCR Review Packet

Use the source page image as ground truth and `{manifest_name}` as the normalized prediction data.
{overlay_line}
- Read `blocks.md` for a compact block table and warnings.
{image_role_line}
- Review position accuracy, type accuracy, and OCR accuracy independently.
- For each major issue, cite the block id and visible evidence.
- Do not trust confidence scores without visual verification.
- Return Summary, Block Issues, and Metrics as described by the skill.
"""
    out_path.write_text(text, encoding="utf-8")


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", required=True, dest="json_path", help="PaddleOCR-VL or benchmark JSON file.")
    parser.add_argument("--image", help="Source page image. If omitted, nearby files are autodetected.")
    parser.add_argument("--reference-json", help="Optional ground-truth/reference JSON to record in the manifest.")
    parser.add_argument("--out", required=True, help="Output directory for manifest, overlay, crops, and prompt.")
    parser.add_argument("--max-crops", type=int, default=80, help="Maximum block crops to write when Pillow is installed.")
    parser.add_argument("--crop-padding", type=int, default=8, help="Padding in pixels around each crop.")
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)
    json_path = Path(args.json_path).expanduser().resolve()
    out_dir = Path(args.out).expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    data = load_json(json_path)
    pages, warnings = normalize_pages(data)
    if not pages:
        raise SystemExit("No supported pages found in JSON.")

    paired_images = existing_image_candidates(json_path, data)
    image_path = Path(args.image).expanduser().resolve() if args.image else find_image(json_path, data)
    image_role = classify_image_role(image_path, user_supplied=bool(args.image)) if image_path else "missing"
    if image_path and not image_path.exists():
        warnings.append(f"Image path does not exist: {image_path}")
        image_path = None
        image_role = "missing"
    if image_role == "prediction_preview":
        warnings.append("Paired image appears to be a prediction preview, not a clean source image; pass --image with the original page for stricter visual review.")

    page = pages[0]
    blocks = ordered_blocks(page["blocks"])
    for idx, block in enumerate(blocks, start=1):
        block["id"] = f"block-{idx:03d}"

    image_size = None
    overlay_name = None
    if image_path:
        overlay_path = out_dir / "overlay.png"
        image_size = draw_overlay(image_path, blocks, overlay_path)
        if image_size:
            overlay_name = "overlay.png"
            write_crops(image_path, blocks, out_dir / "crops", args.max_crops, args.crop_padding)
            page["width"], page["height"] = image_size
        else:
            svg_path = out_dir / "overlay.svg"
            image_size = draw_svg_overlay(image_path, blocks, svg_path, page.get("width"), page.get("height"))
            if image_size:
                overlay_name = "overlay.svg"
                page["width"], page["height"] = image_size
    warnings.extend(validate_blocks(blocks, page.get("width"), page.get("height")))

    manifest = {
        "source_json": str(json_path),
        "source_image": str(image_path) if image_path else None,
        "image_role": image_role,
        "paired_images": paired_images,
        "reference_json": str(Path(args.reference_json).expanduser().resolve()) if args.reference_json else None,
        "page_index": page.get("page_index"),
        "width": page.get("width"),
        "height": page.get("height"),
        "block_count": len(blocks),
        "blocks": blocks,
        "warnings": warnings,
        "notes": [
            "Use source_image as visual ground truth.",
            "overlay.png, overlay.svg, and crops are aids generated from predicted geometry.",
        ],
    }
    manifest_path = out_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    write_blocks_md(out_dir / "blocks.md", manifest)
    write_review_prompt(out_dir / "review_prompt.md", "manifest.json", overlay_name, image_role)

    print(json.dumps({
        "out": str(out_dir),
        "manifest": str(manifest_path),
        "overlay": str(out_dir / overlay_name) if overlay_name else None,
        "blocks": len(blocks),
        "warnings": warnings,
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
