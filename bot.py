import discord
import aiohttp
import os
import io
import re

intents = discord.Intents.default()
intents.message_content = True
client = discord.Client(intents=intents)

KNOWN   = ["WeAreDevs Obfuscator"]
VERSION = "2.0.0"
PREFIX  = ".l"

BYPASS_CODE = """
local _orig_pcall = pcall
pcall = function(f, ...)
    local results = {_orig_pcall(f, ...)}
    return table.unpack(results)
end
"""

HOOK_CODE = """
local _dumped   = {}
local _dump_log = {}
local _orig_char = string.char
string.char = function(...)
    local result = _orig_char(...)
    if #result > 2 and not _dumped[result] then
        _dumped[result] = true
        table.insert(_dump_log, { type = "string.char", value = result })
    end
    return result
end
"""

def detect_obfuscator(src: str) -> tuple[str | None, int]:
    wd = 0
    if 'wearedevs.net'                           in src: wd += 3
    if 'local S={'                               in src: wd += 1
    if 'for y,Z in ipairs'                       in src: wd += 2
    if 'while Z do' in src and 'if Z<' in src:          wd += 2
    if 'string.char' in src and 'math.floor' in src:    wd += 1
    if wd >= 3:
        return "WeAreDevs Obfuscator", wd
    return None, 0


def run_deobf(raw_code: bytes) -> dict:
    try:
        src = raw_code.decode("utf-8", errors="replace")
        detected, confidence = detect_obfuscator(src)

        if not detected:
            return {"status": "unsupported", "obf": "unknown"}

        cleaned = src
        passes  = []

        def decode_dec(m):
            try: return chr(int(m.group(1)))
            except: return m.group(0)

        new = re.sub(r'\\(\d{1,3})', decode_dec, cleaned)
        if new != cleaned:
            passes.append("Decimal escapes decoded")
            cleaned = new

        new = re.sub(r'\b0x([0-9a-fA-F]+)\b',
                     lambda m: str(int(m.group(1), 16)), cleaned)
        if new != cleaned:
            passes.append("Hex numbers decoded")
            cleaned = new

        new = re.sub(r'if\s+false\s+then.*?end\s*\n?',
                     '', cleaned, flags=re.DOTALL)
        if new != cleaned:
            passes.append("Dead code removed")
            cleaned = new

        checks = [
            ("getrawmetatable", "Hook detection via `getrawmetatable`"),
            ("string.dump",     "Bytecode verification via `string.dump`"),
            ("debug.getinfo",   "Stack inspection via `debug.getinfo`"),
            ("debug.sethook",   "Anti-beautify via `debug.sethook`"),
            ("os.clock",        "Timing check via `os.clock`"),
            ("while true do",   "Infinite loop crash trigger"),
            ("newproxy",        "Proxy detection via `newproxy`"),
        ]
        protections = [name for pat, name in checks if pat in src]

        return {
            "status":      "ok",
            "detected":    detected,
            "confidence":  confidence,
            "cleaned":     cleaned,
            "passes":      passes,
            "protections": protections,
            "hook":        BYPASS_CODE + "\n" + HOOK_CODE,
        }

    except Exception as e:
        return {"status": "error", "msg": str(e)}


async def send_result(message: discord.Message, content: str,
                      filename: str, label: str = ""):
    if not content or not content.strip():
        return
    if label:
        await message.channel.send(label)
    if len(content) <= 1900:
        await message.channel.send(f"```lua\n{content[:1900]}\n```")
    else:
        await message.channel.send(
            file=discord.File(io.BytesIO(content.encode()), filename=filename)
        )


