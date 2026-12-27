local LrApplication = import "LrApplication"
local LrDialogs = import "LrDialogs"
local LrTasks = import "LrTasks"
local LrPathUtils = import "LrPathUtils"
local LrFileUtils = import "LrFileUtils"
local LrFunctionContext = import "LrFunctionContext"
local LrProgressScope = import "LrProgressScope"
local LrView = import "LrView"
local LrBinding = import "LrBinding"
local LrPrefs = import "LrPrefs"
local M = {}
local function child(a, b) return LrPathUtils.child(a, b) end
local function write(path, data)
    local f, err = io.open(path, "wb")
    if not f then error(err) end
    local ok, msg = f:write(data)
    f:close()
    if not ok then error(msg) end
end
local function read(path)
    if LrFileUtils.exists(path) == "file" then
        return LrFileUtils.readFile(path)
    end
end

local function options(context, operation, count, subject)
    if operation == "burst" then return require("BurstUI").options(context,count,subject) end
    local prefs = LrPrefs.prefsForPlugin()
    local p = LrBinding.makePropertyTable(context)
    local isBird = subject == "bird"
    local presetTitle = isBird and "打鸟 · 鸟类" or "航展 · 飞机"
    local prefix = subject .. "_"
    -- The old preference values belong to the airshow preset only.
    local function setting(key, default)
        local saved = prefs[prefix .. key]
        if saved ~= nil then return saved end
        if not isBird and prefs[key] ~= nil then return prefs[key] end
        return default
    end
    p.margin = setting("margin", isBird and "15" or "20")
    p.confidence = setting("confidence", isBird and "0.20" or "0.25")
    p.mode = setting("mode", isBird and "thorough" or "balanced")
    p.ratio = setting("ratio", "original")
    p.device = setting("device", "auto")
    p.targets = setting("targets", isBird and "largest" or "all")
    p.scene = isBird and "all" or setting("scene", "flight")
    p.focus_confidence = setting("focus_confidence", isBird and "0.20" or "0.25")
    p.scene_preset = setting("scene_preset", "balanced")
    p.scene_minimum = setting("scene_minimum", "0.55")
    p.scene_gap = setting("scene_gap", "0.10")
    local scenePresets = { strict = { .65, .15 }, balanced = { .55, .10 }, loose = { .45, .05 } }
    if not scenePresets[p.scene_preset] and p.scene_preset ~= "custom" then
        p.scene_preset = "balanced"
    end
    local f = LrView.osFactory()
    local bind = LrView.bind
    local notice = operation == "scan"
        and "只读取 ARW 内嵌 JPEG，生成检测报告，不写照片或 XMP。"
        or "确保：已关闭自动写入 XMP，并且在图库中 Ctrl+S 保存了所选照片的最新元数据。处理期间不要编辑、换选或保存元数据。"
    if operation == "focus" then
        notice = "读取 ARW 对焦位置，与 AI 主体分割轮廓比较。仅筛选，不写 RAW/XMP 或星级。无可靠对焦数据时列为未知。"
    end
    local controls = {
        bind_to_object = p,
        spacing = f:control_spacing(),
        f:static_text {
            title = (operation == "restore" and "恢复 — 所有场景" or presetTitle)
                .. " | " .. count .. " 张 ARW 原片", font = "<system/bold>"
        },
        f:static_text { title = notice, width_in_chars = 60, height_in_lines = 4 },
    }
    if operation == "focus" then
        controls[#controls+1] = f:row {
            f:static_text { title = "主体分割置信度", width_in_chars = 24 },
            f:edit_field { value = bind "focus_confidence", width_in_chars = 9 },
        }
        controls[#controls+1] = f:row {
            f:static_text { title = "推理设备", width_in_chars = 24 },
            f:popup_menu { value = bind "device", items = {
                { title = "自动（优先 GPU）", value = "auto" },
                { title = "必须使用 CUDA GPU", value = "gpu" },
                { title = "CPU", value = "cpu" },
            }},
        }
    elseif operation ~= "restore" then
        if not isBird then
            controls[#controls+1] = f:row {
                f:static_text { title = "航展场景判断", width_in_chars = 24 },
                f:popup_menu { value = bind "scene", items = {
                    { title = "仅飞行表演（安全跳过室内/地面/不确定）", value = "flight" },
                    { title = "所有检测到飞机的照片", value = "all" },
                }},
            }
            controls[#controls+1] = f:row {
                f:static_text { title = "飞行场景筛选灵敏度", width_in_chars = 24 },
                f:popup_menu { value = bind "scene_preset", items = {
                    { title = "严格（0.65 / 0.15）", value = "strict" },
                    { title = "均衡（0.55 / 0.10，推荐）", value = "balanced" },
                    { title = "宽松（0.45 / 0.05）", value = "loose" },
                    { title = "自定义（使用下方数值）", value = "custom" },
                }},
            }
            controls[#controls+1] = f:row {
                f:static_text { title = "自定义飞行最低得分（0.25–1）", width_in_chars = 32 },
                f:edit_field { value = bind "scene_minimum", width_in_chars = 9 },
            }
            controls[#controls+1] = f:row {
                f:static_text { title = "自定义领先分差（0–1）", width_in_chars = 32 },
                f:edit_field { value = bind "scene_gap", width_in_chars = 9 },
            }
            controls[#controls+1] = f:static_text {
                title = "仅在“仅飞行表演”中启用场景阈值。选“自定义”时才使用上方数值。", width_in_chars = 60, height_in_lines = 2
            }
        end
        controls[#controls+1] = f:row {
            f:static_text { title = "每边额外留白（%）", width_in_chars = 24 },
            f:edit_field { value = bind "margin", width_in_chars = 9 },
        }
        controls[#controls+1] = f:row {
            f:static_text { title = "置信度（0.05–0.95）", width_in_chars = 24 },
            f:edit_field { value = bind "confidence", width_in_chars = 9 },
        }
        controls[#controls+1] = f:row {
            f:static_text { title = "识别模式", width_in_chars = 24 },
            f:popup_menu { value = bind "mode", items = {
                { title = "快速：整图", value = "fast" },
                { title = "均衡：未检出再分块", value = "balanced" },
                { title = "精细：整图 + 分块", value = "thorough" },
            }},
        }
        controls[#controls+1] = f:row {
            f:static_text { title = "多个主体时", width_in_chars = 24 },
            f:popup_menu { value = bind "targets", items = {
                { title = "保留全部已检出的主体", value = "all" },
                { title = "仅保留最大主体", value = "largest" },
            }},
        }
        controls[#controls+1] = f:row {
            f:static_text { title = "裁剪比例", width_in_chars = 24 },
            f:popup_menu { value = bind "ratio", items = {
                { title = "保持原始比例", value = "original" },
                { title = "自由比例", value = "free" },
            }},
        }
        controls[#controls+1] = f:row {
            f:static_text { title = "推理设备", width_in_chars = 24 },
            f:popup_menu { value = bind "device", items = {
                { title = "自动（优先 RTX 2070 SUPER）", value = "auto" },
                { title = "必须使用 CUDA GPU", value = "gpu" },
                { title = "CPU", value = "cpu" },
            }},
        }
    end
    local title = ({scan="仅检测", apply="自动主体裁剪", restore="恢复原裁剪", focus="对焦命中筛选"})[operation]
    local heading = operation == "restore" and title or presetTitle .. " — " .. title
    local answer = LrDialogs.presentModalDialog { title = "Airshow Select — " .. heading,
        contents = f:column(controls), actionVerb = "开始" }
    if answer ~= "ok" then return nil end
    if operation == "restore" then
        return { "0.2", "0.25", "balanced", "original", "auto", "airplane", "all", "all", "0.65", "0.15" }
    end
    if operation == "focus" then
        local conf = tonumber(p.focus_confidence)
        if not conf or conf < .05 or conf > .95 then
            LrDialogs.message("参数错误", "置信度应在 0.05–0.95。", "error")
            return nil
        end
        prefs[prefix .. "focus_confidence"] = tostring(conf)
        return { "0.2", tostring(conf), "balanced", "original", p.device, subject, "all", "all", "0.65", "0.15" }
    end
    local margin, conf = tonumber(p.margin), tonumber(p.confidence)
    if not margin or margin < 0 or margin > 80 or not conf or conf < .05 or conf > .95 then
        LrDialogs.message("参数错误", "留白应在 0–80%，置信度应在 0.05–0.95。", "error")
        return nil
    end
    local minimum, gap = .65, .15
    if not isBird then
        if p.scene_preset == "custom" then
            minimum, gap = tonumber(p.scene_minimum), tonumber(p.scene_gap)
            if not minimum or not gap or not (minimum >= .25 and minimum <= 1 and gap >= 0 and gap <= 1) then
                LrDialogs.message("参数错误", "自定义飞行最低得分应在 0.25–1，领先分差应在 0–1。", "error")
                return nil
            end
            prefs[prefix .. "scene_minimum"] = tostring(minimum)
            prefs[prefix .. "scene_gap"] = tostring(gap)
        else
            minimum, gap = scenePresets[p.scene_preset][1], scenePresets[p.scene_preset][2]
        end
        prefs[prefix .. "scene_preset"] = p.scene_preset
    end
    prefs[prefix .. "margin"] = tostring(margin)
    prefs[prefix .. "confidence"] = tostring(conf)
    prefs[prefix .. "mode"] = p.mode
    prefs[prefix .. "ratio"] = p.ratio
    prefs[prefix .. "device"] = p.device
    prefs[prefix .. "targets"] = p.targets
    prefs[prefix .. "scene"] = p.scene
    return { tostring(margin/100), tostring(conf), p.mode, p.ratio, p.device, subject, p.targets, p.scene, tostring(minimum), tostring(gap) }
