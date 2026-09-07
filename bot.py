# bot.py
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

# ─────────────────────────────────────────────
#  Пайплайн
# ─────────────────────────────────────────────

def run_deobf(raw_code: bytes) -> dict:
    with tempfile.NamedTemporaryFile(suffix=".lua", delete=False) as f:
        f.write(raw_code)
        tmp = f.name

    try:
        result = subprocess.run(
            ["lua", "Promethus/init.lua", tmp],
            capture_output=True,
            timeout=30,
            cwd=os.path.dirname(os.path.abspath(__file__)),
        )
        out  = result.stdout.decode("utf-8", errors="replace")
        err  = result.stderr.decode("utf-8", errors="replace")
        full = (out or err).strip()

        if not full:
            return {"status": "error", "detail": "Lua не вернул вывод. Проверь путь Promethus/init.lua"}

        if result.returncode != 0 and not out.strip():
            return {"status": "error", "detail": err[:500] or "неизвестная ошибка Lua"}

        if "[unsupported]" in full:
            obf = ""
            for line in full.splitlines():
                if "Обфускатор:" in line:
                    obf = line.split("Обфускатор:", 1)[1].strip()
            return {"status": "unsupported", "obf": obf or "неизвестен"}

        detected = None
        for line in full.splitlines():
            if "[detected]" in line:
                detected = line.split("[detected]", 1)[1].strip().split("(")[0].strip()

        sections: dict[str, str] = {}
        cur_sec, cur_lines = None, []
        for line in full.splitlines():
            if line.startswith("=== ") and line.endswith(" ==="):
                if cur_sec:
                    sections[cur_sec] = "\n".join(cur_lines).strip()
                cur_sec, cur_lines = line.strip("= "), []
            elif cur_sec:
                cur_lines.append(line)
        if cur_sec:
            sections[cur_sec] = "\n".join(cur_lines).strip()

        protections = [
            l.strip()[2:]
            for l in full.splitlines()
            if l.strip().startswith("- ")
        ]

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
        }

    except subprocess.TimeoutExpired:
        return {"status": "timeout"}
    finally:
        os.unlink(tmp)


# ─────────────────────────────────────────────
#  Хелперы
# ─────────────────────────────────────────────

async def send_as_file(channel, content: str, filename: str):
    await channel.send(
        file=discord.File(
            io.BytesIO(content.encode("utf-8")),
            filename=filename,
        )
    )


# ─────────────────────────────────────────────
#  Embed builders
# ─────────────────────────────────────────────

def embed_result(res: dict, source_name: str, file_size: int) -> discord.Embed:
    detected    = res.get("detected") or "неизвестен"
    cfg_stats   = res.get("cfg_stats", "")
    protections = res.get("protections", [])

    embed = discord.Embed(title="🔍 Анализ завершён", color=0x5865F2)

    embed.add_field(name="Обфускатор", value=f"`{detected}`", inline=True)
    embed.add_field(name="Файл", value=f"`{source_name}` · {file_size:,} байт", inline=True)

    if cfg_stats:
        embed.add_field(name="CFG", value=f"```{cfg_stats}```", inline=False)

    if protections:
        embed.add_field(
            name="🛡️ Защиты",
            value="\n".join(f"• {p}" for p in protections),
            inline=False,
        )
    else:
        embed.add_field(name="🛡️ Защиты", value="не обнаружены", inline=False)

    parts = []
    sections = res.get("sections", {})
    if sections.get("ОЧИЩЕННЫЙ КОД (DCE)"):
        parts.append("📄 очищенный код")
    if sections.get("ХУК ДЛЯ ДИНАМИЧЕСКОГО ДАМПА (вставить в среду эксплойта)"):
        parts.append("💉 хук для эксплойта")
    if parts:
        embed.add_field(name="Файлы ниже", value=" · ".join(parts), inline=False)

    embed.set_footer(text="Promethus Deobfuscator")
    return embed


def embed_error(title: str, description: str, color: int = 0xED4245) -> discord.Embed:
    return discord.Embed(title=title, description=description, color=color)


# ─────────────────────────────────────────────
#  События
# ─────────────────────────────────────────────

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
                async with session.get(
                    url, timeout=aiohttp.ClientTimeout(total=10)
                ) as r:
                    if r.status == 200:
                        raw_code = await r.read()
                    else:
                        await message.reply(
                            embed=embed_error("❌ Ошибка загрузки", f"HTTP {r.status}")
                        )
                        return

    if raw_code is None:
        await message.reply(
            embed=embed_error(
                "❓ Нет данных",
                "Кинь `.lua` файл или raw ссылку после `.l`",
                color=0xFEE75C,
            )
        )
        return

    if len(raw_code) > 200_000:
        await message.reply(embed=embed_error("❌ Файл слишком большой", "Максимум 200 КБ."))
        return

    try:
        async with message.channel.typing():
            res = run_deobf(raw_code)
    except Exception as e:
        await message.reply(embed=embed_error("💥 Ошибка пайплайна", f"```{e}```"))
        return

    if res["status"] == "unsupported":
        obf = res.get("obf", "неизвестен")
        known_list = "\n".join(f"• {x}" for x in KNOWN)
        await message.reply(
            embed=embed_error(
                "⏳ Не поддерживается",
                f"Детектировано: `{obf}`\n\n**Поддерживаются:**\n{known_list}",
                color=0xFEE75C,
            )
        )
        return

    if res["status"] == "timeout":
        await message.reply(embed=embed_error("⏱️ Таймаут", "Анализ завис — больше 30 секунд."))
        return

    if res["status"] == "error":
        await message.reply(embed=embed_error("💥 Ошибка Lua", f"```{res.get('detail', '')}```"))
        return

    try:
        await message.reply(embed=embed_result(res, source_name, len(raw_code)))
    except Exception as e:
        await message.reply(embed=embed_error("💥 Ошибка embed", f"```{e}```"))
        return

    sections = res.get("sections", {})

    cleaned = sections.get("ОЧИЩЕННЫЙ КОД (DCE)", "")
    if cleaned:
        await send_as_file(message.channel, cleaned, f"deobf_{source_name}")

    hook = sections.get("ХУК ДЛЯ ДИНАМИЧЕСКОГО ДАМПА (вставить в среду эксплойта)", "")
    if hook:
        await send_as_file(message.channel, hook, "hook_exploit.lua")


client.run(os.environ["DISCORD_TOKEN"])
