-- Burst selection settings and collection-only output. No image/XMP/ratings writes.
local LrDialogs = import "LrDialogs"
local LrView = import "LrView"
local LrBinding = import "LrBinding"
local LrPrefs = import "LrPrefs"
local LrPathUtils = import "LrPathUtils"
local LrFileUtils = import "LrFileUtils"
local LrTasks = import "LrTasks"
local M = {}
local function child(a,b) return LrPathUtils.child(a,b) end
local function read(job,name)
    local path=child(job,name)
    if LrFileUtils.exists(path)=="file" then return LrFileUtils.readFile(path) end
end

function M.options(context,count,subject)
    local bird=subject=="bird"
    local prefs=LrPrefs.prefsForPlugin()
    local p=LrBinding.makePropertyTable(context)
    local prefix=subject.."_burst_"
    local function get(key,default)
        local value=prefs[prefix..key]
        if value~=nil then return value end
        return default
    end
    p.gap=get("gap",bird and "0.7" or "1.0")
    p.group_sim=get("group_sim",bird and "0.70" or "0.72")
    p.duplicate_sim=get("duplicate_sim","0.94")
    p.top_n=get("top_n","2")
    p.confidence=get("confidence",bird and "0.20" or "0.25")
    p.mode=get("mode","balanced")
    p.device=get("device","auto")
    p.group_collections=get("group_collections",true)
    local f=LrView.osFactory()
    local bind=LrView.bind
    local function numberRow(title,key)
        return f:row {
            f:static_text {title=title,width_in_chars=32},
            f:edit_field {value=bind(key),width_in_chars=9},
        }
    end
    local answer=LrDialogs.presentModalDialog {
        title="Airshow Select — 连拍智能选片",
        actionVerb="分析",
        contents=f:column {
            bind_to_object=p,
            spacing=f:control_spacing(),
            f:static_text {title=(bird and "打鸟" or "航展").." | "..count.." 张 ARW 原片",font="<system/bold>"},
            f:static_text {title="按拍摄时间和主体相似度分组，标记高度相似候选，再按主体细节推荐每组照片。无需 Ctrl+S，不写 RAW/XMP、评分或旗标；重复候选不会删除。",width_in_chars=62,height_in_lines=4},
            numberRow("连拍间隔上限（秒，0.05–10）","gap"),
            numberRow("分组相似度（0.40–0.95）","group_sim"),
            numberRow("去重相似度（0.75–1）","duplicate_sim"),
            numberRow("每组最多推荐（1–20 张）","top_n"),
            numberRow("主体识别置信度（0.05–0.95）","confidence"),
            f:row {
                f:static_text {title="识别模式",width_in_chars=32},
                f:popup_menu {value=bind("mode"),items={
                    {title="快速：整图",value="fast"},
                    {title="均衡：未检出再分块",value="balanced"},
                    {title="精细：整图 + 分块",value="thorough"},
                }},
            },
            f:row {
                f:static_text {title="推理设备",width_in_chars=32},
                f:popup_menu {value=bind("device"),items={
                    {title="自动（优先 GPU）",value="auto"},
                    {title="必须使用 CUDA GPU",value="gpu"},
                    {title="CPU",value="cpu"},
                }},
            },
            f:checkbox {title="为每个连拍组额外创建集合（最多 150 组）",value=bind("group_collections")},
            f:static_text {title="相似度越高越保守；分组阈值不得高于去重阈值。推荐分数仅用于组内比较；未检测到主体或元数据不足的照片进入人工复核。",width_in_chars=62,height_in_lines=3},
        }
    }
    if answer~="ok" then return nil end
    local gap,gs,ds,n,conf=tonumber(p.gap),tonumber(p.group_sim),tonumber(p.duplicate_sim),tonumber(p.top_n),tonumber(p.confidence)
    if not (gap and gs and ds and n and conf and gap>=.05 and gap<=10
        and gs>=.40 and gs<=.95 and ds>=.75 and ds<=1 and ds>=gs
        and n>=1 and n<=20 and n==math.floor(n) and conf>=.05 and conf<=.95) then
        LrDialogs.message("参数错误","请检查各项范围、每组推荐张数为整数、去重相似度不低于分组相似度。","error")
        return nil
    end
    prefs[prefix.."gap"]=tostring(gap)
    prefs[prefix.."group_sim"]=tostring(gs)
    prefs[prefix.."duplicate_sim"]=tostring(ds)
    prefs[prefix.."top_n"]=string.format("%.0f",n)
    prefs[prefix.."confidence"]=tostring(conf)
    prefs[prefix.."mode"]=p.mode
    prefs[prefix.."device"]=p.device
    prefs[prefix.."group_collections"]=p.group_collections
    return {subject,p.device,p.mode,tostring(conf),tostring(gap),tostring(gs),tostring(ds),string.format("%.0f",n),p.group_collections and "1" or "0"}