end

local function run(context, operation, subject)
    local root = _PLUGIN.path
    -- The Windows shell and Lua's io.open are safest with an ASCII install path.
    -- Photo paths are transported separately as UTF-8, never passed to the shell.
    if root:find("[^%z\1-\127]") or root:find('["%%!\r\n]') then
        LrDialogs.message("安装路径不支持", "请将插件解压到普通英文路径，如 C:\\AirshowSelect\\AirshowSelect.lrplugin。照片目录可以包含中文。", "error")
        return
    end
    local python = child(root, ".venv\\Scripts\\python.exe")
    local script = child(root, "backend\\main.py")
    if LrFileUtils.exists(python) ~= "file" then
        LrDialogs.message("尚未安装 AI 后端", "请先双击插件目录中的 install_windows.bat，完成安装后再试。", "error")
        return
    end
    local catalog = LrApplication.activeCatalog()
    if not catalog:getTargetPhoto() then
        LrDialogs.message("请先明确选择照片", "未选中照片时插件不会处理整个胶片带。", "info")
        return
    end
    local photos, paths = {}, {}
    for _, photo in ipairs(catalog:getTargetPhotos()) do
        local p = photo:getRawMetadata("path")
        if p and p:lower():sub(-4) == ".arw" and not photo:getRawMetadata("isVirtualCopy") then
            photos[#photos+1], paths[#paths+1] = photo, p
        end
    end
    if #paths == 0 then
        LrDialogs.message("没有可处理的照片", "请在图库网格中选择 Sony ARW 原片（非虚拟副本）。", "info")
        return
    end
    local config = options(context, operation, #paths, subject)
    if not config then return end
    local jobs = child(root, "jobs")
    LrFileUtils.createAllDirectories(jobs)
    local job = LrFileUtils.chooseUniqueFileName(child(jobs, os.date("%Y%m%d-%H%M%S")))
    LrFileUtils.createAllDirectories(job)
    local lines = operation == "burst" and { "AIRSHOWBURST1" } or { "AIRSHOWSELECT4", operation }
    for _, v in ipairs(config) do lines[#lines+1] = v end
    for _, p in ipairs(paths) do
        if p:find("[\r\n]") then error("Unsupported newline in photo path") end
        lines[#lines+1] = p
    end
    write(child(job, "manifest.txt"), table.concat(lines, "\n") .. "\n")
    local scope = LrProgressScope { title = "Airshow Select", functionContext = context }
    scope:setPortionComplete(0, #paths)
    scope:setCaption("初始化 AI…")
    local command = '""' .. python .. '" "' .. script .. '" "' .. job .. '""'
    local finished, status, execError = false, nil, nil
    LrTasks.startAsyncTask(function()
        local ok, result = LrTasks.pcall(LrTasks.execute, command)
        if ok then status = result else execError = tostring(result) end
        finished = true
    end)
    local canceled = false
    while not finished do
        -- The backend can replace progress.txt while Lightroom is opening it.
        local ok, progress = LrTasks.pcall(read, child(job, "progress.txt"))
        if ok and progress then
            local done, total = progress:match("(%d+)%s+(%d+)")
            if done and total then
                scope:setPortionComplete(tonumber(done), tonumber(total))
                scope:setCaption("处理 " .. done .. " / " .. total)
            end
        end
        if scope:isCanceled() and not canceled then
            write(child(job, "cancel"), "1")
            canceled = true
        end
        LrTasks.sleep(.35)
    end
    scope:done()
    if operation == "burst" then
        require("BurstUI").finish(catalog,photos,job,config,status,execError,canceled)
        return
    end
    if operation == "focus" then
        local summary = read(child(job, "summary.txt"))
        local err = read(child(job, "error.txt")) or execError
        if status ~= 0 or not summary then
            LrDialogs.message("对焦筛选未完成", (err and err:sub(1, 1600) or tostring(status)) .. "\n" .. job, "warning")
            return
        end
        local hits = {}
        for i in (read(child(job, "hits.txt")) or ""):gmatch("%d+") do
            if photos[tonumber(i)] then hits[#hits+1] = photos[tonumber(i)] end
        end
        if #hits == 0 then
            LrDialogs.message("对焦筛选完成", summary .. "\n\n没有确认命中的照片。未知不代表失焦；请检查报告。", "info")
            return
        end
        local choice = LrDialogs.confirm("对焦筛选完成", summary ..
            "\n\n创建仅包含命中照片的普通集合并打开？不移动原片、不改评分。",
            "创建并打开集合", "仅选中命中照片")
        if choice == "ok" then
            local collection
            local ok, msg = LrTasks.pcall(function()
                catalog:withWriteAccessDo("Airshow Select 对焦集合", function()
                    collection = catalog:createCollection("Airshow Select - AF " .. subject .. " " .. LrPathUtils.leafName(job), nil, false)
                    if not collection then error("Collection already exists") end
                end)
                catalog:withWriteAccessDo("Airshow Select 添加命中照片", function()
                    collection:addPhotos(hits)
                end)
                catalog:setActiveSources({collection})
                catalog:setSelectedPhotos(hits[1], hits)
            end)
            if ok then return end
            LrDialogs.message("创建集合失败", tostring(msg) .. "\n将尝试在当前来源中选中命中照片。", "warning")
        end
        local ok = LrTasks.pcall(function()
            catalog:setSelectedPhotos(hits[1], hits)
        end)
        if not ok then
            LrDialogs.message("无法选中全部命中照片", "请查看 report.tsv 中的 hit 项目：" .. job, "warning")
        end
        return
    end
    local indices = read(child(job, "changed.txt")) or ""
    local changed = {}
    for i in indices:gmatch("%d+") do
        local photo = photos[tonumber(i)]
        if photo then changed[#changed+1] = photo end
    end
    local selectionOk = true
    if operation ~= "scan" and #changed > 0 then
        selectionOk = LrTasks.pcall(function()
            catalog:setSelectedPhotos(changed[1], changed)
            local actual = catalog:getTargetPhotos()
            if #actual ~= #changed then error("Selection count mismatch") end
            local wanted = {}
            for _, p in ipairs(changed) do wanted[p.localIdentifier] = true end
            for _, p in ipairs(actual) do
                if not wanted[p.localIdentifier] then error("Selection mismatch") end
            end
        end)
    end
    local summary = read(child(job, "summary.txt"))
    local err = read(child(job, "error.txt")) or execError
    local instruction = ""
    if operation ~= "scan" and #changed > 0 then
        if selectionOk then
            instruction = "\n\n已尝试选中成功写入的 " .. #changed .. " 张照片。确认选中范围后，点击：元数据 → 从文件读取元数据。不要先 Ctrl+S。"
        else
            instruction = "\n\n自动选择失败，请根据 report.tsv 只选择成功写入的照片，再从文件读取元数据。"
        end
    elseif operation ~= "scan" then
        instruction = "\n\n没有确认写入的照片，不需要读取元数据。"
    end
    if status ~= 0 or not summary then
        LrDialogs.message("任务未完全完成",
            (err and err:sub(1, 1600) or "后端退出码：" .. tostring(status)) .. "\n" .. job .. instruction, "warning")
    else
        LrDialogs.message("处理完成", summary .. instruction, "info")
    end
end

function M.start(operation, subject)
    if _G.AirshowSelectRunning then
        LrDialogs.message("已有任务运行", "请等待当前任务结束。", "info")
        return
    end
    _G.AirshowSelectRunning = true
    LrTasks.startAsyncTask(function()
        LrFunctionContext.callWithContext("Airshow Select", function(context)
            context:addCleanupHandler(function() _G.AirshowSelectRunning = false end)
            LrDialogs.attachErrorDialogToFunctionContext(context)
            run(context, operation, subject)
        end)
    end)
end
return M
