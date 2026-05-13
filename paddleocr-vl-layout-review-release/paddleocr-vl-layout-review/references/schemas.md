# Supported Schemas

## PaddleOCR-VL Result JSON

Common page-level keys:

- `input_path`, `page_index`, `page_count`, `width`, `height`
- `layout_det_res.boxes[]`
- `parsing_res_list[]`
- `table_res_list[]`
- `model_settings`

Common box fields:

- `label`: predicted layout type.
- `cls_id`: numeric label id.
- `score`: model confidence.
- `coordinate`: `[x1, y1, x2, y2]`.
- `polygon_points`: optional polygon points.
- `order`: optional reading order.

`parsing_res_list` may contain strings in this pattern:

```text
#################
label: text
bbox: [x1, y1, x2, y2]
content: recognized text
#################
```

Use these strings to attach OCR content to matching layout boxes by exact or near bbox match.

## PaddleOCR-VL Serialized Object Dump

Some files contain only internal writer fields such as `_save_funcs`, where the useful page object appears inside a string representation. Treat these as degraded but recoverable: extract `label`, `bbox`, and `content` blocks from the embedded text and mark the packet with a warning.

## OmniDocBench-Style JSON

Common keys:

- `layout_dets[]`
- `page_info`
- `extra`

Each `layout_dets[]` item usually has:

- `category_type`: semantic type.
- `poly`: 8-number quadrilateral `[x1,y1,x2,y2,x3,y3,x4,y4]`.
- `text`: ground-truth or OCR text.
- `order`, `anno_id`, `ignore`.
- `line_with_spans[]` for line-level text spans.

Normalize `poly` into both polygon and bounding box. Ignore items with `ignore: true` unless the user asks to audit ignored regions.

## File Pairing

Prefer explicit user-provided paths. When autodetecting, use these candidates near the JSON file:

- `stem_result.json` -> `stem_res.jpg`
- `stem_result.json` -> `stem_result_annotated.png`
- `stem_result.json` -> `stem.png`, `stem.jpg`, `stem.jpeg`
- `stem_result (1).json` -> the same base without copy suffix
- `input_path` basename from the JSON if it exists locally or in the same directory

If both source and annotated images exist, audit against the source image and use annotated images only to understand the model's rendered boxes.

`manifest.json` records `image_role`:

- `source_candidate`: likely a clean page image.
- `prediction_preview`: likely a model-rendered preview such as `_res.jpg`, `_result_annotated.png`, `layout_det_res.png`, or `result_with_boxes.jpg`.
- `user_supplied`: image was explicitly passed with `--image`.
- `missing`: no paired image was found.

When the role is `prediction_preview`, visual judgments are still useful, but the reviewer must avoid treating existing colored boxes/text overlays as document content.
