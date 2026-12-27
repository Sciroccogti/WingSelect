-- Simulated Lightroom dialogs and catalog transaction rules.
local prefs, files, messages={}, {}, {}
local pending, answer, choice
local makeView=setmetatable({},{__index=function(_,key)
    if key=="control_spacing" then return function() return 0 end end
    return function(self,spec) return spec end
end})
local mocks={
    LrPrefs={prefsForPlugin=function() return prefs end},
    LrBinding={makePropertyTable=function() return {} end},
    LrView={osFactory=function() return makeView end,bind=function(key) return key end},
    LrDialogs={presentModalDialog=function(arg) pending(arg.contents.bind_to_object);return answer or "ok" end,
        confirm=function() return choice or "ok" end,
        message=function(_,msg) messages[#messages+1]=msg end},
    LrPathUtils={child=function(a,b) return a.."/"..b end,leafName=function(s) return s:match("[^/]+$") end},
    LrFileUtils={exists=function(path) return files[path] and "file" or nil end,readFile=function(path) return files[path] end},
    LrTasks={pcall=pcall},
}
function import(name) return mocks[name] or {} end
local plugin=dofile("BurstUI.lua")
pending=function(p)
    assert(p.gap=="1.0" and p.group_sim=="0.72" and p.duplicate_sim=="0.94")
    p.gap="1.25";p.top_n="3.0";p.group_collections=false
end
local a=plugin.options({},10,"airplane")
assert(a[1]=="airplane" and tonumber(a[5])==1.25 and a[8]=="3" and a[9]=="0")
pending=function(p)
    assert(p.gap=="0.7" and p.confidence=="0.20" and p.group_collections==true)
    p.gap="0.5";p.group_sim=".65";p.duplicate_sim=".92"
end
local b=plugin.options({},10,"bird")
assert(b[1]=="bird" and b[9]=="1" and tonumber(b[5])==.5)
pending=function(p) assert(tonumber(p.gap)==1.25 and p.group_collections==false) end
plugin.options({},10,"airplane")
pending=function(p) p.group_sim="0.95";p.duplicate_sim="0.90" end
assert(plugin.options({},10,"airplane")==nil)
pending=function(p) end
answer="cancel";assert(plugin.options({},10,"airplane")==nil);answer="ok"

-- Assert that sets and collections are not accessed until first transaction commits.
local catalog={tx=false,created={},sets={}}
function catalog:withWriteAccessDo(_,fn)
    assert(not self.tx)
    self.tx=true
    self.pending={}
    fn()
    self.tx=false
    for _,item in ipairs(self.pending) do item.ready=true end
end
function catalog:createCollectionSet(name,parent,prior)
    assert(self.tx and not prior and (not parent or parent.ready))
    local set={name=name,parent=parent}
    table.insert(self.pending,set);table.insert(self.sets,set)
    return set
end
function catalog:createCollection(name,parent,prior)
    assert(self.tx and parent.ready and not prior)
    local col={name=name,parent=parent}
    function col:addPhotos(members)
        assert(catalog.tx and self.ready)
        self.photos=members
    end
    table.insert(self.pending,col);table.insert(self.created,col)
    return col
end
function catalog:setActiveSources(sources) self.active=sources[1] end
function catalog:setSelectedPhotos(first,selected) self.selected=selected;assert(first==selected[1]) end
local job="jobs/test"
files[job.."/summary.txt"]="summary"
files[job.."/recommended.txt"]="2\n"
files[job.."/duplicate.txt"]="1\n"
files[job.."/alternate.txt"]="3\n"
files[job.."/review.txt"]="4\n"
files[job.."/groups.txt"]="1\t1\n1\t2\n1\t3\n"
local photos={{id=1},{id=2},{id=3},{id=4}}
plugin.finish(catalog,photos,job,b,0,nil,false)
assert(#catalog.sets==2 and #catalog.created==5)
assert(catalog.active.name=="01 推荐精选" and catalog.selected[1]==photos[2])
assert(#catalog.created[5].photos==3)
assert(catalog.created[2].photos[1]==photos[1])
plugin.finish(catalog,photos,job,b,0,nil,true)
assert(#catalog.created==5)
choice="cancel"
plugin.finish(catalog,photos,job,b,0,nil,false)
assert(#catalog.created==5)
print("Lua burst options / collection creation / cancellation mock tests passed")
