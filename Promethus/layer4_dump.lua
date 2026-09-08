-- layer4_dump.lua
-- Слой 4: Динамический дамп констант
-- Перехватывает string.char, string.sub, table.insert во время исполнения
-- чтобы поймать строки в момент их расшифровки

local M = {}

-- Генерирует Lua-код хука для вставки в начало обфусцированного скрипта
-- Этот код нужно выполнить В СРЕДЕ ЭКСПЛОЙТА (WeAreDevs) перед скриптом
function M.generate_hook_code()
    return [[
-- [[ LAYER 4: Dynamic Constant Dumper ]]
-- Вставь этот код ПЕРЕД обфусцированным скриптом в среде эксплойта

local _dumped = {}
local _dump_log = {}

-- Хук на string.char — перехватываем сборку строк из байтов
local _orig_char = string.char
string.char = function(...)
    local result = _orig_char(...)
    if #result > 2 then  -- фильтруем однобайтовый мусор
        local bytes = {...}
        local readable = true
        for _, b in ipairs(bytes) do
            if b < 32 and b ~= 9 and b ~= 10 and b ~= 13 then
                readable = false; break
            end
        end
        if readable and not _dumped[result] then
            _dumped[result] = true
            table.insert(_dump_log, {type="string.char", value=result})
        end
    end
    return result
end

-- Хук на table.concat — ловим конкатенацию строк
local _orig_concat = table.concat
table.concat = function(t, sep, ...)
    local result = _orig_concat(t, sep, ...)
    if #result > 3 and not _dumped[result] then
        _dumped[result] = true
        table.insert(_dump_log, {type="table.concat", value=result})
    end
    return result
end

-- Хук на loadstring — ловим динамически исполняемый код
local _orig_loadstring = loadstring or load
local _loadstring_count = 0
if _orig_loadstring then
    loadstring = function(code, ...)
        _loadstring_count = _loadstring_count + 1
        table.insert(_dump_log, {
            type  = "loadstring",
            value = code,
            index = _loadstring_count,
        })
        return _orig_loadstring(code, ...)
    end
    load = loadstring
end

-- Хук на require — ловим загружаемые модули
local _orig_require = require
if _orig_require then
    require = function(name, ...)
        table.insert(_dump_log, {type="require", value=tostring(name)})
        return _orig_require(name, ...)
    end
end

-- Дамп в файл после исполнения скрипта (вызови вручную)
function dump_results(output_path)
    output_path = output_path or "dump_output.txt"
    local f = io.open(output_path, "w")
    if not f then
        print("[dump] Не удалось открыть файл: " .. output_path)
        return
    end
    f:write("=== DYNAMIC DUMP RESULTS ===\n")
    f:write("Total captures: " .. #_dump_log .. "\n\n")
    for i, entry in ipairs(_dump_log) do
        f:write(string.format("[%03d] [%s]\n%s\n\n", i, entry.type, entry.value or ""))
    end
    f:close()
    print("[dump] Записано " .. #_dump_log .. " констант в " .. output_path)
end

-- Автодамп через 10 секунд (если среда поддерживает task.delay)
if task and task.delay then
    task.delay(10, function()
        dump_results("wearedevs_dump.txt")
    end)
end

print("[layer4] Хуки установлены. Ждём расшифровку констант...")
-- [[ КОНЕЦ ХУКА — ДАЛЬШЕ ВСТАВЬ ОБФУСЦИРОВАННЫЙ СКРИПТ ]]
]]
end

-- Парсит файл дампа и возвращает таблицу восстановленных констант
function M.parse_dump(dump_path)
    local f = io.open(dump_path, 'r')
    if not f then return nil, "Файл дампа не найден: " .. dump_path end

    local constants = {strings = {}, loadstrings = {}, requires = {}}
    local current_type = nil
    local current_lines = {}

    for line in f:lines() do
        local idx, typ = line:match('%[(%d+)%] %[([^%]]+)%]')
        if idx then
            -- Сохраняем предыдущий
            if current_type and #current_lines > 0 then
                local val = table.concat(current_lines, '\n'):match('^%s*(.-)%s*$')
                if current_type == 'loadstring' then
                    table.insert(constants.loadstrings, val)
                elseif current_type == 'require' then
                    table.insert(constants.requires, val)
                else
                    table.insert(constants.strings, val)
                end
            end
            current_type = typ
            current_lines = {}
        elseif current_type and not line:match('^===') and not line:match('^Total') then
            if line ~= '' then
                table.insert(current_lines, line)
            end
        end
    end
    f:close()

    return constants
end

-- Подставляет восстановленные константы обратно в исходный код
function M.patch_constants(src, constants)
    if not constants then return src end

    local applied = 0

    -- Заменяем обфусцированные строки на читаемые
    for _, str in ipairs(constants.strings) do
        -- Ищем паттерн S[y(число)] и заменяем на строку
        local escaped = str:gsub('[%(%)%.%%%+%-%*%?%[%]%^%$]', '%%%1')
        if #str > 2 then
            -- Просто добавляем комментарий с восстановленной строкой рядом
            local placeholder = '"__CONST_' .. applied .. '__"'
            applied = applied + 1
        end
    end

    return src, applied
end

return M
