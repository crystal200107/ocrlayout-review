# PaddleOCR-VL Layout Review Skill

这是一个用于审核 PaddleOCR-VL / PaddleOCR 文档版面分析结果的 Codex/OpenClaw Skill。它会把 PaddleOCR-VL 产出的 `*_result.json`、页面图、标注预览图等整理成大模型容易审阅的审核包，辅助判断：

- 框的位置是否准确
- 版面类型是否标对
- OCR 文本是否正确
- 阅读顺序、表格、图表、标题、页眉页脚等结构是否可靠

适合在批量 OCR 流水线、文档解析模型评测、人工抽检、模型回归测试、数据集清洗等场景中使用。

## 适用场景

使用这个 skill，当你需要让 OpenClaw/Codex 帮你检查以下内容：

- PaddleOCR-VL 的 `*_result.json`
- PaddleOCR / PaddleX 版面分析输出
- `layout_det_res.boxes`、`parsing_res_list` 这类结果结构
- `_res.jpg`、`_result_annotated.png`、`layout_det_res.png` 等可视化预览
- OmniDocBench 风格的 `layout_dets` 标注 JSON
- 中文研报、财报、论文、合同、扫描件、表格密集页、图表页的 OCR/版面结果

它不负责重新跑 OCR，也不是一个自动打分模型；它负责把结果规范化、生成可视化审核材料，并给大模型一套严格的审核流程和评分口径。

## 它解决什么问题

PaddleOCR-VL 的结果通常分散在多个文件里：

- 原始页面图
- 模型输出 JSON
- 带框预览图
- OCR 文本块
- 表格 HTML
- 不同数据集的标注格式

直接把这些文件丢给大模型，容易出现几个问题：

- 大模型不知道哪个图是原图，哪个图是模型画框后的预览图
- JSON 太长，block id、bbox、文本内容不够直观
- PaddleOCR 内部对象 dump 可能混入 `_save_funcs`，需要恢复有效块
- 空图表/图片块可能被分隔符污染
- 批量审核时，一个坏 JSON 会打断整个流程

这个 skill 会先把这些结果整理成统一的 review packet，让审核过程稳定很多。

## 文件结构

```text
paddleocr-vl-layout-review/
├── SKILL.md
├── agents/
│   └── openai.yaml
├── references/
│   ├── review-rubric.md
│   └── schemas.md
└── scripts/
    ├── prepare_review_pack.py
    └── prepare_review_batch.py
```

## 安装教程

### 方式一：安装到 Codex/OpenClaw skills 目录

把 `paddleocr-vl-layout-review` 文件夹复制到你的 skills 目录：

```bash
mkdir -p ~/.codex/skills
cp -R paddleocr-vl-layout-review ~/.codex/skills/
```

安装后目录应该像这样：

```text
~/.codex/skills/paddleocr-vl-layout-review/SKILL.md
```

然后重启或刷新 OpenClaw/Codex，让它重新发现本地 skills。

### 方式二：从压缩包安装

如果你下载的是发布包：

```bash
unzip paddleocr-vl-layout-review-community.zip
mkdir -p ~/.codex/skills
cp -R paddleocr-vl-layout-review-release/paddleocr-vl-layout-review ~/.codex/skills/
```

如果是 `.tar.gz`：

```bash
tar -xzf paddleocr-vl-layout-review-community.tar.gz
mkdir -p ~/.codex/skills
cp -R paddleocr-vl-layout-review-release/paddleocr-vl-layout-review ~/.codex/skills/
```

## 快速开始

安装后，你可以在 OpenClaw/Codex 中这样调用：

```text
使用 $paddleocr-vl-layout-review 审核这个 PaddleOCR-VL 输出目录，重点检查框位置、类型和 OCR 文本准确性。
```

也可以手动先生成审核包，再交给大模型审：

```bash
python3 ~/.codex/skills/paddleocr-vl-layout-review/scripts/prepare_review_pack.py \
  --json "/path/to/page_32_result.json" \
  --out "/tmp/paddleocr-review/page_32"
```

