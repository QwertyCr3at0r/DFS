-- layer4_dump.lua
local M = {}

function M.generate_hook_code()
    local lines = {
        "local _dumped = {}",
        "local _dump_log = {}",
        "local _orig_char = string.char",
        "string.char = function(...)",
        "    local result = _orig_char(...)",
        "    if #result > 2 and not _dumped[result] then",
        "        _dumped[result] = true",
        "        table.insert(_dump_log, {type='string.char', value=result})",
        "    end",
        "    return result",
        "end",
        "local _orig_concat = table.concat",
        "table.concat = function(t, sep, ...)",
        "    local result = _orig_concat(t, sep, ...)",
        "    if #result > 3 and not _dumped[result] then",
        "        _dumped[result] = true",
        "        table.insert(_dump_log, {type='table.concat', value=result})",
        "    end",
        "    return result",
        "end",
        "function dump_results(path)",
        "    path = path or 'dump_output.txt'",
        "    local f = io.open(path, 'w')",
        "    if not f then return end",
        "    f:write('=== DUMP ===\n')",
        "    for i, e in ipairs(_dump_log) do",
        "        f:write(i .. ' [' .. e.type .. ']\n' .. (e.value or '') .. '\n\n')",
        "    end",
        "    f:close()",
        "end",
        "print('[layer4] Хуки установлены.')",
    }
    return table.concat(lines, "\n")
end

function M.parse_dump(dump_path)
    local f = io.open(dump_path, "r")
    if not f then return nil, "Файл не найден" end
    local constants = {strings = {}, loadstrings = {}}
    for line in f:lines() do
        if line ~= "" and not line:find("^===") and not line:find("^%d+") then
            table.insert(constants.strings, line)
        end
    end
    f:close()
    return constants
end

return M
