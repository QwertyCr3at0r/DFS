-- layer1_vm.lua
-- Слой 1: Анализ виртуальной машины WeAreDevs
-- Строит opcode map из главного диспетчера while Z do

local M = {}

-- Извлекает числовые константы из ветки if Z < N
local function extract_thresholds(src)
    local thresholds = {}
    for val in src:gmatch('if Z<(-?%d+)') do
        table.insert(thresholds, tonumber(val))
    end
    for val in src:gmatch('if Z<%-?%d+%-%(%-?(%d+)%)') do
        table.insert(thresholds, tonumber(val))
    end
    -- убираем дубли и сортируем
    local seen = {}
    local unique = {}
    for _, v in ipairs(thresholds) do
        if not seen[v] then
            seen[v] = true
            table.insert(unique, v)
        end
    end
    table.sort(unique)
    return unique
end

-- Извлекает блоки VM (базовые блоки между Z= присваиваниями)
local function extract_blocks(src)
    local blocks = {}
    -- Каждый блок заканчивается на Z=<number> (переход к следующему состоянию)
    for block in src:gmatch('(Z=%-?%d+[^Z]+)') do
        local next_state = block:match('Z=(%-?%d+)')
        if next_state then
            table.insert(blocks, {
                code = block,
                next = tonumber(next_state),
            })
        end
    end
    return blocks
end

-- Определяет тип операции по содержимому блока
local function classify_block(code)
    if code:find('R%[r%[') and code:find('%+') and code:find('%*') then
        return "ARITHMETIC"
    elseif code:find('R%[r%[') and code:find('==') then
        return "COMPARE"
    elseif code:find('R%[r%[') and code:find('%.%.') then
        return "CONCAT"
    elseif code:find('R%[r%[') and (code:find('not ') or code:find('and ') or code:find('or ')) then
        return "LOGICAL"
    elseif code:find('Z=') and code:find('and') and code:find('or') then
        return "JUMP_CONDITIONAL"
    elseif code:find('V%[') and code:find('=nil') then
        return "CLOSE_UPVALUE"
    elseif code:find('R%[r%[') and code:find('%(') then
        return "CALL"
    elseif code:find('R%[r%[') then
        return "LOAD_STORE"
    else
        return "UNKNOWN"
    end
end

-- Строит таблицу алфавита из секции M{}
local function extract_alphabet(src)
    local alphabet = {}
    local m_section = src:match('local M=(%b{})')
    if not m_section then return alphabet end

    -- Формат: A=число, ["\056"]=число
    for ch, expr in m_section:gmatch('"\\(%d+)"%s*%]%s*=%s*(%-?%d+[+%-%-?%(%d+%)%d]*)') do
        local val = load('return ' .. expr)
        if val then
            local ok, v = pcall(val)
            if ok then alphabet[string.char(tonumber(ch))] = v end
        end
    end
    for ch, expr in m_section:gmatch('([A-Za-z+/])%s*=%s*(%-?%d+[+%-%d%(%)%s]*)') do
        if not alphabet[ch] then
            local val = load('return ' .. expr)
            if val then
                local ok, v = pcall(val)
                if ok then alphabet[ch] = v end
            end
        end
    end
    return alphabet
end

-- Декодирует строку из таблицы S через алфавит M
local function decode_string(s, alphabet)
    local G = 0
    local d = 0
    local result = {}
    local i = 1
    while i <= #s do
        local ch = s:sub(i, i)
        local y = alphabet[ch]
        if y then
            G = G + y * (64 ^ (3 - d))
            d = d + 1
            if d == 4 then
                d = 0
                local b1 = math.floor(G / 65536) % 256
                local b2 = math.floor(G / 256) % 256
                local b3 = G % 256
                table.insert(result, string.char(b1))
                table.insert(result, string.char(b2))
                table.insert(result, string.char(b3))
                G = 0
            end
        elseif ch == '=' then
            local b1 = math.floor(G / 65536) % 256
            table.insert(result, string.char(b1))
            if i < #s and s:sub(i+1, i+1) ~= '=' then
                local b2 = math.floor(G / 256) % 256
                table.insert(result, string.char(b2))
            end
            break
        end
        i = i + 1
    end
    return table.concat(result)
end

function M.analyze(src)
    local report = {}

    -- 1. Извлекаем алфавит
    local alphabet = extract_alphabet(src)
    report.alphabet_size = 0
    for _ in pairs(alphabet) do report.alphabet_size = report.alphabet_size + 1 end

    -- 2. Декодируем таблицу S
    local raw_strings = {}
    local s_section = src:match('local S=(%b{})')
    if s_section then
        for enc in s_section:gmatch('"([\\\\ %d;]+)"') do
            local nums = {}
            for n in enc:gmatch('\\(%d+)') do
                local v = tonumber(n)
                if v and v < 256 then
                    table.insert(nums, string.char(v))
                end
            end
            local decoded_layer1 = table.concat(nums)
            local decoded_layer2 = decode_string(decoded_layer1, alphabet)
            -- фильтруем читаемые строки
            local readable = decoded_layer2:gsub('[%c]', function(c)
                local b = string.byte(c)
                if b < 32 and b ~= 9 and b ~= 10 then return '.' end
                return c
            end)
            table.insert(raw_strings, readable)
        end
    end
    report.strings = raw_strings

    -- 3. Строим opcode map
    local thresholds = extract_thresholds(src)
    report.thresholds = thresholds
    report.opcode_count = #thresholds + 1

    -- 4. Анализируем блоки VM
    local blocks = extract_blocks(src)
    local opcode_map = {}
    for _, block in ipairs(blocks) do
        local op_type = classify_block(block.code)
        if not opcode_map[op_type] then opcode_map[op_type] = 0 end
        opcode_map[op_type] = opcode_map[op_type] + 1
    end
    report.opcode_map = opcode_map
    report.block_count = #blocks

    return report
end

return M
