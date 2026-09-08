-- layer2_dce.lua
-- Слой 2: Dead Code Elimination
-- Удаляет мусорный код: if false, if true, пустые do end, математический мусор

local M = {}

-- Упрощает числовые выражения
local function simplify_numbers(src)
    local changed = true
    local passes = 0
    while changed and passes < 20 do
        changed = false
        passes = passes + 1

        -- (A+B) -> результат
        src = src:gsub('%((-?%d+)%+(-?%d+)%)', function(a, b)
            local v = tonumber(a) + tonumber(b)
            if math.abs(v) < 2^32 then changed = true; return tostring(v) end
            return '(' .. a .. '+' .. b .. ')'
        end)

        -- (A-(-B)) -> A+B
        src = src:gsub('%((-?%d+)%-%(%-(%d+)%)%)', function(a, b)
            changed = true
            return tostring(tonumber(a) + tonumber(b))
        end)

        -- (A-B) -> результат
        src = src:gsub('%((-?%d+)%-(%d+)%)', function(a, b)
            local v = tonumber(a) - tonumber(b)
            if math.abs(v) < 2^32 then changed = true; return tostring(v) end
            return '(' .. a .. '-' .. b .. ')'
        end)

        -- A+-B -> A-B
        src = src:gsub('(%d+)%+%-(%d+)', function(a, b)
            changed = true
            return tostring(tonumber(a) - tonumber(b))
        end)
    end
    return src
end

-- Убирает if false then ... end
local function remove_if_false(src)
    local changed = true
    while changed do
        changed = false
        local new = src:gsub('if%s+false%s+then%s*(.-)%s*end%s*\n?', function()
            changed = true
            return ''
        end)
        src = new
    end
    return src
end

-- Упрощает if true then ... end -> просто ...
local function simplify_if_true(src)
    local changed = true
    while changed do
        changed = false
        local new = src:gsub('if%s+true%s+then%s*(.-)%s*end%s*\n?', function(body)
            if not body:find('\n.*\n') then -- только однострочные
                changed = true
                return body .. '\n'
            end
            return 'if true then\n' .. body .. '\nend\n'
        end)
        src = new
    end
    return src
end

-- Убирает пустые do end
local function remove_empty_do(src)
    return src:gsub('do%s*end%s*\n?', '')
end

-- Убирает переменные вида local x = A op B где A и B числа и x нигде не используется
local function remove_unused_locals(src)
    -- Находим все local x = <число> паттерны
    local assignments = {}
    for varname, val in src:gmatch('local%s+([%a_][%w_]*)%s*=%s*(%-?%d+)%s*\n') do
        assignments[varname] = val
    end

    -- Проверяем использование
    for varname, _ in pairs(assignments) do
        -- Считаем вхождения (2 = объявление + хотя бы одно использование)
        local count = 0
        for _ in src:gmatch('%f[%w_]' .. varname .. '%f[^%w_]') do
            count = count + 1
        end
        if count <= 1 then
            -- Используется только в объявлении — удаляем
            src = src:gsub('local%s+' .. varname .. '%s*=%s*%-?%d+%s*\n', '')
        end
    end
    return src
end

-- Убирает тройные+ переносы строк
local function normalize_whitespace(src)
    src = src:gsub('\n\n\n+', '\n\n')
    src = src:gsub('^%s+', '')
    src = src:gsub('%s+$', '')
    return src
end

-- Убирает заголовок обфускатора
local function strip_header(src)
    return src:gsub('^%-%-!?%[%[.-%]%]%s*', '')
        :gsub('^%-%-[^\n]*\n', '')
end

function M.clean(src)
    local applied = {}

    local function pass(name, fn)
        local new = fn(src)
        if new ~= src then
            table.insert(applied, name)
            src = new
        end
    end

    pass('strip_header',         strip_header)
    pass('simplify_numbers',     simplify_numbers)
    pass('remove_if_false',      remove_if_false)
    pass('simplify_if_true',     simplify_if_true)
    pass('remove_empty_do',      remove_empty_do)
    pass('remove_unused_locals', remove_unused_locals)
    pass('normalize_whitespace', normalize_whitespace)

    return src, applied
end

return M
