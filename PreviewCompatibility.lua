local LrTasks = import "LrTasks"
local LrDialogs = import "LrDialogs"
local LrFileUtils = import "LrFileUtils"
local LrPathUtils = import "LrPathUtils"
LrTasks.startAsyncTask(function()
    -- Do not toggle while a processing task is in flight.
    if _G.AirshowSelectRunning then
        LrDialogs.message("已有任务运行", "请先结束处理后再修改预览设置。", "warning")
        return
    end
    local state = LrPathUtils.child(_PLUGIN.path, "state")
    local flag = LrPathUtils.child(state, "allow_raw_preview_fallback")
    local enabled = LrFileUtils.exists(flag) == "file"
    local status = enabled and "已开启半尺寸 RAW 后备解码" or "仅使用内嵌 JPEG（默认）"
    local verb = enabled and "关闭后备解码" or "开启后备解码"
    local choice = LrDialogs.confirm("预览兼容性 — " .. status,
        "插件始终优先选择比例匹配的内嵌 JPEG。开启后，仅在没有匹配的预览时尝试半尺寸 RAW 解码（更慢，不修改原片）。仍无法对齐时跳过。",
        verb, "保持不变")
    if choice ~= "ok" then return end
    if enabled then
        LrFileUtils.delete(flag)
    else
        LrFileUtils.createAllDirectories(state)
        local f, err = io.open(flag, "wb")
        if not f then
            LrDialogs.message("无法保存设置", tostring(err), "error")
            return
        end
        f:write("1\n")
        f:close()
    end
    local now = LrFileUtils.exists(flag) == "file"
    LrDialogs.message("预览兼容性", now and "半尺寸 RAW 后备解码：已开启" or "半尺寸 RAW 后备解码：已关闭", "info")
end)