end

local function readIndices(content, photos)
    local out,seen={},{}
    for line in (content or ""):gmatch("[^\r\n]+") do
        local idx=tonumber(line:match("^%s*(%d+)%s*$"))
        if idx and photos[idx] and not seen[idx] then
            out[#out+1]=photos[idx]
            seen[idx]=true
        end
    end
    return out
end

local function readGroups(content, photos)
    local groups,ids,seen={},{},{}
    for line in (content or ""):gmatch("[^\r\n]+") do
        local g,i=line:match("^(%d+)\t(%d+)$")
        g,i=tonumber(g),tonumber(i)
        if g and g>0 and photos[i] and not seen[i] then
            if not groups[g] then groups[g]={};ids[#ids+1]=g end
            table.insert(groups[g],photos[i]);seen[i]=true
        end
    end
    table.sort(ids)
    local out={}
    for _,id in ipairs(ids) do
        if #groups[id]>1 then
            out[#out+1]={name=string.format("连拍 %04d (%d)",id,#groups[id]),photos=groups[id]}
        end
    end
    return out
end

-- Lightroom makes new sets/collections available only after the write-access
-- callback returns; create and populate them in separate transactions.
local function createSet(catalog,name,parent)
    local set
    catalog:withWriteAccessDo("Airshow Select 创建集合组",function()
        set=catalog:createCollectionSet(name,parent,false)
        if not set then error("Collection set already exists") end
    end)
    if not set then error("Collection set was not created") end
    return set
end

local function createCollections(catalog,parent,specs)
    local created={}
    -- Avoid an excessively long single catalog write for many burst groups.
    for first=1,#specs,20 do
        local last=math.min(#specs,first+19)
        catalog:withWriteAccessDo("Airshow Select 创建选片集合",function()
            for j=first,last do
                local c=catalog:createCollection(specs[j].name,parent,false)
                if not c then error("Collection already exists: "..specs[j].name) end
                created[j]=c
            end
        end)
        catalog:withWriteAccessDo("Airshow Select 将照片加入集合",function()
            for j=first,last do
                if not created[j] then error("No collection: "..specs[j].name) end
                created[j]:addPhotos(specs[j].photos)
            end
        end)
    end
    return created
end

function M.finish(catalog,photos,job,config,status,execError,canceled)
    local summary=read(job,"summary.txt")
    if status~=0 or not summary then
        local err=read(job,"error.txt") or execError or tostring(status)
        LrDialogs.message("连拍选片未完成",err:sub(1,1600).."\n"..job,"warning")
        return
    end
    if canceled or read(job,"cancel") then
        LrDialogs.message("连拍选片已取消",summary.."\n未创建推荐集合。","info")
        return
    end
    local specs={}
    local kinds={
        {"recommended.txt","01 推荐精选"},
        {"duplicate.txt","02 相似重复候选（待复核）"},
        {"alternate.txt","03 其他不同照片"},
        {"review.txt","04 人工复核"},
    }
    local recommended
    for _,kind in ipairs(kinds) do
        local members=readIndices(read(job,kind[1]),photos)
        if #members>0 then
            local spec={name=kind[2],photos=members}
            specs[#specs+1]=spec
            if kind[1]=="recommended.txt" then recommended=spec end
        end
    end
    if #specs==0 then
        LrDialogs.message("连拍选片完成",summary.."\n没有可用结果。","info")
        return
    end
    local groups=config[9]=="1" and readGroups(read(job,"groups.txt"),photos) or {}
    local note=""
    if #groups>150 then
        note="\n连拍组超过 150；为避免生成过多集合，将只创建分类集合。所有分组仍记录在 report.tsv。"
        groups={}
    elseif #groups>0 then
        note="\n将额外创建 "..#groups.." 个连拍分组集合。"
    end
    local choice=LrDialogs.confirm("连拍选片完成",summary..note.."\n\n是否创建普通集合？所有原片保留；相似候选仅供人工检查。",
        "创建集合","仅保留报告")
    if choice~="ok" then return end
    local ok,err=LrTasks.pcall(function()
        local set=createSet(catalog,"Airshow Select - Burst "..config[1].." "..LrPathUtils.leafName(job),nil)
        local collections=createCollections(catalog,set,specs)
        if #groups>0 then
            local groupSet=createSet(catalog,"05 连拍分组",set)
            createCollections(catalog,groupSet,groups)
        end
        if recommended then
            catalog:setActiveSources({collections[1]})
            catalog:setSelectedPhotos(recommended.photos[1],recommended.photos)
        else
            catalog:setActiveSources({collections[1]})
        end
    end)
    if not ok then
        LrDialogs.message("集合创建未完全完成",tostring(err).."\n可能已有部分集合生成，全部报告保留于："..job,"warning")
    end
end
return M
