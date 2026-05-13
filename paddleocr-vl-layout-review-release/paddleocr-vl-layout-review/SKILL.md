---
name: paddleocr-vl-layout-review
description: Audit PaddleOCR-VL document layout analysis outputs against source page images or annotated result images. Use when reviewing PaddleOCR/PaddleOCR-VL result JSON, *_result.json, *_res.jpg, *_result_annotated.png, OmniDocBench-style layout_dets JSON, bounding boxes, layout labels, reading order, tables, figures, formulas, and OCR text accuracy.
---

# PaddleOCR-VL Layout Review

## Core Workflow

1. Locate the source image, PaddleOCR-VL result JSON, and any annotated preview image. If the user provides only a directory, pair files by shared stem patterns such as `*_result.json`, `*_res.jpg`, `*_result_annotated.png`, and the original page image.
2. Run `scripts/prepare_review_pack.py` to normalize the result into a review packet:

```bash
python3 /path/to/paddleocr-vl-layout-review/scripts/prepare_review_pack.py \
  --json /path/to/page_result.json \
  --out /tmp/paddleocr-review/page_result
```

Add `--image /path/to/page.png` when autodetection picks the wrong image. Add `--reference-json /path/to/ground_truth.json` when a labeled benchmark file is available.

For a directory of outputs, run:

```bash
python3 /path/to/paddleocr-vl-layout-review/scripts/prepare_review_batch.py \
  --dir /path/to/results \
  --out /tmp/paddleocr-review-batch \
  --limit 20
```

3. Open `review_prompt.md`, `blocks.md`, `manifest.json`, `overlay.png` or `overlay.svg`, and selected crop images from the output directory. Use the source image as the visual authority. Treat annotated previews as hints, not ground truth.
4. Apply the rubric in `references/review-rubric.md`. Read `references/schemas.md` when the JSON shape is unfamiliar.
5. Return a compact audit report with page-level scores, block-level issues, evidence, and fix recommendations. Prefer Chinese output when the source documents or user request are Chinese.

## Review Standards

Always judge three independent dimensions:

- `position_accuracy`: whether every box/polygon tightly covers the intended visual region without clipping, excessive whitespace, wrong column/row span, or crossing into neighbors.
- `type_accuracy`: whether the predicted label matches the semantic role of the region, including title, paragraph text, header/footer, table, figure, caption, formula, stamp/seal, page number, and footnote.
- `ocr_accuracy`: whether the extracted text preserves characters, numbers, punctuation, reading order, table structure, and line grouping.

Do not rely only on model confidence. A high-confidence box can still be wrong. Do not mark OCR correct when the box is correct but text is missing, hallucinated, reordered, or assigned to the wrong block.

When `manifest.json` says `image_role` is `prediction_preview`, the paired image may already contain model-drawn boxes. Use it for orientation only and state lower confidence in visual position judgments unless a clean source image is supplied with `--image`.

## Required Output

Use this structure unless the user requests another format:

```markdown
## Summary
- Overall: pass | minor issues | major issues | fail
- Position / Type / OCR: 0-100 each
- Main risks: ...

## Block Issues
| id | label | severity | dimension | evidence | recommendation |
|---|---|---|---|---|---|

## Metrics
{ "position_accuracy": 0, "type_accuracy": 0, "ocr_accuracy": 0, "critical_issue_count": 0 }
```

Severity levels:

- `critical`: unusable output, missing major region, wrong page, unreadable OCR, or table/figure fundamentally broken.
- `major`: wrong semantic class, badly shifted box, merged/split block that harms downstream parsing, or material OCR corruption.
- `minor`: slightly loose/tight box, harmless order issue, small punctuation or spacing error.

## Batch Review

For multiple pages, prepare one review packet per page and produce both per-page findings and a cross-page trend summary. Sample heavily first when there are many pages, then inspect pages with low confidence, dense tables, multi-column layouts, or mixed Chinese/English/numeric content.

## Resources

- `scripts/prepare_review_pack.py`: normalize PaddleOCR-VL/OmniDocBench JSON, find paired images, render PNG overlays/crops when Pillow is available, fall back to SVG overlays without extra dependencies, and emit a model-ready prompt.
- `scripts/prepare_review_batch.py`: build multiple review packets from a directory and emit `batch_summary.json` plus a human-readable `batch_summary.md`.
- `references/review-rubric.md`: scoring rules, issue taxonomy, and report schema.
- `references/schemas.md`: supported JSON formats and pairing conventions.
