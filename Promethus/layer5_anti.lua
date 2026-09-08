-- layer5_anti.lua
local M = {}

function M.generate_bypass_code()
    local lines = {
        "local _orig_getrawmetatable = getrawmetatable",
        "if getrawmetatable then",
        "    getrawmetatable = function(obj)",
        "        local mt = _orig_getrawmetatable(obj)",
        "        return mt",
        "    end",
        "end",
        "local _orig_pcall = pcall",
        "pcall = function(f, ...)",
        "    local results = {_orig_pcall(f, ...)}",
        "    return table.unpack(results)",
        "end",
        "print('[layer5] Байпасы установлены.')",
    }
    return table.concat(lines, "\n")
end

function M.find_protections(src)
    local found = {}
    local checks = {
        {pattern = "getrawmetatable", name = "Hook detection (getrawmetatable)"},
        {pattern = "string%.dump",    name = "Bytecode verification (string.dump)"},
        {pattern = "debug%.getinfo",  name = "Stack inspection (debug.getinfo)"},
        {pattern = "os%.clock",       name = "Timing check (os.clock)"},
        {pattern = "os%.time",        name = "Timing check (os.time)"},
        {pattern = "while true do",   name = "Infinite loop trap"},
        {pattern = "newproxy",        name = "Proxy object detection"},
    }
    for _, check in ipairs(checks) do
        if src:find(check.pattern) then
            table.insert(found, check.name)
        end
    end
    return found
end

return M
