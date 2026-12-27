return {
    LrSdkVersion = 12.0,
    LrSdkMinimumVersion = 6.0,
    LrToolkitIdentifier = "local.airshowselect.arw",
    LrPluginName = "Airshow Select | 航展 & 打鸟",
    VERSION = { major = 0, minor = 4, revision = 1, build = 1 },
    LrLibraryMenuItems = {
        { title = "Airshow Select：航展 — 仅检测", file = "Scan.lua", enabledWhen = "photosSelected" },
        { title = "Airshow Select：航展 — 飞机主体裁剪", file = "Apply.lua", enabledWhen = "photosSelected" },
        { title = "Airshow Select：打鸟 — 仅检测", file = "ScanBird.lua", enabledWhen = "photosSelected" },
        { title = "Airshow Select：打鸟 — 鸟类主体裁剪", file = "ApplyBird.lua", enabledWhen = "photosSelected" },
        { title = "Airshow Select：航展 — 连拍智能选片", file = "BurstAirplane.lua", enabledWhen = "photosSelected" },
        { title = "Airshow Select：打鸟 — 连拍智能选片", file = "BurstBird.lua", enabledWhen = "photosSelected" },
        { title = "Airshow Select：航展 — 对焦命中筛选", file = "FocusAirplane.lua", enabledWhen = "photosSelected" },
        { title = "Airshow Select：打鸟 — 对焦命中筛选", file = "FocusBird.lua", enabledWhen = "photosSelected" },
        { title = "Airshow Select：预览兼容性设置", file = "PreviewCompatibility.lua" },
        { title = "Airshow Select：恢复原裁剪", file = "Restore.lua", enabledWhen = "photosSelected" },
    },
}
