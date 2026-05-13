# Review Rubric

## Scoring

Score each dimension from 0 to 100.

- 95-100: production ready; only cosmetic differences.
- 85-94: usable; minor issues do not affect downstream extraction.
- 70-84: needs review; several minor issues or one material error.
- 50-69: weak; multiple major issues.
- 0-49: failed; wrong page, missing major content, or unreliable OCR/layout.

Use the source page image as ground truth. If no ground-truth annotations exist, use visual judgment and explain uncertainty. If a benchmark JSON is supplied, compare visually and geometrically, but still check semantics with the image.

## Position Accuracy

Check:

- Box encloses the intended object and only the intended object.
- Text boxes follow columns and paragraphs without absorbing neighboring regions.
- Table boxes include the full table, headers, grid, and footnotes only when footnotes belong inside the table.
- Figure/chart/image boxes include full visual content and exclude captions unless the label is a combined figure block.
- Header, footer, page number, watermark, seal, stamp, and logo regions are not confused with body content.
- Rotated or skewed content uses polygon geometry when available; axis-aligned boxes must still cover it cleanly.

Common issues:

- `clipped`: cuts off visible text or graphics.
- `loose`: includes substantial unrelated whitespace or neighboring content.
- `shifted`: correct size but wrong position.
- `merged`: multiple semantic regions combined.
- `split`: one semantic region fragmented without a useful reason.
- `missing`: visible region has no corresponding prediction.
- `duplicate`: overlapping predictions describe the same region.

## Type Accuracy

Map labels by meaning, not spelling. Examples:

- `doc_title`, `title`, `paragraph_title`: headings at document, section, or paragraph levels.
- `text`, `text_block`, `paragraph`: body prose or list text.
- `table`: grid/table or HTML table content.
- `figure`, `chart`, `image`, `header_image`: non-text visual content.
- `figure_title`, `caption`: caption or figure/table title.
- `header`, `footer`, `vision_footnote`, `footnote`, `page_number`: marginal or source-note content.
- `formula`: mathematical expression.

Flag wrong type when the downstream behavior should differ. A caption detected as body text is usually major if it affects reading order; a section title detected as paragraph text can be minor or major depending on use.

## OCR Accuracy

Check:

- Chinese characters, Latin text, numbers, dates, units, percentages, arrows, currency signs, and punctuation.
- Reading order across columns, bullets, footnotes, captions, and tables.
- Table structure: row/column alignment, merged cells, headers, blank cells, and HTML validity when emitted.
- Text assignment: OCR belongs to the same visual block as the box.
- Missing text inside detected blocks and hallucinated text not present in the image.

Severity guide:

- Critical: OCR belongs to the wrong page/region, most text missing, or table content unusable.
- Major: material numeric/text error, row/column swap, heading/body ordering error, or repeated hallucination.
- Minor: spacing, harmless punctuation, or one low-impact character.

## Evidence

For every major or critical issue, cite the block id, visible region, and what is wrong. If crops exist, inspect the crop and parent page. Prefer concise evidence such as "block 012 clips the rightmost column header" or "block 004 says 2025 but image shows 2026".

## Report Schema

When JSON output is requested, use:

```json
{
  "overall": "pass | minor issues | major issues | fail",
  "scores": {
    "position_accuracy": 0,
    "type_accuracy": 0,
    "ocr_accuracy": 0
  },
  "issues": [
    {
      "id": "block-001",
      "severity": "critical | major | minor",
      "dimension": "position_accuracy | type_accuracy | ocr_accuracy",
      "label": "text",
      "evidence": "short visual/textual evidence",
      "recommendation": "specific fix"
    }
  ],
  "uncertainty": "state missing source image, ambiguous labels, or unreadable regions"
}
```
