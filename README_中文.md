# Airshow Select

**面向 Adobe Lightroom Classic 的本地 AI 航展与打鸟选片、主体裁剪插件。**

[English](README.md) | 简体中文

Airshow Select 帮助航空摄影和鸟类摄影用户高效处理大量 Sony ARW 原片。插件可以识别飞机或鸟类主体，自动划分连拍序列，查找相似照片，推荐具有不同画面的最佳候选，并暂时裁剪主体周围的空白区域，让细节更易在 Lightroom Classic 图库中查看。

## Lightroom Classic 实拍示例

| 主体裁剪前 | 主体裁剪后 |
| --- | --- |
| ![主体裁剪前的图库网格](docs/screenshots/lightroom-subject-cropping-before.png) | ![主体裁剪后的图库网格](docs/screenshots/lightroom-subject-cropping-grid.png) |

**连拍智能选片结果**

![Lightroom Classic 的连拍智能选片结果集合](docs/screenshots/lightroom-burst-culling-collections.png)

面向 Windows 平台，优先使用 NVIDIA GPU 加速。照片分析全部在本机进行；首次安装依赖和模型时需要互联网连接。

**当前版本：** v0.4.1（测试版）

> **重要：** 连拍选片与对焦命中筛选不会改写 RAW 和 XMP。主体裁剪通过现有 XMP sidecar 写入真实、可恢复的 Develop 裁剪参数，并非独立的图库缩略图缩放功能。正式使用前请备份 Lightroom 目录，并先使用复制出的照片进行验证。

## 功能特性

| 功能 | 说明 |
| --- | --- |
| 连拍智能选片 | 结合拍摄时间、相机身份和主体相似度，自动划分连拍序列。 |
| 相似照片去重 | 比较同组照片的主体外观与几何位置，标记相似候选供复核，不删除原片。 |
| 最佳照片推荐 | 根据主体细节进行组内排名，每组推荐最多 N 张不同画面的代表照片。 |
| 智能主体裁剪 | 通过 YOLO11s 检测飞机或鸟类，支持单个主体及编队，并可调整构图留白。 |
| 航展场景筛选 | 可选 OpenCLIP 场景分类，仅对疑似飞行表演进行裁剪，支持严格、均衡、宽松及自定义阈值。 |
| 对焦命中筛选 | 在元数据可靠时，将相机记录的对焦框中心与 YOLO11s 主体分割轮廓进行比较。 |
| Sony ARW 预览读取 | 优先提取嵌入 ARW 的 JPEG 预览，可靠预览可用时无需解码 RAW 传感器数据。 |
| Lightroom 集成 | 为选片结果创建普通集合，并可恢复原始裁剪，同时保留后续 XMP 编辑。 |

航展与打鸟模式独立保存参数。插件不会自动删除、拒绝照片，也不会覆盖人工设置的星级或颜色标签。

## 兼容性与环境要求

| 项目 | 目标 / 要求 |
| --- | --- |
| 操作系统 | Windows 10/11，64 位 |
| 宿主软件 | Adobe Lightroom Classic 桌面版，支持启用增效工具 |
| 输入文件 | Sony `.ARW` 原片，不包括虚拟副本 |
| Python | 普通 CPython 3.15 x64（非自由线程 3.15t）；另提供 Python 3.11 安装脚本 |
| GPU | 支持 CUDA 的 NVIDIA 显卡及驱动、足够的显存；目标配置为 RTX 2070 SUPER |
| CPU | 可选择 CPU 推理，但速度通常明显慢于 GPU |
| ExifTool | 连拍选片及对焦命中筛选必需，也用于备用预览提取 |
| 磁盘 / 网络 | 依赖及模型需要数 GB 空间，首次安装需要联网 |

主安装脚本目前指定 PyTorch 2.14.1 + CUDA 13.0、TorchVision 0.29.1、Ultralytics 8.4.255 及 rawpy 0.28.0。备用 Python 3.11 脚本指定 PyTorch 2.6.0 / TorchVision 0.21.0 + CUDA 12.4。这些是安装脚本的配置，不代表已保证所有 GPU、驱动、Python wheel 或 Lightroom 版本兼容。

v0.4.1 已使用真实 Sony A7 V（ILCE-7M5）样片验证内嵌 JPEG 提取成功，但 Windows + Lightroom + GPU 完整工作流尚未进行端到端实机验证。其他相机及 RAW 压缩变体仍需测试。

## 安装方法

### 1. 获取插件

解压版本 ZIP 安装包，或获取源代码目录，将其放置在可写的普通英文路径下，例如：

