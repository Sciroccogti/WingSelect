# Airshow Select

**Local AI-assisted photo culling and subject cropping for Adobe Lightroom Classic.**

English | [简体中文](README_中文.md)

Airshow Select helps aviation and bird photographers work through large Sony ARW photo collections. It detects aircraft or birds, groups burst sequences, finds visually similar frames, recommends distinct candidates, and temporarily crops around subjects so they are easier to evaluate in Lightroom Classic.

Pull requests are welcome. Help us build new features for Airshow Select.

## Lightroom Classic screenshots

| Before subject cropping | After subject cropping |
| --- | --- |
| ![Library grid before subject cropping](docs/screenshots/lightroom-subject-cropping-before.png) | ![Library grid after subject cropping](docs/screenshots/lightroom-subject-cropping-grid.png) |

**Burst culling results**

![Burst culling result collections in Lightroom Classic](docs/screenshots/lightroom-burst-culling-collections.png)

Built for Windows, with NVIDIA GPU acceleration as the preferred inference path. Photo analysis runs locally; an internet connection is needed for the initial installation and model downloads.

**Current version:** v0.4.1 (beta)

> **Important:** Culling and autofocus screening are read-only with respect to RAW and XMP. Subject cropping is a genuine, reversible Develop crop written to an existing XMP sidecar, not a custom thumbnail zoom. Back up your catalog and test on copies before using it on a production catalog.

## Features

| Feature | What it does |
| --- | --- |
| Intelligent burst culling | Groups nearby captures from the same camera using capture time and subject similarity. |
| Near-duplicate detection | Compares subject appearance and geometry within each burst; flags similar candidates for review instead of deleting files. |
| Best-frame recommendations | Ranks subject detail and recommends up to N distinct representatives per group. |
| Subject-aware crop | Detects aircraft or birds with YOLO11s, supports single subjects or formations, and adds configurable breathing room. |
| Airshow scene filtering | Skips static aircraft displays and other photos outside the flying display when scanning or cropping aircraft. |
| Autofocus-hit screening | Compares the camera-recorded autofocus center against a YOLO11s segmentation contour, when reliable metadata is available. |
| Sony ARW preview reader | Extracts embedded JPEG previews without decoding RAW sensor data whenever a reliable preview is available. |
| Lightroom integration | Creates ordinary collections for culling results, and supports restoring the original crop while retaining newer XMP edits. |

Aircraft and bird modes have independently saved settings. Airshow Select does not automatically delete or reject photos, overwrite ratings, or change color labels.

## Compatibility and requirements

| Component | Target / requirement |
| --- | --- |
| Operating system | Windows 10/11, 64-bit |
| Host | Adobe Lightroom Classic desktop; plug-ins enabled |
| Input | Sony `.ARW` original files, not virtual copies |
| Python | Standard CPython 3.15 x64 (not the free-threaded 3.15t build); an alternate Python 3.11 installer is included |
| GPU | NVIDIA GPU with a CUDA-compatible driver and sufficient VRAM; RTX 2070 SUPER is the target configuration |
| CPU | Selectable inference mode; substantially slower than GPU mode |
| ExifTool | Required for burst culling and autofocus screening; also supports preview fallback |
| Storage / network | Several GB for dependencies and model weights; internet required for first-time setup |

The Windows workflow has been verified in Lightroom Classic with an NVIDIA GeForce RTX 2070 SUPER.

## Installation

### 1. Get the plug-in

Extract the versioned release ZIP, or obtain the source directory, to a writable ASCII-only path such as:

```text
C:\AirshowSelect\AirshowSelect.lrplugin\
```

Keep the `.lrplugin` folder extension. Avoid percent and exclamation marks in the installation path. Photo paths can contain spaces and Chinese characters.

### 2. Install the Python environment

