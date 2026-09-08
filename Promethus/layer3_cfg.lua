-- layer3_cfg.lua
-- Слой 3: Control Flow Graph — восстановление потока управления
-- Анализирует диспетчер состояний while Z do и строит CFG

local M = {}

-- Извлекает все базовые блоки из диспетчера
local function extract_basic_blocks(src)
    local blocks = {}

    -- Ищем паттерн: Z=<число> в конце каждого блока
    -- Каждый блок — код между двумя Z=<число> присваиваниями
    local current_state = nil
    local current_lines = {}

    for line in (src .. '\n'):gmatch('([^\n]*)\n') do
        -- Новое состояние VM
        local new_state = line:match('^%s*Z%s*=%s*(%-?%d+)%s*$')
        if new_state then
            if current_state and #current_lines > 0 then
                blocks[current_state] = {
                    id = tonumber(current_state),
                    code = table.concat(current_lines, '\n'),
                    next = tonumber(new_state),
                }
            end
            current_state = new_state
            current_lines = {}
        elseif current_state then
            table.insert(current_lines, line)
        end
    end

    return blocks
end

-- Определяет тип блока
local function classify(code)
    if code:find('and%s+%-?%d+%s+or%s+%-?%d+') then
        return 'branch'   -- условный переход
    elseif code:find('R%[r%[') and code:find('%(') and not code:find('==') then
        return 'call'     -- вызов функции
    elseif code:find('R%[r%[') and code:find('==') then
        return 'compare'  -- сравнение
    elseif code:find('R%[r%[') then
        return 'assign'   -- присваивание
    else
        return 'other'
    end
end

-- Строит граф переходов
local function build_graph(blocks)
    local graph = {}
    for id, block in pairs(blocks) do
        local node = {
            id = tonumber(id),
            type = classify(block.code),
            next = block.next,
            code = block.code,
            preds = {},  -- предшественники
        }
        graph[tonumber(id)] = node
    end

    -- Заполняем предшественников
    for _, node in pairs(graph) do
        if node.next and graph[node.next] then
            table.insert(graph[node.next].preds, node.id)
        end
    end

    return graph
end

-- Находит линейные цепочки (A -> B -> C без ветвлений) и объединяет их
local function merge_linear_chains(graph)
    local merged = {}
    local visited = {}

    for start_id, node in pairs(graph) do
        if not visited[start_id] and #node.preds <= 1 then
            local chain = {node}
            local current = node
            visited[start_id] = true

            while current.next and graph[current.next] and
                  #graph[current.next].preds == 1 and
                  not visited[current.next] do
                current = graph[current.next]
                visited[current.id] = true
                table.insert(chain, current)
            end

            if #chain > 1 then
                -- Объединяем блоки
                local combined_code = {}
                for _, b in ipairs(chain) do
                    table.insert(combined_code, '-- [block ' .. b.id .. ']')
                    table.insert(combined_code, b.code)
                end
                merged[start_id] = {
                    id = start_id,
                    type = 'merged',
                    code = table.concat(combined_code, '\n'),
                    next = chain[#chain].next,
                    chain_length = #chain,
                }
            else
                merged[start_id] = node
            end
        end
    end

    return merged
end

-- Восстанавливает if/else структуры из branch блоков
local function recover_if_else(graph)
    local recovered = {}

    for id, node in pairs(graph) do
        if node.type == 'branch' then
            -- Паттерн: Z = condition and TRUE_STATE or FALSE_STATE
            local cond, true_st, false_st = node.code:match(
                'Z%s*=%s*(.-)%s+and%s+(%-?%d+)%s+or%s+(%-?%d+)'
            )
            if cond then
                node.recovered = string.format(
                    'if %s then\n  -- goto block %s\nelse\n  -- goto block %s\nend',
                    cond, true_st, false_st
                )
                node.true_branch = tonumber(true_st)
                node.false_branch = tonumber(false_st)
            end
        end
        recovered[id] = node
    end

    return recovered
end

function M.analyze(src)
    local report = {}

    local blocks = extract_basic_blocks(src)
    report.block_count = 0
    for _ in pairs(blocks) do report.block_count = report.block_count + 1 end

    local graph = build_graph(blocks)
    local merged = merge_linear_chains(graph)
    local recovered = recover_if_else(merged)

    -- Собираем отчёт
    report.nodes = {}
    local branch_count = 0
    local call_count = 0
    local merged_count = 0

    for _, node in pairs(recovered) do
        if node.type == 'branch' then branch_count = branch_count + 1 end
        if node.type == 'call'   then call_count   = call_count   + 1 end
        if node.type == 'merged' then merged_count = merged_count + 1 end

        if node.recovered then
            table.insert(report.nodes, {
                id = node.id,
                type = node.type,
                recovered = node.recovered,
            })
        end
    end

    report.branch_count = branch_count
    report.call_count   = call_count
    report.merged_count = merged_count
    report.graph        = recovered

    return report
end

return M
