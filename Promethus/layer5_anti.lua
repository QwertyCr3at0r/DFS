-- layer5_anti.lua
local M = {}

function M.generate_bypass_code()
    return [[
-- [[ LAYER 5: Anti-Decompile Bypass ]]

local _orig_getrawmetatable = getrawmetatable
if getrawmetatable then
    local _protected_mts = {}
    getrawmetatable = function(obj)
        local mt = _orig_getrawmetatable(obj)
        if obj == string or obj == table then
            return _protected_mts[obj] or mt
        end
        return mt
    end
end

local _orig_dump = string.dump
if _orig_dump then
    string.dump = function(f, ...)
        local ok, result = pcall(_orig_dump, f, ...)
        if ok then return result end
        return "\27Lua"
    end
end

local _orig_pcall = pcall
pcall = function(f, ...)
    local results = {_orig_pcall(f, ...)}
    return table.unpack(results)
end

if os and os.clock then
    local _orig_clock = os.clock
    os.clock = function()
        return _orig_clock() + math.random() * 0.001
    end
end

print("[layer5] Байпасы установлены.")
]]
end

function M.find_protections(src)
    local found = {}
    local checks = {
        {pattern = 'getrawmetatable', name = 'Hook detection (getrawmetatable)'},
        {pattern = 'string%.dump',    name = 'Bytecode verification (string.dump)'},
        {pattern = 'debug%.getinfo',  name = 'Stack inspection (debug.getinfo)'},
        {pattern = 'os%.clock',       name = 'Timing check (os.clock)'},
        {pattern = 'os%.time',        name = 'Timing check (os.time)'},
        {pattern = 'while true do',   name = 'Infinite loop trap'},
        {pattern = 'newproxy',        name = 'Proxy object detection'},
    }
    for _, check in ipairs(checks) do
        if src:find(check.pattern) then
            table.insert(found, check.name)
        end
    end
    return found
end

return M
