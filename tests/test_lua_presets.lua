-- Lightweight mock of the Lightroom UI APIs: verifies settings and migration.
-- This is not a Lightroom host integration test.
local prefs = { margin = "23" } -- v0.1 value applies only to aircraft.
local pending
local makeView = setmetatable({}, { __index = function(_, key)
    if key == "control_spacing" then return function() return 0 end end
    return function(self, spec) return spec end
end })
local mocks = {
    LrPrefs = { prefsForPlugin = function() return prefs end },
    LrBinding = { makePropertyTable = function() return {} end },
    LrView = { osFactory = function() return makeView end,
               bind = function(name) return name end },
    LrDialogs = { presentModalDialog = function(arg)
        local props = arg.contents.bind_to_object
        assert(pending)
        pending(props)
        return "ok"
    end, message = function(_, msg) error(msg) end },
}
function import(name) return mocks[name] or {} end
local plugin = dofile("Run.lua")
local function up(fn, name)
    for i=1,100 do
        local k, v = debug.getupvalue(fn, i)
        if k == name then return v end
        if k == nil then break end
    end
    error("missing upvalue: "..name)
end
local options = up(up(plugin.start,"run"),"options")
pending = function(p)
    assert(p.margin == "23" and p.confidence == "0.25")
    assert(p.mode == "balanced" and p.targets == "all")
    p.margin, p.confidence, p.targets = "25", "0.30", "largest"
end
local a=options({}, "apply", 2, "airplane")
assert(tonumber(a[1]) == 0.25 and tonumber(a[2]) == 0.30 and a[6] == "airplane" and a[7]=="largest")
pending = function(p)
    assert(p.margin == "15" and p.confidence == "0.20")
    assert(p.mode == "thorough" and p.targets == "largest")
    p.margin, p.confidence, p.targets = "10", "0.15", "all"
end
local b=options({}, "scan", 2, "bird")
assert(tonumber(b[1]) == 0.10 and tonumber(b[2]) == 0.15 and b[6] == "bird" and b[7]=="all")
pending = function(p)
    assert(tonumber(p.margin) == 25 and tonumber(p.confidence) == .30)
    assert(p.targets == "largest")
end
options({}, "scan", 1, "airplane")
pending = function(p)
    assert(tonumber(p.margin) == 10 and tonumber(p.confidence) == .15)
    assert(p.targets == "all")
end
options({}, "apply", 1, "bird")
pending = function(p) end
options({}, "restore", 1, "airplane")
assert(tonumber(prefs.airplane_margin)==25 and tonumber(prefs.bird_margin)==10)
print("Lua preset isolation/migration mock test passed")
