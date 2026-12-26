# Airshow Select 航展 & 打鸟选片 · 0.3.3 测试版

适用：Windows 10/11 64 位、Lightroom Classic、Sony ARW、RTX 2070 SUPER。  
这是本地运行的 Lightroom Classic 插件 + Python 后端，不需要把照片上传到云端。

## 先知道的限制

Lightroom Classic 没有可靠的正式 SDK 接口让插件在图库中单独改变每张缩略图的视窗，也没有公开支持任意裁剪坐标的稳定批量接口。因此插件通过 XMP 对**实际的非破坏性裁剪参数**进行临时修改，而不是改变图库 UI；需要两次手动同步元数据。它不改 RAW 像素，也不直接改 Lightroom 的 .lrcat/.lrcat-data 文件。请先备份目录，使用少量复制出来的 ARW 在测试目录中验证。

本版没有在 Windows + LrC + 2070 SUPER + 真实 Sony ARW 环境中做端到端实测。Python 的几何和模拟 XMP 已测试，Lua 已做语法检查。Python 3.15 依赖的发行兼容性已经查证，但本机也未实际下载并运行 CUDA 13.0 这组依赖。首次正式使用前，必须用你的样片检查坐标与 LrC 的实际裁剪效果。不同机型预览可能存在尺寸、色彩、几何校正差异。

## v0.3.3 飞行场景筛选灵敏度可调

在航展「仅检测」和「飞机主体裁剪」中，当场景选择「仅飞行表演」时，新增飞行场景筛选灵敏度：严格 0.65/0.15（原版）、均衡 0.55/0.10（新版默认）、宽松 0.45/0.05、自定义。选择自定义才使用下方两个输入框：飞行最低得分 0.25–1，领先第二名分差 0–1。上次使用的航展档位及自定义值自动保存，打鸟和对焦命中筛选不受影响。飞行仍必须是唯一最高得分类别；室内/地面/其他最高时仍跳过。阈值越低可能误裁剪更多，建议先仅检测查看报告。报告包含实际飞行领先分差、最低得分、要求分差；仅通过场景筛选不保证能识别到飞机。旧任务清单仍保留严格阈值。

## v0.3.2 Sony 无损压缩 RAW 的填充区域修复

Sony 某些无损压缩 ARW 使用 512 像素对齐的存储区域，例如 7168×5120，但实际成像区域为 7008×4672。若 LibRaw 将存储区域当成可见区域，旧版会误判预览比例。本版仅对符合近全尺寸、每轴不足一块填充的 ARW 区域尝试修正：优先读取 rawpy 的 crop_width/crop_height，缺失时用 ExifTool 的 SonyCropSize/DefaultCropSize（若冲突则拒绝）。找到可信尺寸后仍执行原有 JPEG 宽高比校验，不从 JPEG 尺寸猜测，不拉伸，不强制解码 RAW。若缺少有效元数据仍保守跳过。报告会注明修正尺寸。请先用少量照片验证 LrC 的裁剪对齐。

## v0.3.1 预览宽高比兼容性修复

旧版发现内嵌 JPEG 的宽高比与 LibRaw 可见 RAW 区域相差超过 2.5% 时会直接跳过，避免裁剪坐标错误。例如 1920×1080（16:9）预览与 6000×4000（3:2）RAW 不匹配。本版优先使用匹配的 LibRaw JPEG；不匹配时自动调用已安装的 ExifTool 尝试 JpgFromRaw、PreviewImage、OtherImage，并选择尺寸最大的匹配 JPEG。仍不匹配时会报告 RAW 和预览的确切尺寸及尝试结果。

图库 → 增效工具额外内容 → Airshow Select：预览兼容性设置：可明确开启「半尺寸 RAW 后备解码」。它默认关闭，开启以后仅在找不到匹配内嵌 JPEG 时尝试 rawpy.postprocess(half_size=True) 在内存中生成预览。这样会更慢、增加内存使用，但不会改写 RAW。仍要求比例匹配，不会强行拉伸图片，不支持方向不明的 RAW。开关记录在 state 目录；关闭后恢复仅内嵌预览流程。报告中成功处理的项目会注明预览来源。先用少量样片检查实际裁剪是否对齐，真实 Sony ARW 的几何兼容性尚未验证。

