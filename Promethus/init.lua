-- init.lua
-- Точка входа декомпилятора. Запускает все 5 слоёв последовательно.
-- Использование: lua deobf/init.lua <путь_к_файлу>

local path = arg and arg[1]
if not path then
    io.write("[error] Путь к файлу не передан\n")
    os.exit(1)
end

local f = io.open(path, 'r')
if not f then
    io.write("[error] Файл не найден: " .. path .. "\n")
    os.exit(1)
end
local src = f:read('*a')
f:close()

-- Загружаем модули
local base = arg and arg[0] and arg[0]:match('(.+)/[^/]+$') or '.'
package.path = base .. '/?.lua;' .. package.path

local detector = require('detector')
local layer2   = require('layer2_dce')
local layer3   = require('layer3_cfg')
local layer4   = require('layer4_dump')
local layer5   = require('layer5_anti')

-- Детектор
local obf_name, confidence = detector.detect(src)

if not obf_name then
    io.write("[unsupported]\n")
    io.write("Название обфускатора который вы хотите дампить: неизвестен\n")
    os.exit(0)
end

io.write("[detected] " .. obf_name .. " (уверенность: " .. confidence .. ")\n")

-- Только WeAreDevs поддерживается для полного анализа сейчас
local supported = {["WeAreDevs Obfuscator"] = true}
if not supported[obf_name] then
    io.write("[unsupported]\n")
    io.write("Не поддерживается, просим подождать.\n")
    io.write("Обфускатор: " .. obf_name .. "\n")
    os.exit(0)
end

-- СЛОЙ 2: DCE
io.write("\n[layer2] Dead Code Elimination...\n")
local cleaned, dce_passes = layer2.clean(src)
io.write("[layer2] Применено: " .. table.concat(dce_passes, ", ") .. "\n")

-- СЛОЙ 3: CFG
io.write("\n[layer3] Control Flow Analysis...\n")
local cfg = layer3.analyze(src)
io.write(string.format("[layer3] Блоков: %d | Веток: %d | Вызовов: %d | Слито: %d\n",
    cfg.block_count, cfg.branch_count, cfg.call_count, cfg.merged_count))
if #cfg.nodes > 0 then
    io.write("[layer3] Восстановленные if/else:\n")
    for _, node in ipairs(cfg.nodes) do
        io.write(string.format("  [block %d] %s\n", node.id, node.recovered))
    end
end

-- СЛОЙ 4: Динамический дамп
io.write("\n[layer4] Генерирую хук-код для динамического дампа...\n")
local hook_code = layer4.generate_hook_code()

-- СЛОЙ 5: Антидекомпайл
io.write("\n[layer5] Анализирую защиты...\n")
local protections = layer5.find_protections(src)
if #protections > 0 then
    io.write("[layer5] Найдены защиты:\n")
    for _, p in ipairs(protections) do
        io.write("  - " .. p .. "\n")
    end
else
    io.write("[layer5] Защиты не найдены\n")
end
local bypass_code = layer5.generate_bypass_code()

-- Формируем финальный вывод
io.write("\n[result]\n")

-- Секция 1: Очищенный код (после DCE)
io.write("=== ОЧИЩЕННЫЙ КОД (DCE) ===\n")
io.write(cleaned)
io.write("\n")

-- Секция 2: Хук для динамического дампа
io.write("\n=== ХУК ДЛЯ ДИНАМИЧЕСКОГО ДАМПА (вставить в среду эксплойта) ===\n")
io.write(bypass_code)
io.write(hook_code)
io.write("\n-- [[ СЮДА ВСТАВЬ ОБФУСЦИРОВАННЫЙ СКРИПТ ]]\n")
