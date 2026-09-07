import discord
import aiohttp
import subprocess
import tempfile
import os
import io

intents = discord.Intents.default()
intents.message_content = True
client = discord.Client(intents=intents)

SUPPORTED = ["WeAreDevs Obfuscator"]
KNOWN     = ["WeAreDevs Obfuscator", "Luraph", "IronBrew2", "Prometheus", "Moonsec"]

def run_deobf(raw_code: bytes) -> dict:
    with tempfile.NamedTemporaryFile(suffix=".lua", delete=False) as f:
        f.write(raw_code)
        tmp = f.name

    try:
        result = subprocess.run(
            ["lua", "deobf/init.lua", tmp],
            capture_output=True,
            timeout=30,
            cwd=os.path.dirname(os.path.abspath(__file__)),
        )
        out  = result.stdout.decode("utf-8", errors="replace")
        err  = result.stderr.decode("utf-8", errors="replace")
        full = out if out else err

        # Парсим вывод
        if "[unsupported]" in full:
            obf_line = ""
            for line in full.splitlines():
                if "Обфускатор:" in line:
                    obf_line = line.split("Обфускатор:")[1].strip()
            return {"status": "unsupported", "obf": obf_line or "неизвестен"}

        detected = None
        for line in full.splitlines():
            if "[detected]" in line:
                detected = line.split("[detected]")[1].strip().split("(")[0].strip()

        # Вытаскиваем секции
        sections = {}
        current_section = None
        current_lines   = []

        for line in full.splitlines():
            if line.startswith("=== ") and line.endswith(" ==="):
                if current_section:
                    sections[current_section] = "\n".join(current_lines).strip()
                current_section = line.strip("= ")
                current_lines   = []
            elif line == "[result]":
                pass
            elif current_section:
                current_lines.append(line)

        if current_section:
            sections[current_section] = "\n".join(current_lines).strip()

        # Слой 5 — список защит
        protections = []
        for line in full.splitlines():
            if line.strip().startswith("- "):
                protections.append(line.strip()[2:])

        # Слой 3 — статистика CFG
        cfg_stats = ""
        for line in full.splitlines():
            if "[layer3]" in line and "Блоков:" in line:
                cfg_stats = line.replace("[layer3]", "").strip()

        return {
            "status":      "ok",
            "detected":    detected,
            "sections":    sections,
            "protections": protections,
            "cfg_stats":   cfg_stats,
            "raw":         full,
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
            file=discord.File(
                io.BytesIO(content.encode()),
                filename=filename,
            )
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

    # Файл
    if message.attachments:
        for att in message.attachments:
            if att.filename.endswith((".lua", ".txt")):
                raw_code    = await att.read()
                source_name = att.filename
                break

    # Raw ссылка
    if raw_code is None:
        url = message.content[2:].strip()
        if url.startswith("http"):
            async with aiohttp.ClientSession() as session:
                async with session.get(
                    url, timeout=aiohttp.ClientTimeout(total=10)
                ) as r:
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

    # Не поддерживается
    if res["status"] == "unsupported":
        obf = res.get("obf", "неизвестен")
        await message.reply(
            f"❌ **Не поддерживается**, просим подождать.\n"
            f"Обфускатор: `{obf}`\n"
            f"Поддерживаемые: {', '.join(KNOWN)}"
        )
        return

    if res["status"] == "timeout":
        await message.reply("⏱️ Анализ завис — больше 30 секунд.")
        return

    # Заголовок
    detected = res.get("detected", "неизвестен")
    header   = f"✅ **{detected}** задетектирован\n"

    if res.get("cfg_stats"):
        header += f"📊 CFG: {res['cfg_stats']}\n"

    if res.get("protections"):
        header += f"🛡️ Защиты: {', '.join(res['protections'])}\n"

    await message.reply(header)

    sections = res.get("sections", {})

    # Секция 1: очищенный код
    cleaned = sections.get("ОЧИЩЕННЫЙ КОД (DCE)", "")
    if cleaned:
        await send_file(message, cleaned, "deobf_" + source_name, "📄 Очищенный код (DCE):")

    # Секция 2: хук для среды эксплойта
    hook = sections.get(
        "ХУК ДЛЯ ДИНАМИЧЕСКОГО ДАМПА (вставить в среду эксплойта)", ""
    )
    if hook:
        await send_file(message, hook, "hook_exploit.lua", "💉 Хук для среды эксплойта:")


client.run(os.environ["DISCORD_TOKEN"])