如果 ExifTool 未安装，可在 PowerShell 执行 winget install --id OliverBetz.ExifTool -e，重启 LrC；不需要为本修复重新下载已有 AI 模型。升级时先备份原插件目录，合并覆盖文件并保留 .venv、state、models、jobs 及 tools。

## v0.3.0 新增：只裁剪飞行表演 + 对焦命中筛选

### A. 航展场景自动判断

航展的「仅检测」和「飞机主体裁剪」新增场景判断下拉菜单，默认「仅飞行表演」。本地 OpenCLIP ViT-B/32 模型根据整张内嵌 JPEG 的场景区分飞行、室内展陈、地面静态和其他。只有相对分类得分及领先第二候选分差达到所选阈值、且判为飞行的照片，才会进入 YOLO 主体检测和裁剪流程。相对得分不是经过校准的准确率。室内、地面、未知和未检出飞机的照片全部保持原裁剪；结果记录在 report.tsv。低空飞行、阴天、复杂背景、直升机或模型误判可能被跳过，也可能误裁剪，先「仅检测」查看报告后再应用。可切换「所有检测到飞机的照片」关闭场景判断，不影响打鸟模式。

**首次启用：** 确保原 .venv 可用，双击 install_scene_model.bat 安装 OpenCLIP 4.3.0 并首次下载场景权重（需要联网、额外磁盘空间数百 MB 至约 1 GB 以上）。后续使用本地模型文件，不上传照片。若安装失败或不想下载模型，场景下拉选择「所有检测到飞机的照片」即可继续用旧版功能。程序不会因为场景模型缺失而偷偷关闭保护。Python 3.15、CUDA 13.0 组合，以及新模型的真实场景准确率，尚未在你的电脑实测。

### B. Sony 对焦框是否在主体上

新增「航展 — 对焦命中筛选」「打鸟 — 对焦命中筛选」。原理：ExifTool 读取 Sony MakerNotes 的 FocusLocation（宽、高、x、y），若有 FocusFrameSize 也读取；用 YOLO11s-seg 将飞机或鸟分割成轮廓，检验记录的对焦框**中心点**是否落在语义主体轮廓中（不是整个矩形检测框）。整图未命中时还在对焦点周围进行局部检测，以改善小目标的召回。报告分类：

- hit：记录的对焦中心在检测到的主体分割轮廓内。
- miss：检出了主体轮廓，但记录的对焦中心不在其内。
- unknown：无有效对焦位置、疑似默认中心点、手动对焦、无检测轮廓、方向或比例不匹配等。不代表失焦。
- error：单张处理失败。

首次安装：
1. 双击 install_focus_model.bat 下载 YOLO11s-seg 模型。
2. 安装 ExifTool，PowerShell 执行 winget install --id OliverBetz.ExifTool -e，重启 Lightroom；或从 https://exiftool.org/ 下载官方 Windows 64 位 ZIP，解压至插件的 tools 子目录，将 exiftool(-k).exe 改名为 exiftool.exe（保留配套 exiftool_files 文件夹）。也支持已在 PATH 上的 exiftool.exe。
3. 选中 ARW 原片，运行相应的对焦命中菜单，选择分割置信度（默认航展 0.25/鸟 0.20）。该功能无需 Ctrl+S，不读取或写入 XMP，不修改 RAW、星级、旗标。完成后可确认创建一个仅含 hit 照片的普通 Lightroom 集合并打开，也可仅选中 hit。未命中和未知照片仍保留，可在 report.tsv 复查。
4. 对焦筛选独立于场景裁剪，不会自动排除室内照片；如需要只留飞行照片，可先执行场景裁剪，再对成功裁剪的选中照片进行对焦筛选（先完成元数据读取）。

Sony 相机不同型号、AF 区域模式、Tracking、人工选择对焦位置和固件的 MakerNotes 数据会不同。FocusLocation 是相机记录的位置，不保证实际焦平面或成像锐度；有些机型找不到有效位置时会回退到图像中心，程序在没有有效 FocusFrameSize 的中心位置保守标未知，仍无法排除其他机内回退情况。主体分割可能误检、漏检，轮廓近似也有边缘误差。竖拍和旋转图仍会跳过，未对真实 ARW 做机型验证。