生成的目录会包含：

```text
/tmp/paddleocr-review/page_32/
├── manifest.json
├── blocks.md
├── review_prompt.md
└── overlay.svg 或 overlay.png
```

把这个目录交给 OpenClaw/Codex 审核即可。

## 单页审核

基本用法：

```bash
python3 ~/.codex/skills/paddleocr-vl-layout-review/scripts/prepare_review_pack.py \
  --json "/path/to/page_result.json" \
  --out "/tmp/paddleocr-review/page_result"
```

如果自动配图不准确，显式传入原始页面图：

```bash
python3 ~/.codex/skills/paddleocr-vl-layout-review/scripts/prepare_review_pack.py \
  --json "/path/to/page_result.json" \
  --image "/path/to/original_page.png" \
  --out "/tmp/paddleocr-review/page_result"
```

如果你有标注 JSON：

```bash
python3 ~/.codex/skills/paddleocr-vl-layout-review/scripts/prepare_review_pack.py \
  --json "/path/to/pred_result.json" \
  --reference-json "/path/to/ground_truth.json" \
  --image "/path/to/original_page.png" \
  --out "/tmp/paddleocr-review/page_result"
```

## 批量审核准备

对整个目录批量生成审核包：

```bash
python3 ~/.codex/skills/paddleocr-vl-layout-review/scripts/prepare_review_batch.py \
  --dir "/path/to/results" \
  --out "/tmp/paddleocr-review-batch" \
  --limit 20
```

输出包括：

```text
/tmp/paddleocr-review-batch/
├── batch_summary.json
├── batch_summary.md
├── page_1_result/
├── page_2_result/
└── ...
```

`batch_summary.md` 会列出每个文件的 block 数量、配图角色、warning 数量和输出路径。

## 审核包说明

### manifest.json

统一后的机器可读结果。包含：

- `source_json`: 原始 JSON 路径
- `source_image`: 自动或手动配到的页面图
- `image_role`: 图片角色
- `block_count`: 版面块数量
- `blocks`: 归一后的块列表
- `warnings`: 解析或配图警告

### blocks.md

给大模型和人工快速浏览用的表格。包含：

- label 统计
- warning 列表
- 每个 block 的 id、label、score、bbox、OCR 摘要

### overlay.svg / overlay.png

在页面图上叠加编号框，方便快速定位 block。

如果本地安装了 Pillow，会优先生成 `overlay.png` 和 crop 图；没有 Pillow 时会自动生成零依赖的 `overlay.svg`。

### review_prompt.md

一份给大模型的审核提示，说明应该如何读取当前审核包。

## image_role 的含义

这个 skill 会判断配到的图片是什么类型：

| image_role | 含义 |
|---|---|
| `source_candidate` | 可能是干净原始页面图 |
| `prediction_preview` | 可能是模型画框后的预览图，例如 `_res.jpg`、`_result_annotated.png` |
| `user_supplied` | 用户通过 `--image` 显式传入的图片 |
| `missing` | 没找到配套图片 |

如果 `image_role` 是 `prediction_preview`，大模型应该把已有彩色框、标签、覆盖物当作模型可视化痕迹，而不是文档原始内容。严格审核位置准确性时，最好用 `--image` 传入干净原图。

## 支持的数据格式

已支持：

- PaddleOCR-VL 标准结果 JSON
- `layout_det_res.boxes`
- `parsing_res_list`
- PaddleOCR 内部对象 dump 中的 `_save_funcs`
- OmniDocBench 风格的 `layout_dets`
- 常见的 `_result.json`、`_res.jpg`、`_result_annotated.png` 文件命名

典型 PaddleOCR-VL box：

```json
{
  "label": "text",
  "score": 0.93,
  "coordinate": [205, 232, 1581, 337]
}
```

典型 OmniDocBench 标注：