Install standard Python 3.15 x64 from [python.org](https://www.python.org/downloads/windows/) or, if you already have Python Install Manager, run:

```powershell
pymanager install 3.15
```

Inside `AirshowSelect.lrplugin`, run:

- `install_windows.bat` — creates the private `.venv`, installs dependencies, downloads YOLO11s and checks CUDA inference.
- `check_gpu.bat` — checks CUDA availability, tensor operations, NMS and the NVIDIA driver.

Use `install_windows_py311.bat` only if you prefer the alternative Python 3.11 environment. Use a separate or newly created `.venv` when switching Python versions; do not install both configurations into the same environment.

A separate CUDA Toolkit installation is not normally required by the supplied wheel-based installer, but a compatible NVIDIA driver is essential. Do not ignore installer or GPU-test errors. CPU inference can be selected if the installed environment is functional.

### 3. Install optional components

| Capability | Setup |
| --- | --- |
| Basic detection and cropping | Included in the base installer (YOLO11s) |
| Burst culling | Install ExifTool |
| Flight-only scene classification | Run `install_scene_model.bat` (OpenCLIP ViT-B/32) |
| Autofocus-hit screening | Install ExifTool and run `install_focus_model.bat` (YOLO11s-seg) |

ExifTool can be installed from PowerShell:

```powershell
winget install --id OliverBetz.ExifTool -e
```

Restart Lightroom after installation. Alternatively, download the [official Windows archive](https://exiftool.org/), extract it into the plug-in's `tools` directory, and rename `exiftool(-k).exe` to `exiftool.exe`. Keep its accompanying `exiftool_files` folder.

The flight-only filter is enabled by default in aircraft scan/crop dialogs. If the optional scene model is not installed, select **all photos containing detected aircraft** instead of flight-only mode.

### 4. Add to Lightroom Classic

Go to **File → Plug-in Manager → Add**, select the `AirshowSelect.lrplugin` folder, and enable the plug-in.

In the Library module, select a few ARW originals and open **Library → Plug-in Extras**. The current plug-in menu labels are in Chinese.

![Lightroom Classic Plug-in Manager with Airshow Select selected and the Reload Plug-in button visible](docs/screenshots/lightroom-reload-plugin.png)

### Updating an existing installation

Back up the plug-in folder and copy the new files into the existing installation folder. Keep `.venv`, `models`, `state`, `jobs` and `tools`.

In Lightroom Classic, open **File → Plug-in Manager**, select **Airshow Select**, then click **Reload Plug-in**. Lightroom Classic can stay open throughout the update.

[See the Plug-in Manager screenshot](#4-add-to-lightroom-classic).

## Usage

### Available commands

| Menu command (current UI) | Purpose |
| --- | --- |
| 航展 — 仅检测 / 打鸟 — 仅检测 | Read-only aircraft/bird detection and proposed crop report |
| 航展 — 飞机主体裁剪 / 打鸟 — 鸟类主体裁剪 | Apply a temporary subject crop via XMP |
| 航展 — 连拍智能选片 / 打鸟 — 连拍智能选片 | Group, deduplicate candidates and recommend frames |
| 航展 — 对焦命中筛选 / 打鸟 — 对焦命中筛选 | Find photos with recorded AF center on the subject |
| 预览兼容性设置 | Toggle optional half-size RAW rendering fallback |
| 恢复原裁剪 | Restore the original crop from the recovery database |

Each command has the `Airshow Select：` prefix in the menu. Select the intended originals explicitly; virtual copies are excluded.

### A. Recommended workflow: burst culling

1. Select the photographs you want to review in Library Grid view.
2. Run the aircraft or bird **Burst Culling** command (连拍智能选片).
3. Adjust the settings, or start with the defaults below. Analyze the photos.
4. When prompted, create ordinary Lightroom collections or keep the report only.
5. Review the recommended collection; inspect similar candidates before discarding anything. Apply subject crops only to the photographs you choose.

| Parameter | Aircraft default | Bird default | Adjustable range |
| --- | ---: | ---: | --- |
| Maximum time gap | 1.0 s | 0.7 s | 0.05–10 s |
| Group similarity | 0.72 | 0.70 | 0.40–0.95 |
| Near-duplicate similarity | 0.94 | 0.94 | 0.75–1.00; at least group similarity |
| Maximum distinct picks per group | 2 | 2 | 1–20 |
| Detection confidence | 0.25 | 0.20 | 0.05–0.95 |
| Detection mode | Balanced | Balanced | Fast / Balanced / Thorough |
| Per-burst collections | On | On | Optional; up to 150 burst groups |

The result collection set may contain the following collections (only non-empty categories are created):

- **01 推荐精选** — Recommended: up to N distinct representatives per group, plus eligible single photos.
- **02 相似重复候选（待复核）** — Near-duplicates: lower-ranked similar frames that need review.
- **03 其他不同照片** — Other distinct frames outside the top N.
- **04 人工复核** — Manual review: insufficient metadata, unreadable previews, missed detections or other errors.
- **05 连拍分组** — Optional individual multi-photo burst collections, including duplicate candidates.

Grouping uses EXIF capture time, including subseconds when available, camera identity, and similarity to both the previous frame and the group anchor. It does not use filesystem modification time. Each group is limited to 80 photos; comparisons do not cross group boundaries. If the camera serial number is missing, grouping falls back to camera model and folder. With only whole-second timestamps, grouping may be less accurate.

Near-duplicate suggestions use subject-crop luminance structure, low-resolution color and aspect ratio, along with subject count and bounding-box position/size. Recommendations use an edge-detail proxy from the embedded JPEG, mildly penalize possible edge clipping, and use subject area as a tie-breaker. A score of 100 means the highest relative merit within that group, not perfect focus or an absolute image-quality score.

Burst culling does not apply flight-only or autofocus-hit filters automatically; run those tools separately if needed. No Ctrl+S or XMP synchronization is required.

### B. Optional: flight-only filtering and subject cropping

Use the flight-only filter to skip static aircraft displays, indoor exhibits and other photos outside the flying display.

Default crop settings:

| Setting | Aircraft | Bird |
| --- | ---: | ---: |
| Detection confidence | 0.25 | 0.20 |
| Extra margin per side | 20% | 15% |
| Detection mode | Balanced | Thorough |
| Multiple subjects | All detected targets | Largest target |
| Crop aspect | Original | Original |

Fast uses a full-image detection at 1280 inference size. Balanced adds overlapping tile inference when the full image misses the subject; Thorough runs both. For small or distant targets, Thorough can improve recall at the cost of speed.

Aircraft scan and crop dialogs offer flight-only scene filtering. OpenCLIP compares flight, indoor, ground/static and other scenes. Flight must be the unique highest-scoring category and meet both thresholds.

| Scene sensitivity | Minimum flight score | Minimum lead over runner-up |
| --- | ---: | ---: |
| Strict | 0.65 | 0.15 |
| Balanced (default) | 0.55 | 0.10 |
| Loose | 0.45 | 0.05 |
| Custom | 0.25–1.00 | 0.00–1.00 |

These scores are relative model similarities, not calibrated probabilities. Low confidence or ambiguous scenes are skipped in flight-only mode. Indoor/ground images can still be processed by selecting all detected aircraft.

**Apply a temporary crop safely:**

1. Back up the catalog and original sidecars. Temporarily disable **Automatically write changes into XMP** in Catalog Settings → Metadata.
2. Select the intended originals in Library Grid view. Press **Ctrl+S** and wait for Lightroom to finish saving metadata to their existing `.xmp` files. The plug-in does not create missing sidecars.
3. Run **Scan Only** first to inspect the report, then run the appropriate subject-crop command.
4. Do not change photo selection, edit metadata or use another XMP-writing application while processing.
5. Confirm the successful photos selected by the plug-in against the report, then choose **Metadata → Read Metadata from File** to import the new crop. **Do not press Ctrl+S before importing**, or Lightroom may overwrite the new crop.
6. Review the results. The temporary crop affects Develop and exported images until restored.

**Restore the original crop:**

1. Keep automatic XMP writing disabled. Select all originals to restore, including any that were not shortlisted.
2. Press **Ctrl+S** and wait for the latest ratings and Develop changes to be saved.
3. Run **恢复原裁剪** (Restore Original Crop).
4. Confirm the successful selection and choose **Metadata → Read Metadata from File** before pressing Ctrl+S again.
5. Check the restored crop and retained edits, then restore your original automatic-XMP setting if desired.

The restore operation changes crop fields rather than replacing the current XMP with the entire historical file. If the temporary crop or RAW identity has changed unexpectedly, it retains the backup and skips unsafe restoration.

### C. Autofocus-hit screening

Run the aircraft or bird **对焦命中筛选** command after installing the segmentation model and ExifTool. The plug-in reads Sony MakerNotes (`FocusLocation` and, when available, `FocusFrameSize`), then checks the recorded AF **center point** against the detected subject contour.

| Result | Meaning |
| --- | --- |
| `hit` | Recorded AF center falls inside a detected target contour |
| `miss` | A target contour is available, but the recorded center falls outside it |
| `unknown` | Missing or unreliable AF metadata, ambiguous center fallback, no contour or unsupported geometry |
| `error` | A processing error occurred |

After review, create a hit-only collection or select the hits. This function does not write XMP. An AF hit is **not** proof of a sharp photo: camera metadata, tracking modes and segmentation quality vary.

## ARW preview compatibility

The plug-in uses embedded JPEG previews from Sony ARW files, including the Sony A7 V (ILCE-7M5). If a usable preview is unavailable, enable half-size RAW rendering in **预览兼容性设置**. This option is off by default and increases processing time and memory use.

## Reports, backup and troubleshooting

| File / directory | Contents |
| --- | --- |
| `jobs/<job>/report.tsv` | Per-photo results, skip reasons and relevant scores/coordinates |
| `jobs/<job>/summary.txt` | Counts, settings, device and report path |
| `jobs/<job>/manifest.txt` | Task configuration and selected file paths |
| `jobs/<job>/groups.txt` | Burst group membership (burst jobs) |
| `jobs/<job>/changed.txt` | Successful XMP-write indices (crop/restore jobs) |
| `state/backups.sqlite3` | Original crop fields and historical XMP backups |

Reports may include absolute local paths; redact them before sharing. Keep the recovery database, and do not move or rename originals with active crop backups until restoration is complete.

| Symptom | Suggested action |
| --- | --- |
| `LibRawFileUnsupportedError` | Update to v0.4.1; supported TIFF structures can be read directly without LibRaw. If still skipped, inspect the detailed report rather than forcing decoding. |
| `Preview and RAW aspect ratios differ` | Inspect RAW and preview dimensions; padded Sony RAW regions are handled when crop metadata is reliable. Do not force stretching. |
| `Flight-only filter: scene=unknown` | Review the scene scores, try a less restrictive threshold, or choose all detected aircraft. |
| Too many / too few burst groups | Adjust the maximum time gap and group-similarity threshold; verify on a small set. |
| Too many similar candidates | Raise the near-duplicate threshold. |
| Ctrl+S stuck / no XMP | Do not start cropping until metadata saving completes. Read-only culling and scan can be used without Ctrl+S. Try a small batch and check write permissions. |
| CUDA unavailable | Check `check_gpu.bat`, Python environment, NVIDIA driver and wheel compatibility. Use CPU mode if the environment works. |
| Crop not visible in Lightroom | Confirm successful files, then Read Metadata from File. Do not overwrite them with Ctrl+S first. |

For emergency recovery only, run the following inside the plug-in directory:

```powershell
.\.venv\Scripts\python.exe backend\recover_backup.py
.\.venv\Scripts\python.exe backend\recover_backup.py --export 1 --output C:\Temp\original_1.xmp
```

The export command writes to a new file, not the original sidecar. Do not blindly replace the current XMP with a historical backup; it may discard later edits. Use the normal restore command whenever possible.

## Known limitations

- Sony ARW only. Rotated/mirrored images, unsafe crop geometry (including straightening or perspective transformations), ambiguous or missing previews and unsupported sidecars (such as additional `.acr` files) may be skipped. Lens corrections or differences in preview/sensor framing can affect crop alignment.
- YOLO11s uses general COCO aircraft/bird categories, not aircraft-type or bird-species recognition. Small subjects, helicopters, silhouettes and occlusion can cause misses.
- Burst rankings estimate JPEG detail; noise, sharpening, heat haze, intentional motion blur and propellers may distort ranking. This version does not score eye sharpness, artistic pose or actual focus-plane accuracy. Duplicate candidates must be reviewed.
- Extremely long bursts are split. If there are more than 150 multi-photo groups, individual burst collections are omitted; category collections and the complete report remain available.
- Temporary crops are XMP-based Develop edits, not a Lightroom thumbnail-only display feature. Cancellation stops at safe processing points; already applied crop writes are not automatically rolled back.

## Reporting issues

When reporting an issue, include the plug-in version, Lightroom version, Python version, GPU/driver, camera model, RAW format, exact error and redacted report rows. You may share your original photos if they can lawfully be shared and comply with the platform rules. Share recovery databases only when you intend to disclose their contents.

## Dependencies and licensing

- [Adobe Lightroom Classic SDK](https://developer.adobe.com/lightroom-classic/)
- [Adobe XMP Camera Raw namespace](https://developer.adobe.com/xmp/docs/xmp-namespaces/crs/)
- [Adobe metadata synchronization guide](https://helpx.adobe.com/lightroom-classic/desktop/organize-photos-in-lightroom-classic/metadata-basics-actions.html)
- [Ultralytics YOLO](https://docs.ultralytics.com/)
- [OpenCLIP](https://github.com/mlfoundations/open_clip)
- [PyTorch](https://pytorch.org/)
- [rawpy](https://github.com/letmaik/rawpy) / [LibRaw](https://www.libraw.org/)
- [ExifTool and Sony MakerNotes](https://exiftool.org/TagNames/Sony.html)
- [Pillow](https://python-pillow.org/), [NumPy](https://numpy.org/), [lxml](https://lxml.de/)

The project is an independent plug-in and is not affiliated with Adobe or Sony. Model weights, dependencies and Lightroom are not distributed in the plug-in package. Third-party components and models are governed by their respective licenses. A license for this project has not been specified; review the applicable licenses and select a project license before public redistribution or commercial use.