来源：ExifTool Sony TagNames（https://exiftool.org/TagNames/Sony.html）、OpenCLIP（https://github.com/mlfoundations/open_clip）、Ultralytics segmentation（https://docs.ultralytics.com/reference/engine/results/）。先用少量样片，对照 Sony Imaging Edge 或相机回放的对焦框验证，切勿把命中直接理解为清晰或把其余照片永久删除。

## 新版功能：航展和打鸟分别设置

| 预设 | 航展 | 打鸟 |
|---|---|---|
| 识别类别 | 飞机 airplane | 鸟类 bird |
| 默认置信度 | 0.25 | 0.20 |
| 每边额外留白 | 20% | 15% |
| 检测模式 | 均衡（整图未找到主体再分块） | 精细（整图和分块都检测） |
| 多主体 | 保留全部检测框，适合编队 | 保留最大检测框，适合单鸟；可改为全部，适合鸟群 |
| 裁剪比例 | 保持原始比例 | 保持原始比例 |

在图库增效工具菜单中，分别运行航展或打鸟的「仅检测」和「主体裁剪」。两个预设的置信度、留白、检测模式、主体策略、比例和推理设备独立保存；修改一个不会影响另一个。仅检测和正式裁剪共用同一场景的设置。「恢复原裁剪」对两个场景通用。旧版的设置属于航展预设。对已被插件临时裁剪的照片，如果要更换场景或调整参数重新裁剪，请先恢复原裁剪并从文件读取元数据，再按正常流程重新处理，避免覆盖旧备份。

鸟类精细模式会处理重叠分块，在很大的航展或鸟类批次中可能较慢；如果主体已经足够大，可以选均衡或快速。最大主体是识别框面积最大的目标，不是按清晰度、照片主观构图或鸟种评估。

### 从旧版更新

1. 先结束处理并退出 Lightroom Classic，备份原插件整个文件夹，尤其是 `state` 目录。
2. 将新版 ZIP 内 AirshowSelect.lrplugin 中的文件合并覆盖到**原插件安装路径**。保留 `.venv`、`state`、`jobs`、`models`；不要把整个旧目录删除或把它替换成另一个目录。数据库结构未改变，已有原裁剪备份可继续恢复。
3. 如果旧版 Python 环境可正常运行，可以先直接使用。有标准 Python 3.15 的新用户双击新版 install_windows.bat。
4. 若旧环境为 Python 3.11 而你想升级至 3.15，请将旧 `.venv` 重命名为 `.venv-old`，然后运行新版安装脚本。不要改动备份数据库。
5. 重新启动 LrC 或重新加载增效工具，检查菜单项目，使用少量 ARW 测试。

## 一、安装

1. 将 ZIP 解压到你有写权限的普通英文目录（例如 C:\AirshowSelect\），保持文件夹名字 AirshowSelect.lrplugin 不变。
   不要从 ZIP 内直接运行。照片本身可位于其他磁盘，支持有空格和中文的路径；插件安装路径须为 ASCII，避免含百分号、感叹号。
2. 安装标准的 **Python 3.15 x64**（非 3.15t，自由线程版），可通过 Python Install Manager 执行 `pymanager install 3.15`。若已安装，则不用重装。无需系统预先安装 CUDA Toolkit；需要支持 CUDA 13.0 的 NVIDIA 驱动（建议更新 Studio Driver）。
3. 在插件文件夹内双击 install_windows.bat。它创建独立 .venv，安装 PyTorch 2.14.1 + CUDA 13.0、TorchVision 0.29.1、Ultralytics 8.4.255、rawpy 0.28.0，并下载官方 YOLO11s COCO 模型，同时执行实际 CUDA 推理检查。首次安装需要联网和数 GB 磁盘空间；没有打包模型和依赖。脚本支持已有的普通 Python 3.15 x64，不污染全局 site-packages。
4. 完成后运行 check_gpu.bat，确认 CUDA available: True，GPU 为 NVIDIA GeForce RTX 2070 SUPER，CUDA tensor test 为 16.0，CUDA NMS test 为 [0]。若旧版使用 Python 3.11，可继续使用已有环境或根据需要运行 install_windows_py311.bat（CUDA 12.4）；不需要同时安装两个版本。
5. 打开 LrC → 文件 → 增效工具管理器（Plug-in Manager）→ 添加。选中那个 **AirshowSelect.lrplugin 文件夹**，确认启用。
6. 打开图库 → 增效工具额外内容（Plug-in Extras），应看到八个 Airshow Select 菜单命令。

