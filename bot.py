import discord
import aiohttp
import os
import io
from lupa import LuaRuntime

intents = discord.Intents.default()
intents.message_content = True
client = discord.Client(intents=intents)

KNOWN = ["WeAreDevs Obfuscator", "Luraph", "IronBrew2", "Prometheus", "Moonsec"]

def run_deobf(raw_code: bytes) -> dict:
    try:
        src = raw_code.decode("utf-8", errors="replace")
        lua = LuaRuntime(unpack_returned_tuples=True)

        base = os.path.dirname(os.path.abspath(__file__))
        lua.execute(f'package.path = "{base}/Promethus/?.lua;" .. package.path')

        lua.globals()._src = src

        # Детектор
        lua.execute("local d = require('detector'); _detected, _confidence = d.detect(_src)")
        detected   = lua.globals()._detected
        confidence = lua.globals()._confidence

        if not detected:
            return {"status": "unsupported", "obf": "неизвестен"}

        # DCE
        lua.execute("local dce = require('layer2_dce'); _cleaned, _passes = dce.clean(_src)")
        cleaned = lua.globals()._cleaned or src

        passes_list = []
        passes = lua.globals()._passes
        if passes:
            for i in range(1, 20):
                try:
                    v = passes[i]
                    if v: passes_list.append(str(v))
                except: break

        # Защиты
        protections = []
        checks = [
            ("getrawmetatable", "Hook detection"),
            ("string.dump",     "Bytecode verification"),
            ("debug.getinfo",   "Stack inspection"),
            ("os.clock",        "Timing check"),
            ("while true do",   "Infinite loop trap"),
            ("newproxy",        "Proxy detection"),
        ]
        for pattern, name in checks:
            if pattern in src:
                protections.append(name)

        # Динамический дамп — запускаем скрипт в sandbox с хуками
        dump_log = []
        try:
            lua_sandbox = LuaRuntime(unpack_returned_tuples=True)

            # Устанавливаем хуки перед исполнением
            lua_sandbox.execute("""
                _dump_log = {}
                _dumped   = {}

                local _orig_char = string.char
                string.char = function(...)
                    local result = _orig_char(...)
                    if #result > 2 and not _dumped[result] then
                        local readable = true
                        local args = {...}
                        for _, b in ipairs(args) do
                            if b < 32 and b ~= 9 and b ~= 10 then
                                readable = false; break
                            end
                        end
                        if readable then
                            _dumped[result] = true
                            table.insert(_dump_log, result)
                        end
                    end
                    return result
                end

                local _orig_concat = table.concat
                table.concat = function(t, sep, ...)
                    local result = _orig_concat(t, sep, ...)
                    if type(result) == "string" and #result > 3 and not _dumped[result] then
                        local readable = true
                        for i = 1, #result do
                            local b = result:byte(i)
                            if b < 32 and b ~= 9 and b ~= 10 then
                                readable = false; break
                            end
                        end
                        if readable then
                            _dumped[result] = true
                            table.insert(_dump_log, result)
                        end
                    end
                    return result
                end

                -- Блокируем опасные функции
                os.execute  = function() end
                io.open     = function() end
                io.write    = function() end
                print       = function() end
                require     = function() end
                loadfile    = function() end
                dofile      = function() end
            """)

            # Запускаем обфусцированный скрипт
            try:
                lua_sandbox.execute(src)
            except Exception:
                pass  # скрипт может крашнуться — нам важны перехваченные строки

            # Собираем дамп
            log = lua_sandbox.globals()._dump_log
            if log:
                for i in range(1, 10000):
                    try:
                        v = log[i]
                        if v:
                            s = str(v).strip()
                            if s and len(s) > 2:
                                dump_log.append(s)
                    except:
                        break

        except Exception as e:
            dump_log = [f"[sandbox error] {str(e)}"]

        return {
            "status":      "ok",
            "detected":    str(detected),
            "cleaned":     cleaned,
            "passes":      passes_list,
            "protections": protections,
            "dump":        dump_log,
        }

    except Exception as e:
        return {"status": "error", "msg": str(e)}


async def send_file(message, content: str, filename: str, label: str = ""):
    if not content or not content.strip():
        return
    if label:
        await message.channel.send(f"**{label}**")
    if len(content) <= 1900:
        await message.channel.send(f"```lua\n{content[:1900]}\n```")
    else:
        await message.channel.send(
            file=discord.File(io.BytesIO(content.encode()), filename=filename)
        )


@client.event
async def on_ready():
    print(f"Бот запущен: {client.user}")


@client.event
async def on_message(message: discord.Message):
    if message.author.bot:
        return
    if not message.content.startswith(".l"):
        return

    raw_code: bytes | None = None
    source_name = "input.lua"

    if message.attachments:
        for att in message.attachments:
            if att.filename.endswith((".lua", ".txt")):
                raw_code    = await att.read()
                source_name = att.filename
                break

    if raw_code is None:
        url = message.content[2:].strip()
        if url.startswith("http"):
            async with aiohttp.ClientSession() as session:
                async with session.get(url, timeout=aiohttp.ClientTimeout(total=10)) as r:
                    if r.status == 200:
                        raw_code = await r.read()
                    else:
                        await message.reply(f"Ошибка: HTTP {r.status}")
                        return

    if raw_code is None:
        await message.reply("Кинь `.lua` файл или raw ссылку после `.l`")
        return

    if len(raw_code) > 200_000:
        await message.reply("Файл больше 200kb — слишком большой.")
        return

    async with message.channel.typing():
        res = run_deobf(raw_code)

    if res["status"] == "unsupported":
        await message.reply(
            f"❌ **Не поддерживается**, просим подождать.\n"
            f"Обфускатор: `{res.get('obf', 'неизвестен')}`\n"
            f"Поддерживаемые: {', '.join(KNOWN)}"
        )
        return

    if res["status"] == "error":
        await message.reply(f"⚠️ Ошибка:\n```\n{res.get('msg', 'неизвестно')[:1500]}\n```")
        return

    detected = res.get("detected", "неизвестен")
    header   = f"✅ **{detected}** задетектирован\n"
    if res.get("passes"):
        header += f"🔧 DCE: {', '.join(res['passes'])}\n"
    if res.get("protections"):
        header += f"🛡️ Защиты: {', '.join(res['protections'])}\n"

    dump = res.get("dump", [])
    if dump:
        header += f"🎯 Перехвачено строк: {len(dump)}\n"

    await message.reply(header)

    # Дамп строк
    if dump:
        dump_text = "\n".join(f"[{i+1}] {s}" for i, s in enumerate(dump))
        await send_file(message, dump_text, "dump_" + source_name, "🔑 Дамп перехваченных строк:")

    # Очищенный код
    cleaned = res.get("cleaned", "")
    if cleaned:
        await send_file(message, cleaned, "deobf_" + source_name, "📄 Очищенный код (DCE):")


client.run(os.environ["DISCORD_TOKEN"])
