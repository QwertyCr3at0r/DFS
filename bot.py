import discord
import aiohttp
import subprocess
import tempfile
import os
import io

intents = discord.Intents.default()
intents.message_content = True
client = discord.Client(intents=intents)

KNOWN = ["WeAreDevs Obfuscator", "Luraph", "IronBrew2", "Prometheus", "Moonsec"]

ROUTER = {
    "WeAreDevs Obfuscator": "Promethus/init.lua",
    "Luraph":               "Promethus/init.lua",
    "IronBrew2":            "Promethus/init.lua",
    "Prometheus":           "Promethus/init.lua",
    "Moonsec":              "Promethus/init.lua",
}

def run_deobf(raw_code: bytes) -> dict:
    with tempfile.NamedTemporaryFile(suffix=".lua", delete=False) as f:
        f.write(raw_code)
        tmp = f.name

    try:
        result = subprocess.run(
            ["lua5.4", "Promethus/init.lua", tmp],
            capture_output=True,
            timeout=30,
            cwd=os.path.dirname(os.path.abspath(__file__)),
        )
        out  = result.stdout.decode("utf-8", errors="replace")
        err  = result.stderr.decode("utf-8", errors="replace")
        full = out if out else err

        if "[unsupported]" in full:
            obf = ""
            for line in full.splitlines():
                if "Обфускатор:" in line:
                    obf = line.split("Обфускатор:")[1].strip()
            return {"status": "unsupported", "obf": obf or "неизвестен"}

        detected = None
        for line in full.splitlines():
            if "[detected]" in line:
                detected = line.split("[detected]")[1].strip().split("(")[0].strip()

        sections = {}
        current  = None
        lines    = []
        for line in full.splitlines():
            if line.startswith("=== ") and line.endswith(" ==="):
                if current:
                    sections[current] = "\n".join(lines).strip()
                current = line.strip("= ")
                lines   = []
            elif line != "[result]" and current:
                lines.append(line)
        if current:
            sections[current] = "\n".join(lines).strip()

        protections = [l.strip()[2:] for l in full.splitlines() if l.strip().startswith("- ")]
        cfg_stats   = next((l.replace("[layer3]","").strip() for l in full.splitlines() if "[layer3]" in l and "Блоков:" in l), "")

        return {
            "status":      "ok",
            "detected":    detected,
            "sections":    sections,
            "protections": protections,
            "cfg_stats":   cfg_stats,
        }

    except subprocess.TimeoutExpired:
        return {"status": "timeout"}
    finally:
        os.unlink(tmp)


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

    if res["status"] == "timeout":
        await message.reply("⏱️ Анализ завис — больше 30 секунд.")
        return

    detected = res.get("detected", "неизвестен")
    header   = f"✅ **{detected}** задетектирован\n"
    if res.get("cfg_stats"):
        header += f"📊 CFG: {res['cfg_stats']}\n"
    if res.get("protections"):
        header += f"🛡️ Защиты: {', '.join(res['protections'])}\n"

    await message.reply(header)

    sections = res.get("sections", {})

    cleaned = sections.get("ОЧИЩЕННЫЙ КОД (DCE)", "")
    if cleaned:
        await send_file(message, cleaned, "deobf_" + source_name, "📄 Очищенный код (DCE):")

    hook = sections.get("ХУК ДЛЯ ДИНАМИЧЕСКОГО ДАМПА (вставить в среду эксплойта)", "")
    if hook:
        await send_file(message, hook, "hook_exploit.lua", "💉 Хук для среды эксплойта:")


client.run(os.environ["DISCORD_TOKEN"])