如果安装脚本报错，不要忽略错误。先确认 Python 版本、驱动、网络、磁盘空间。安装没有管理员权限要求。CPU 模式可用但较慢；如果 CUDA 初始化失败，先运行 check_gpu.bat，不要继续大批量操作。

## 二、建议的第一次测试

1. 复制 5–20 张具有代表性的 ARW 到临时目录，导入一个测试 LrC 目录（包括远距离、编队、有原始裁剪的图）。不要先选整个正式图库。
2. 在图库网格中选中测试照片，运行相应场景的「仅检测」菜单（不会写入 XMP）。
   默认设置见前面的两种预设对照表。这会生成检测报告，不修改 RAW 和 XMP。
3. 查看结果对话框内 report.tsv 的路径。可以用记事本或 Excel 打开（UTF-8，制表符分隔）。boxes used 是用于生成裁剪框的框数量，未做跨分块去重，不一定等于实际飞机或鸟的数量。
4. 根据下节操作少量照片，检查图库缩略图以及修改照片模块中的裁剪框是否正确。
5. 测试打星、色标、调整曝光，以及恢复原裁剪都符合预期，再处理较大批次。真实使用建议先以几百张为一组。

## 三、批量主体裁剪 → 选片 → 恢复

### 暂时裁剪

1. 备份 Lightroom 目录。菜单「编辑 → 目录设置 → 元数据」，暂时关闭“自动将更改写入 XMP”（记录原设置）。不要同时使用 Bridge/Camera Raw 或其他软件修改 XMP。
2. 在图库网格（G）中明确选中要处理的 ARW 原片，按 Ctrl+S，把目录中最新的调色、星级等保存到文件。**等待保存完成**，可以检查同名 .xmp 文件；插件不会为尚无 XMP 的原片凭空创建 sidecar。
3. 图库 → 增效工具额外内容 → 相应场景的主体裁剪命令。检查对话框，再点开始。
4. 推理运行时不要换选、移动照片、打星或修改照片。插件进度条可取消（在当前推理或文件操作完成后的安全点停止，已经写入的项目不会被回滚）。
5. 插件结束后尝试自动选中成功写入的照片。确认当前选择与报告一致；随后执行「元数据 → 从文件读取元数据」（英文 Metadata → Read Metadata from File），如果有确认对话框，选择从磁盘读取。
6. 等待缩略图更新。**在此步骤之前不要再 Ctrl+S**，否则 LrC 会把旧裁剪覆盖回 XMP。
7. 完成后按正常方法选片、星级、旗标、颜色标记。裁剪是临时的真实 Develop 调整，恢复之前导出会包含它。

### 恢复原始裁剪

1. 仍保持自动写入 XMP 关闭。选中本次需要恢复的全部原片（即使已筛掉的也可恢复）。如果开启了筛选，先关闭筛选以免遗漏。
2. **先 Ctrl+S，等待完成**。这次尤其重要：把新星级、颜色标记、修图参数等写进 XMP。
3. 图库 → 增效工具额外内容 → Airshow Select：恢复原裁剪。
4. 确认成功选中的照片，再执行「元数据 → 从文件读取元数据」。不要先 Ctrl+S。恢复仅修改与裁剪有关的字段，不用旧的完整 XMP 覆盖新的元数据。
5. 确认裁剪恢复、评级和调色仍存在后，再根据原设置决定是否重新打开自动写入 XMP。

目录内旗标、堆叠、集合等不由插件直接编辑。LrC 读取元数据可能改变目录中的可同步信息；因此必须先 Ctrl+S 并确认选中范围。真实环境尚未验证目录专有信息与新版本 ACR 的所有情况。

## 四、模式

| 模式 | 特点 |
|---|---|
| 快速 | 使用 1280 尺寸对内嵌 JPEG 整图检测 |
| 均衡 | 快速整图检测未找到目标时，再进行部分重叠的 1280 分块检测 |
| 精细 | 整图加分块检测，优先召回远处小目标及编队、鸟群，速度较慢 |