```json
{
  "category_type": "text_block",
  "poly": [184, 367, 1716, 367, 1716, 517, 184, 517],
  "text": "example text"
}
```

## 推荐审核口径

让 OpenClaw/Codex 按三个维度分别判断：

| 维度 | 重点 |
|---|---|
| 位置准确性 | 框是否覆盖正确区域，是否裁切、过松、跨栏、合并/拆分错误 |
| 类型准确性 | `text`、`table`、`chart`、`title`、`footer`、`caption` 等语义是否正确 |
| OCR 准确性 | 字符、数字、日期、单位、表格结构、阅读顺序是否正确 |

建议输出：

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

## 示例

### 示例 1：研报图表页

输入：

```bash
python3 ~/.codex/skills/paddleocr-vl-layout-review/scripts/prepare_review_pack.py \
  --json "电力生产和供应行业月度跟踪分析报告_page_32_result.json" \
  --out "/tmp/review/page32"
```

可能生成：

```text
blocks: 14
image_role: prediction_preview
warnings:
- Paired image appears to be a prediction preview, not a clean source image
```

这说明脚本成功解析了 14 个版面块，但自动配到的是模型预览图。严格审核时建议补传原图。

### 示例 2：PaddleOCR 内部对象 dump

有些 JSON 只有 `_save_funcs` 等内部字段。脚本会尽量恢复其中的 `label / bbox / content`：

```text
blocks: 19
warnings:
- Recovered blocks from serialized PaddleOCR object dump.
```

这类结果可以审核，但应在报告里说明来源是降级恢复格式。

### 示例 3：批量目录

```bash
python3 ~/.codex/skills/paddleocr-vl-layout-review/scripts/prepare_review_batch.py \
  --dir "/path/to/downloads" \
  --out "/tmp/review-batch" \
  --limit 5
```

`batch_summary.md` 示例：

```markdown
| file | blocks | image role | warnings | output |
|---|---:|---|---:|---|
| page_1_result.json | 41 | source_candidate | 0 | `/tmp/review-batch/page_1_result` |
| page_2_result.json | 22 | missing | 1 | `/tmp/review-batch/page_2_result` |
| bad_result.json |  | error: No supported pages found in JSON. | 1 | `/tmp/review-batch/bad_result` |
```

批量脚本不会因为一个坏 JSON 中断整个批次，会把错误写入 summary。

## 可选依赖

基础功能只需要 Python 3。

可选安装 Pillow：

```bash
python3 -m pip install pillow
```

安装 Pillow 后，脚本可以额外生成：

- `overlay.png`
- `crops/block-xxx_*.png`

没有 Pillow 时仍可生成：

- `overlay.svg`
- `manifest.json`
- `blocks.md`
- `review_prompt.md`

## 常见问题

### 为什么提示 prediction_preview？

因为自动配到的图片文件名像 `_res.jpg` 或 `_result_annotated.png`，这通常是模型画过框的预览图。它仍然有用，但严格判断位置时最好传入干净原图：

```bash
--image "/path/to/original_page.png"
```

### 为什么没有 overlay？

通常是没有找到配套图片。检查 `manifest.json` 中的 `source_image` 和 `image_role`，必要时手动传 `--image`。

### 为什么某些 JSON 显示 unsupported？

说明它不是当前支持的 PaddleOCR-VL、PaddleOCR dump 或 OmniDocBench 结构。批量脚本会记录 error，不会中断。

### 能否直接给模型打分？

这个 skill 提供审核流程、数据整理、可视化和评分规范。最终分数由 OpenClaw/Codex 等大模型根据图像和结果判断。

## 发布说明

社区发布时，建议把整个发布包上传：

```text
paddleocr-vl-layout-review-release/
├── README.md
└── paddleocr-vl-layout-review/
```

真正需要安装的是其中的：

```text
paddleocr-vl-layout-review/
```

安装后可通过 `$paddleocr-vl-layout-review` 调用。