```text
C:\AirshowSelect\AirshowSelect.lrplugin\
```

保留 `.lrplugin` 文件夹后缀，安装路径应避免百分号和感叹号。照片本身可以位于含空格或中文的路径中。

### 2. 安装 Python 环境

从 [Python 官网](https://www.python.org/downloads/windows/) 安装普通 Python 3.15 x64。如果已安装 Python Install Manager，也可执行：

```powershell
pymanager install 3.15
```

进入 `AirshowSelect.lrplugin`，运行：

- `install_windows.bat`：创建独立的 `.venv`，安装依赖、下载 YOLO11s 并检查 CUDA 推理。
- `check_gpu.bat`：检查 CUDA 可用性、张量运算、NMS 及 NVIDIA 驱动。

如果希望使用备用 Python 3.11 环境，可运行 `install_windows_py311.bat`。切换 Python 版本时应另外创建新的 `.venv` 或将旧环境重命名，不要在同一环境中混装两套配置。

使用随附的 wheel 安装脚本时，通常无需单独安装 CUDA Toolkit，但必须使用兼容的 NVIDIA 驱动。不要忽略安装或 GPU 测试报错；若依赖已正常安装，可选择 CPU 推理。

### 3. 安装可选功能的依赖

| 功能 | 安装要求 |
| --- | --- |
| 基础检测与裁剪 | 主安装脚本已包含（YOLO11s） |
| 连拍智能选片 | 安装 ExifTool |
| 仅飞行表演场景分类 | 运行 `install_scene_model.bat`（OpenCLIP ViT-B/32） |
| 对焦命中筛选 | 安装 ExifTool，并运行 `install_focus_model.bat`（YOLO11s-seg） |

在 PowerShell 中安装 ExifTool：

```powershell
winget install --id OliverBetz.ExifTool -e
```

安装完成后重启 Lightroom。也可以从 [ExifTool 官网](https://exiftool.org/) 下载 Windows 压缩包，解压到插件 `tools` 目录，将 `exiftool(-k).exe` 改名为 `exiftool.exe`，并保留配套的 `exiftool_files` 文件夹。

航展检测与裁剪对话框默认启用仅飞行表演筛选。如果尚未安装可选场景模型，请选择**所有检测到飞机的照片**。

### 4. 添加至 Lightroom Classic

打开 **文件 → 增效工具管理器 → 添加**，选择 `AirshowSelect.lrplugin` 文件夹并启用。

在图库模块中选中几张 ARW 原片，进入 **图库 → 增效工具额外内容**，即可看到 Airshow Select 菜单。当前插件界面为中文。

### 从旧版升级

退出 Lightroom，备份整个旧插件目录，将新版文件合并覆盖到**原安装路径**。保留 `.venv`、`models`、`state`、`jobs` 和 `tools`。尤其不要在仍有待恢复裁剪时删除 `state`。仅更新代码时，无需重新安装可用的 Python 环境或已下载模型。

## 使用说明

### 菜单功能

| 菜单命令 | 用途 |
| --- | --- |
| 航展 — 仅检测 / 打鸟 — 仅检测 | 只读识别飞机或鸟类，生成建议裁剪报告 |
| 航展 — 飞机主体裁剪 / 打鸟 — 鸟类主体裁剪 | 通过 XMP 应用临时主体裁剪 |
| 航展 — 连拍智能选片 / 打鸟 — 连拍智能选片 | 连拍分组、相似候选识别及最佳照片推荐 |
| 航展 — 对焦命中筛选 / 打鸟 — 对焦命中筛选 | 筛选相机记录的对焦中心位于主体上的照片 |
| 预览兼容性设置 | 可选开启半尺寸 RAW 后备解码 |
| 恢复原裁剪 | 从恢复数据库还原原始裁剪 |

每条命令均以 `Airshow Select：` 为前缀。请明确选中准备处理的原片；虚拟副本不参与处理。

### A. 推荐工作流：连拍智能选片

1. 在图库网格中选择准备选片的照片。
2. 运行航展或打鸟的「连拍智能选片」命令。
3. 按需调整参数，或使用下表的默认值，开始分析。
4. 分析完成后，确认创建 Lightroom 普通集合，或选择仅保留报告。
5. 浏览推荐精选集合，在决定舍弃照片前人工检查相似候选。只对你挑选出的照片执行主体裁剪。

| 参数 | 航展默认值 | 打鸟默认值 | 可调范围 |
| --- | ---: | ---: | --- |
| 连拍间隔上限 | 1.0 秒 | 0.7 秒 | 0.05–10 秒 |
| 分组相似度 | 0.72 | 0.70 | 0.40–0.95 |
| 去重相似度 | 0.94 | 0.94 | 0.75–1.00，不低于分组相似度 |
| 每组最多推荐 | 2 张 | 2 张 | 1–20 张 |
| 主体识别置信度 | 0.25 | 0.20 | 0.05–0.95 |
| 检测模式 | 均衡 | 均衡 | 快速 / 均衡 / 精细 |
| 单独连拍组集合 | 开启 | 开启 | 可选，最多 150 个连拍组 |

选片结果集合组可能包含以下集合（仅创建非空分类）：

- **01 推荐精选**：每组最多 N 张不同画面的代表照片，以及分析可靠的单张照片。
- **02 相似重复候选（待复核）**：同组排名较低的相似照片，供人工复核。
- **03 其他不同照片**：非重复，但未进入本组前 N 名的候选。
- **04 人工复核**：元数据不足、预览不可读取、主体未检出或其他处理异常。
- **05 连拍分组**：可选，为每个多照片连拍组创建集合，包含全部组员及相似候选。

分组结合 EXIF 拍摄时间（有亚秒记录时优先使用）、相机身份、与上一张照片及组首照片的相似度，不使用文件修改时间。每组最多 80 张，超长连拍会拆分，不跨组比较相似度。如果没有相机序列号，则按相机型号和文件夹隔离；只有整秒拍摄时间的照片可能发生分组误差。

相似候选判断使用主体区域的亮度结构、低分辨率颜色和宽高比，并额外检查主体数量、检测框位置与大小。推荐排名采用内嵌 JPEG 的边缘细节指标，对疑似贴边截断进行轻微惩罚，主体面积仅用于打破并列。100 分代表本组相对最高分，不等于绝对清晰或正确对焦。

连拍智能选片不会自动套用仅飞行场景筛选或对焦命中筛选。如有需要，请独立运行对应功能。此工作流不需要 Ctrl+S 或同步 XMP。

### B. 可选：飞行场景筛选与主体裁剪

默认裁剪参数：

| 参数 | 航展 | 打鸟 |
| --- | ---: | ---: |
| 主体识别置信度 | 0.25 | 0.20 |
| 每边额外留白 | 20% | 15% |
| 检测模式 | 均衡 | 精细 |
| 多个主体 | 全部检测到的主体 | 最大主体 |
| 裁剪比例 | 保持原始比例 | 保持原始比例 |

快速模式使用 1280 推理尺寸对整图检测；均衡模式在整图未检测到主体时追加重叠分块检测；精细模式同时执行整图和分块检测。远距离小主体可以尝试精细模式，但处理速度更慢。

航展检测及裁剪对话框提供仅飞行表演筛选。OpenCLIP 对比飞行、室内、地面静态及其他四类场景。飞行类别必须是唯一最高得分，并满足两个阈值。

| 筛选灵敏度 | 飞行最低得分 | 领先第二候选的最低分差 |
| --- | ---: | ---: |
| 严格 | 0.65 | 0.15 |
| 均衡（默认） | 0.55 | 0.10 |
| 宽松 | 0.45 | 0.05 |
| 自定义 | 0.25–1.00 | 0.00–1.00 |

这些分数是模型的相对相似度，不是经过校准的概率。仅飞行表演模式会跳过低分或不确定场景。若需要处理室内或地面静态飞机，可选择所有检测到飞机的照片。

**安全应用临时裁剪：**

1. 备份 Lightroom 目录及原始 XMP。在「目录设置 → 元数据」中暂时关闭**自动将更改写入 XMP**。
2. 在图库网格中选中准备处理的原片，按 **Ctrl+S**，等待 Lightroom 将最新元数据写入已有 `.xmp` 文件。插件不会为缺少 XMP 的原片凭空创建 sidecar。
3. 先运行「仅检测」查看报告，再执行相应主体裁剪命令。
4. 处理时不要更改照片选择、编辑元数据或使用其他会写入 XMP 的应用。
5. 根据报告核对插件尝试选中的成功照片，然后执行 **元数据 → 从文件读取元数据**。在此之前**不要再按 Ctrl+S**，否则 Lightroom 可能覆盖刚写入的裁剪。
6. 检查裁剪结果。临时裁剪在恢复之前会影响修改照片模块和导出结果。

**恢复原始裁剪：**

1. 保持自动写入 XMP 关闭，选中所有需要恢复的原片，包括未入选照片。
2. 按 **Ctrl+S** 并等待保存完成，将最新星级及修图信息写入 XMP。
3. 运行「恢复原裁剪」。
4. 核对成功选中的照片，先执行 **元数据 → 从文件读取元数据**，再按需保存元数据。
5. 检查原裁剪和后续编辑是否保留，再根据需要重新开启原先的自动写入 XMP 设置。

恢复操作仅修改与裁剪有关的字段，而非用整个历史 XMP 覆盖当前文件。如果临时裁剪或 RAW 文件身份发生意外变化，将保留备份并跳过不安全的恢复操作。

### C. 对焦命中筛选

安装分割模型和 ExifTool 后，运行航展或打鸟的「对焦命中筛选」命令。插件读取 Sony MakerNotes 中的 `FocusLocation` 以及可获得的 `FocusFrameSize`，检查记录的对焦框**中心点**是否落入 AI 检测出的主体分割轮廓。

| 结果 | 含义 |
| --- | --- |
| `hit` | 相机记录的对焦中心位于检测到的主体轮廓内 |
| `miss` | 找到了主体轮廓，但记录的对焦中心在轮廓外 |
| `unknown` | AF 元数据缺失或不可靠、疑似默认中心点、缺少主体轮廓或几何不兼容 |
| `error` | 处理发生异常 |

查看结果后，可创建仅包含命中照片的集合，或选中命中的照片。此功能不写 XMP。**对焦命中不代表照片一定清晰**；不同机型、追踪模式和主体分割效果均会影响结果。

## ARW 预览兼容性

v0.4.1 可以直接解析经过校验的 Sony TIFF 目录，检查 RAW 数据范围、有效裁剪尺寸及方向，从中提取 JPEG，而不需要 LibRaw 支持新的 RAW 压缩算法。

读取优先级：

1. 已校验的 TIFF 内嵌 JPEG，优先选择最大可用且比例匹配的预览。
2. 直接提取不可用时，尝试 LibRaw/rawpy 预览及 ExifTool 备用预览。
3. 仅在「预览兼容性设置」手动启用后，尝试半尺寸 RAW 后备解码。

半尺寸 RAW 后备解码**默认关闭**，启用后会增加处理时间及内存消耗，且仍需要 RAW 解码兼容性。

已测试的一张真实 A7 V 样片使用 7040 × 4688 的 RAW 存储尺寸，有效成像尺寸为 7008 × 4672，内嵌 JPEG 也是 7008 × 4672。新路径无需 LibRaw 即成功解码内嵌预览，原文件前后的 SHA-256 一致。项目不分发测试样片。

该样片的预期报告来源：

```text
ARW TIFF JPEG (effective crop 7008x4672; no LibRaw)
```

## 日志、备份及常见问题

| 文件 / 目录 | 内容 |
| --- | --- |
| `jobs/<job>/report.tsv` | 逐张处理结果、跳过原因及相关评分或坐标 |
| `jobs/<job>/summary.txt` | 统计结果、运行参数、设备和报告路径 |
| `jobs/<job>/manifest.txt` | 任务配置及所选文件路径 |
| `jobs/<job>/groups.txt` | 连拍组成员（连拍选片任务） |
| `jobs/<job>/changed.txt` | 成功写入 XMP 的照片索引（裁剪或恢复任务） |
| `state/backups.sqlite3` | 原始裁剪字段及历史 XMP 备份 |

报告可能含有完整本地文件路径，公开分享前请脱敏。保留恢复数据库，在裁剪恢复完成之前不要移动或重命名对应原片。

| 问题 | 建议 |
| --- | --- |
| `LibRawFileUnsupportedError` | 更新至 v0.4.1；兼容的 TIFF 结构可以不经过 LibRaw 直接读取。如果仍被跳过，查看详细报告而非强行解码。 |
| `Preview and RAW aspect ratios differ` | 检查 RAW 和预览的实际尺寸。有可靠裁剪元数据时会处理索尼 RAW 的填充区域，不要强制拉伸图像。 |
| `Flight-only filter: scene=unknown` | 根据场景得分放宽阈值，或切换为所有检测到飞机的照片。 |
| 连拍组过多或过少 | 调整时间间隔和分组相似度，在小批量照片中验证。 |
| 相似候选过多 | 提高去重相似度阈值。 |
| Ctrl+S 一直等待或没有 XMP | 元数据保存完成前不要开始裁剪。只读选片和仅检测无需 Ctrl+S。尝试小批次并检查写权限。 |
| CUDA 不可用 | 运行 `check_gpu.bat`，检查 Python 环境、驱动和 wheel 兼容性。环境可用时可选择 CPU 模式。 |
| Lightroom 没有显示新裁剪 | 核对成功写入的照片并从文件读取元数据，不要先 Ctrl+S 覆盖。 |

仅在需要应急恢复时，在插件目录中执行：

```powershell
.\.venv\Scripts\python.exe backend\recover_backup.py
.\.venv\Scripts\python.exe backend\recover_backup.py --export 1 --output C:\Temp\original_1.xmp
```

导出命令只写入指定的新文件，不会覆盖原 sidecar。不要直接使用历史 XMP 覆盖当前文件，否则可能丢失后续编辑。通常应优先使用插件的原裁剪恢复命令。

## 已知限制

- 仅支持 Sony ARW。旋转或镜像图片、存在不安全的裁剪几何（如拉直、透视变换）、预览缺失或不可靠、不兼容 sidecar（如额外的 `.acr` 文件） 的照片可能被跳过。镜头校正和预览与传感器视野的差异可能造成裁剪偏差。
- YOLO11s 使用通用 COCO 飞机及鸟类类别，并非飞机型号或鸟类物种识别模型。远距离小主体、直升机、剪影及遮挡可能造成漏检。
- 连拍排名估计的是 JPEG 细节；噪点、锐化、热浪、刻意运动模糊及螺旋桨都会影响结果。当前版本不包含眼睛锐度、姿态美学或真实焦平面准确性评分。相似候选须人工复核。
- 超长连拍会拆分。如果多照片连拍组超过 150 个，则不创建单独连拍组集合，只保留分类集合及完整报告。
- 临时裁剪是基于 XMP 的真实 Develop 调整，不是只改变 Lightroom 缩略图的功能。取消任务时将在安全处理节点停止，已经写入的裁剪不会自动回滚。
- 尚未完成 Windows + Lightroom Classic + RTX 2070 SUPER 的端到端实机验证。请先用少量具有代表性的原片副本测试，并验证恢复功能，再处理数百张正式照片。

## 开发与测试

`AirshowSelect.lrplugin` 内的主要目录结构：

```text
Info.lua                     插件元数据及菜单
Run.lua / BurstUI.lua        对话框、任务、进度及集合操作
backend/
  arw_preview.py             Sony TIFF/JPEG 直接读取器
  detector.py                主体检测及预览后备读取
  burst.py                   连拍分组、相似度及排名
  scene.py                   OpenCLIP 场景分类
  focus.py                   ExifTool 及 AF 轮廓匹配
  crop_core.py               裁剪几何与 XMP 安全处理
  main.py                    任务执行与恢复数据库
  recover_backup.py          只读应急备份导出
tests/                       Python 单元测试及 Lua API 模拟测试
```

安装依赖后，在插件目录中运行：

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

v0.4.1 已通过 **78 项 Python 自动化测试**、Lua 语法检查和 Lightroom 参数 / 集合模拟测试；另已通过所提供的真实 A7 V 样片预览提取测试。这些测试不代表 Windows Lightroom 集成或模型识别准确率均已验证。

公开仓库之前，请排除 `.venv/`、`models/`、`state/`、`jobs/`、`tools/` 中下载的二进制文件及任何个人样片和本地上传文件。这些不是源代码，可能包含私人信息或第三方资源。

反馈问题时，建议附上插件版本、Lightroom 版本、Python 版本、显卡及驱动、相机型号、RAW 格式、完整报错和脱敏后的相关报告行。不要无意间分享个人原片或恢复数据库。

## 第三方依赖与许可

- [Adobe Lightroom Classic SDK](https://developer.adobe.com/lightroom-classic/)
- [Adobe XMP Camera Raw 命名空间](https://developer.adobe.com/xmp/docs/xmp-namespaces/crs/)
- [Adobe 元数据同步说明](https://helpx.adobe.com/lightroom-classic/desktop/organize-photos-in-lightroom-classic/metadata-basics-actions.html)
- [Ultralytics YOLO](https://docs.ultralytics.com/)
- [OpenCLIP](https://github.com/mlfoundations/open_clip)
- [PyTorch](https://pytorch.org/)
- [rawpy](https://github.com/letmaik/rawpy) / [LibRaw](https://www.libraw.org/)
- [ExifTool 与 Sony MakerNotes](https://exiftool.org/TagNames/Sony.html)
- [Pillow](https://python-pillow.org/)、[NumPy](https://numpy.org/)、[lxml](https://lxml.de/)

本项目为独立插件，与 Adobe 或 Sony 无隶属关系。安装包不附带模型权重、第三方依赖及 Lightroom 本体。第三方组件和模型适用各自许可证。本项目尚未指定自身许可证；公开再分发或商业使用前请核查相关许可，并为本项目选择合适的许可证。