- 模型 YOLO11s 的 COCO 类别是通用 airplane 和 bird，不是专门训练的军机或鸟种识别模型；密集树枝遮挡、远处小鸟、飞机剪影、直升机、烟雾、特技编队均可能误检或漏检。对非常小的目标，可尝试精细模式和 0.15–0.2 置信度，但降低阈值会带来误检。插件不会自动识别鸟种。
- 使用 rawpy.extract_thumb() 读取可用最大内嵌预览，默认只处理 JPEG；仅显式开启半尺寸 RAW 后备解码时才调用 postprocess(half_size=True)。中文路径下可能需要将文件字节读取到内存，但仍只提取预览。模型在本机推理。
- 识别到多个主体时，根据场景的全部或最大主体策略计算外接矩形；留白保持至少一小块预览范围，避免无限放大单个像素。
- 为保护坐标准确性，跳过已旋转/镜像的图片、非零拉直角度、已有透视变换、宽高比不匹配、没有 JPEG 预览、虚拟副本，以及带 .acr 额外 sidecar 的照片。不适用于 JPEG/DNG 或有这些变换的照片。镜头校正和传感器预览视野也可能造成小偏差。
- 已手工修改的临时裁剪不会被恢复命令强制覆盖；会保留备份并报告冲突。
- 若多个目录或 LrC 目录共享同一物理 RAW/XMP，一处写入会影响该物理文件的 XMP。不要并行处理多个目录中的同一原片。

## 五、日志、备份与故障恢复

- jobs\日期-时间\report.tsv：逐张处理结果（ok、skip、error）。
- jobs\日期-时间\changed.txt：成功写入的索引，对应 manifest.txt 的 ARW 列表；v0.3 manifest.txt 的前十行为版本标识及任务配置（v0.2 为前九行），之后为照片路径；旧版的前六行为任务配置。日志中含完整本地路径，分享前注意隐私。
- state\backups.sqlite3：原始裁剪参数和完整原始 XMP 的恢复备份。不要删除此目录，不要在恢复完成前移动/重命名原片或卸载插件。备份文件会随处理量增加，应预留磁盘空间。可在关闭插件任务后独立备份该目录。
- 当 XMP 已被修改或 ARW 身份变化时，脚本会跳过并保留备份。如果处理遇到异常退出，在安全备份基础上检查报告和 XMP，再执行恢复。
- 恢复的备份会保留到后续确认 XMP 中已存在原始裁剪；所有历史完整备份仍作为应急资料保留。
- 如果需要紧急提取历史完整 XMP，可在插件目录的命令行运行：
  - .venv\Scripts\python.exe backend\recover_backup.py
  - .venv\Scripts\python.exe backend\recover_backup.py --export 1 --output C:\Temp\original_1.xmp
  这仅导出到指定的新文件，不会覆盖已有文件。完整历史 XMP **包含当时的元数据**，不要直接覆盖当前 XMP，否则可能损失选片后的评分或编辑。先备份当前文件再进行人工比较，常规情况下应使用恢复菜单。
- 若出现严重错误，请保留 report.tsv、error.txt（如存在）、state 数据库以及 LrC 版本号。先不要反复 Ctrl+S/读入，也不要删除 sidecar。

## 六、依赖与测试

- Lightroom SDK 官方开发入口：https://developer.adobe.com/lightroom-classic/
- Adobe XMP Camera Raw 命名空间：https://developer.adobe.com/xmp/docs/xmp-namespaces/crs/
- Adobe 元数据手动同步说明：https://helpx.adobe.com/lightroom-classic/desktop/organize-photos-in-lightroom-classic/metadata-basics-actions.html
- rawpy：https://pypi.org/project/rawpy/0.28.0/
- PyTorch CUDA 版本：https://download.pytorch.org/whl/cu130/torch/ 与 https://download.pytorch.org/whl/cu130/torchvision/
- Ultralytics：https://docs.ultralytics.com/ ，本插件不附带模型权重，首次安装从官方途径下载。第三方软件和模型适用其各自许可；若计划商业分发或集成，先核对许可要求。

安装依赖后运行：
  .venv\Scripts\python.exe -m unittest discover -s tests -v

这是针对单张裁剪几何、模拟 XMP、备份恢复、主体分类和两种策略、分块坐标映射与任务协议的逻辑测试，并非真实 ARW 或 LrC 集成测试。另附 tests/test_lua_presets.lua，可在插件目录通过独立 Lua 解释器运行 Lightroom API 模拟测试。