def score_bar(score: int) -> str:
    filled = min(score // 2, 10)
    return "█" * filled + "░" * (10 - filled)


@client.event
async def on_ready():
    await client.change_presence(
        activity=discord.Activity(
            type=discord.ActivityType.watching,
            name=f".l — decompiler v{VERSION}"
        )
    )
    print(f"[AquaDecompiler] Online — {client.user} — v{VERSION}")


@client.event
async def on_message(message: discord.Message):
    if message.author.bot:
        return
    if not message.content.startswith(PREFIX):
        return

    raw_code:    bytes | None = None
    source_name: str          = "input.lua"

    if message.attachments:
        for att in message.attachments:
            if att.filename.endswith((".lua", ".txt")):
                raw_code    = await att.read()
                source_name = att.filename
                break

    if raw_code is None:
        url = message.content[len(PREFIX):].strip()
        if url.startswith("http"):
            try:
                async with aiohttp.ClientSession() as session:
                    async with session.get(
                        url, timeout=aiohttp.ClientTimeout(total=10)
                    ) as r:
                        if r.status == 200:
                            raw_code = await r.read()
                        else:
                            await message.reply(
                                f"❌ Failed to fetch — HTTP `{r.status}`"
                            )
                            return
            except Exception as e:
                await message.reply(f"❌ Request failed: `{e}`")
                return

    if raw_code is None:
        embed = discord.Embed(title="Aqua Decompiler", color=0x4f8eff)
        embed.add_field(
            name="Usage",
            value=(
                f"`{PREFIX}` + attach a `.lua` / `.txt` file\n"
                f"`{PREFIX} <raw url>` — fetch from URL"
            ),
            inline=False
        )
        embed.add_field(
            name="Supported obfuscators",
            value="\n".join(f"• {o}" for o in KNOWN),
            inline=False
        )
        embed.set_footer(text=f"Aqua Decompiler v{VERSION}")
        await message.reply(embed=embed)
        return

    if len(raw_code) > 200_000:
        await message.reply("❌ File too large — maximum is **200 KB**.")
        return

    async with message.channel.typing():
        res = run_deobf(raw_code)

    if res["status"] == "unsupported":
        embed = discord.Embed(
            title="❌ Obfuscator not supported",
            description=(
                f"**Detected:** `{res.get('obf', 'unknown')}`\n\n"
                f"**Supported:** {', '.join(f'`{o}`' for o in KNOWN)}"
            ),
            color=0xff4560
        )
        embed.set_footer(text=f"Aqua Decompiler v{VERSION}")
        await message.reply(embed=embed)
        return

    if res["status"] == "error":
        embed = discord.Embed(
            title="⚠️ Internal Error",
            description=f"```\n{res.get('msg', 'unknown')[:1000]}\n```",
            color=0xffc64f
        )
        embed.set_footer(text=f"Aqua Decompiler v{VERSION}")
        await message.reply(embed=embed)
        return

    detected    = res.get("detected",    "unknown")
    confidence  = res.get("confidence",  0)
    passes      = res.get("passes",      [])
    protections = res.get("protections", [])
    cleaned     = res.get("cleaned",     "")
    hook        = res.get("hook",        "")
    size_kb     = len(raw_code) / 1024

    embed = discord.Embed(title="✅ Deobfuscation Complete", color=0x2dff8e)
    embed.add_field(name="🔍 Obfuscator", value=f"`{detected}`", inline=True)
    embed.add_field(
        name="📊 Confidence",
        value=f"`{score_bar(confidence)}` {confidence}",
        inline=True
    )
    embed.add_field(
        name="📁 File",
        value=f"`{source_name}` — `{size_kb:.1f} KB`",
        inline=True
    )
    if passes:
        embed.add_field(
            name="🔧 Passes applied",
            value="\n".join(f"• {p}" for p in passes),
            inline=False
        )
    if protections:
        embed.add_field(
            name="🛡️ Protections found",
            value="\n".join(f"• {p}" for p in protections),
            inline=False
        )
    embed.set_footer(text=f"Aqua Decompiler v{VERSION} • {source_name}")

    await message.reply(embed=embed)

    if cleaned:
        await send_result(
            message, cleaned,
            f"deobf_{source_name}",
            "📄 **Cleaned source:**"
        )

    if hook:
        await send_result(
            message, hook,
            "hook_exploit.lua",
            "💉 **Dynamic dump hook:**"
        )


client.run(os.environ["DISCORD_TOKEN"])
