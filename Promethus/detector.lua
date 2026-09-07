-- detector.lua
-- Определяет обфускатор по сигнатурам, возвращает имя и уверенность

local M = {}

local signatures = {
    {
        name = "WeAreDevs Obfuscator",
        checks = {
            function(s) return s:find('wearedevs%.net') ~= nil end,
            function(s) return s:find('local S={') ~= nil and s:find('\\\\%d+') ~= nil end,
            function(s) return s:find('for y,Z in ipairs') ~= nil end,
            function(s) return s:find('while Z do') ~= nil and s:find('if Z<') ~= nil end,
            function(s) return s:find('string%.char') ~= nil and s:find('math%.floor') ~= nil end,
        },
        threshold = 3,
    },
    {
        name = "Luraph",
        checks = {
            function(s) return s:find('Luraph') ~= nil end,
            function(s) return s:find('LPH') ~= nil end,
            function(s) return s:find('local function.+%(%s*%)%s*local.+= {}') ~= nil end,
            function(s) return s:find('getfenv') ~= nil and s:find('setfenv') ~= nil end,
        },
        threshold = 2,
    },
    {
        name = "IronBrew2",
        checks = {
            function(s) return s:find('IronBrew') ~= nil end,
            function(s) return s:find('local stk') ~= nil and s:find('local pc') ~= nil end,
            function(s) return s:find('local proto') ~= nil and s:find('local upvals') ~= nil end,
            function(s) return s:find('ops%[') ~= nil and s:find('const%[') ~= nil end,
        },
        threshold = 2,
    },
    {
        name = "Prometheus",
        checks = {
            function(s) return s:find('Prometheus') ~= nil end,
            function(s) return s:find('local _ENV') ~= nil and s:find('rawget') ~= nil end,
            function(s) return s:find('string%.rep') ~= nil and s:find('string%.gsub') ~= nil end,
        },
        threshold = 2,
    },
    {
        name = "Moonsec",
        checks = {
            function(s) return s:find('Moonsec') ~= nil end,
            function(s) return s:find('local function.+%(t%)') ~= nil and s:find('bit32') ~= nil end,
            function(s) return s:find('bxor') ~= nil and s:find('band') ~= nil end,
        },
        threshold = 2,
    },
}

function M.detect(src)
    local best_name = nil
    local best_score = 0

    for _, sig in ipairs(signatures) do
        local score = 0
        for _, check in ipairs(sig.checks) do
            if check(src) then score = score + 1 end
        end
        if score >= sig.threshold and score > best_score then
            best_score = score
            best_name = sig.name
        end
    end

    return best_name, best_score
end

return M
