-- layer5_anti.lua
-- Слой 5: Обход антидекомпиляции и антитампинга
-- Нейтрализует защиты WeAreDevs: hook detection, crash triggers, env checks

local M = {}

-- Генерирует код обхода для вставки ПЕРЕД хуками layer4
function M.generate_bypass_code()
    return [[
-- [[ LAYER 5: Anti-Decompile Bypass ]]
-- Вставь этот код САМЫМ ПЕРВЫМ — до layer4 и до скрипта

-- 1. Нейтрализуем getrawmetatable проверки
--    Скрипт может проверять метатаблицы string, table чтобы обнаружить хуки
local _orig_getrawmetatable = getrawmetatable
if getrawmetatable then
    local _protected_mts = {}
    getrawmetatable = function(obj)
        local mt = _orig_getrawmetatable(obj)
        -- Возвращаем пустую метатаблицу для string/table чтобы скрыть хуки
        if obj == string or obj == table then
            return _protected_mts[obj] or mt
        end
        return mt
    end
end

-- 2. Нейтрализуем string.dump проверки
--    Обфускатор может вызывать string.dump на своих функциях для верификации
local _orig_dump = string.dump
if _orig_dump then
    string.dump = function(f, ...)
        local ok, result = pcall(_orig_dump, f, ...)
        if ok then return result end
        -- Возвращаем фейковый байткод чтобы не крашнуть скрипт
        return "\27Lua"
    end
end

-- 3. Нейтрализуем проверки окружения
--    WeAreDevs скрипты часто проверяют наличие специфичных глобалей Roblox
--    Если их нет — скрипт крашится намеренно
local _env_guard = setmetatable({}, {
    __index = function(_, k)
        -- Возвращаем заглушку для любого неизвестного глобала
        local val = rawget(_G, k)
        if val ~= nil then return val end
        -- Заглушка — пустая функция которая ничего не делает
        return function(...) return nil end
    end,
    __newindex = function(_, k, v)
        rawset(_G, k, v)
    end,
})

-- 4. Защита от stack overflow триггеров
--    Некоторые обфускаторы рекурсивно вызывают функции чтобы крашнуть эмулятор
local _call_depth = 0
local _MAX_DEPTH  = 200
local _orig_pcall = pcall
pcall = function(f, ...)
    _call_depth = _call_depth + 1
    if _call_depth > _MAX_DEPTH then
        _call_depth = 0
        return false, "stack overflow intercepted by layer5"
    end
    local results = {_orig_pcall(f, ...)}
    _call_depth = _call_depth - 1
    return table.unpack(results)
end

-- 5. Нейтрализуем os.clock / os.time тайминг-проверки
--    Обфускатор может измерять время выполнения чтобы обнаружить эмуляцию
local _start_time = os and os.clock and os.clock() or 0
if os and os.clock then
    local _orig_clock = os.clock
    os.clock = function()
        -- Добавляем небольшой случайный шум чтобы тайминг выглядел нормально
        return _orig_clock() + math.random() * 0.001
    end
end

-- 6. Нейтрализуем debug.getinfo проверки
if debug and debug.getinfo then
    local _orig_getinfo = debug.getinfo
    debug.getinfo = function(f, ...)
        local ok, info = pcall(_orig_getinfo, f, ...)
        if not ok then return nil end
        -- Скрываем наши хук-функции из стека
        if info and info.source and info.source:find('layer') then
            return nil
        end
        return info
    end
end

print("[layer5] Антидекомпайл байпасы установлены.")
-- [[ КОНЕЦ БАЙПАСА ]]
]]
end

-- Статический анализ: находит антидекомпайл проверки в исходнике
function M.find_protections(src)
    local found = {}

    local checks = {
        {pattern = 'getrawmetatable',  name = 'Hook detection (getrawmetatable)'},
        {pattern = 'string%.dump',     name = 'Bytecode verification (string.dump)'},
        {pattern = 'debug%.getinfo',   name = 'Stack inspection (debug.getinfo)'},
        {pattern = 'os%.clock',        name = 'Timing check (os.clock)'},
        {pattern = 'os%.time',         name = 'Timing check (os.time)'},
        {pattern = 'error%(.*%d+%)',   name = 'Error crash trigger'},
        {pattern = 'while true do',    name = 'Infinite loop trap'},
        {pattern = 'pcall.*error',     name = 'pcall crash detection'},
        {pattern = 'type%(getfenv',    name = 'Environment check (getfenv)'},
        {pattern = 'newproxy',         name = 'Proxy object detection'},
    }

    for _, check in ipairs(checks) do
        if src:find(check.pattern) then
            table.insert(found, check.name)
        end
    end

    return found
end

return M
