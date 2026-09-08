import discord
import aiohttp
import os
import io
from lupa import LuaRuntime

intents = discord.Intents.default()
intents.message_content = True
client = discord.Client(intents=intents)

KNOWN = ["WeAreDevs Obfuscator", "Luraph", "IronBrew2", "Prometheus", "Moonsec"]

HOOK_CODE = """
local _dumped = {}
local _dump_log = {}
local _orig_char = string.char
string.char = function(...)
    local result = _orig_char(...)
    if #result > 2 and not _dumped[result] then
        _dumped[result] = true
        table.insert(_dump_log, {type="string.char", value=result})
    end
    return result
end
print("[layer4] Хуки установлены.")
"""

BYPASS_CODE = """
local _orig_pcall = pcall
pcall = function(f, ...)
    local results = {_orig_pcall(f, ...)}
    return table.unpack(results)
end
print("[layer5] Байпасы установлены.")
"""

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
        cleaned  = lua.globals()._cleaned
        passes   = lua.globals()._passes

        passes_list = []
        if passes:
            for i in range(1, 20):
                try:
                    v = passes[i]
                    if v: passes_list.append(str(v))
                except: break

        # Защиты — статический анализ через Python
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

        return {
            "status":      "ok",
            "detected":    str(detected),
            "confidence":  confidence,
            "cleaned":     cleaned or src,
            "passes":      passes_list,
            "protections": protections,
            "hook":        BYPASS_CODE + "\n" + HOOK_CODE,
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

    await message.reply(header)

    cleaned = res.get("cleaned", "")
    if cleaned:
        await send_file(message, cleaned, "deobf_" + source_name, "📄 Очищенный код (DCE):")

    hook = res.get("hook", "")
    if hook:
        await send_file(message, hook, "hook_exploit.lua", "💉 Хук для среды эксплойта:")


client.run(os.environ["DISCORD_TOKEN"])
