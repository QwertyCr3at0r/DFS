import discord
import aiohttp
import os
import io
import re

intents = discord.Intents.default()
intents.message_content = True
client = discord.Client(intents=intents)

KNOWN    = ["WeAreDevs Obfuscator", "Luraph", "IronBrew2", "Prometheus", "Moonsec"]
VERSION  = "2.0.0"
PREFIX   = ".l"

# ─── HOOK PAYLOADS ────────────────────────────────────────────────────────────

BYPASS_CODE = """
local _orig_pcall = pcall
pcall = function(f, ...)
    local results = {_orig_pcall(f, ...)}
    return table.unpack(results)
end
"""

HOOK_CODE = """
local _dumped  = {}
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

# ─── DETECTOR ─────────────────────────────────────────────────────────────────

def detect_obfuscator(src: str) -> tuple[str | None, int]:
    scores = {}

    wd = 0
    if 'wearedevs.net'                      in src: wd += 3
    if 'local S={'                           in src: wd += 1
    if 'for y,Z in ipairs'                  in src: wd += 2
    if 'while Z do' in src and 'if Z<' in src: wd += 2
    if 'string.char' in src and 'math.floor' in src: wd += 1
    if wd >= 3: scores["WeAreDevs Obfuscator"] = wd

    pr = 0
    if 'DECRYPT'                            in src: pr += 3
    if 'STRINGS' in src and 'setmetatable' in src: pr += 2
    if 'realStrings'                        in src: pr += 3
    if 'state_45'                           in src: pr += 3
    if 'state_8'                            in src: pr += 2
    if 'prev_values'                        in src: pr += 2
    if 'get_next_pseudo_random_byte'        in src: pr += 3
    if 'param_mul'                          in src: pr += 2
    if 'charmap' in src and 'DECRYPT' in src: pr += 2
    if 'POS_REGISTER' in src or '__start_block' in src: pr += 2
    if 'upvaluesTable' in src or 'allocUpval' in src: pr += 2
    if pr >= 5: scores["Prometheus"] = pr

    lp = 0
    if 'Luraph'                             in src: lp += 3
    if 'LPH'                               in src: lp += 2
    if 'getfenv' in src and 'setfenv' in src: lp += 2
    if lp >= 3: scores["Luraph"] = lp

    ib = 0
    if 'IronBrew'                          in src: ib += 3
    if 'local stk' in src and 'local pc' in src: ib += 2
    if 'ops[' in src and 'const[' in src:  ib += 2
    if ib >= 3: scores["IronBrew2"] = ib

    ms = 0
    if 'Moonsec'                           in src: ms += 3
    if 'bxor' in src and 'band' in src:    ms += 2
    if ms >= 3: scores["Moonsec"] = ms

    if not scores:
        return None, 0

    best = max(scores, key=lambda k: scores[k])
    return best, scores[best]

# ─── DEOBFUSCATOR ─────────────────────────────────────────────────────────────

def run_deobf(raw_code: bytes) -> dict:
    try:
        src      = raw_code.decode("utf-8", errors="replace")
        detected, confidence = detect_obfuscator(src)

        if not detected:
            return {"status": "unsupported", "obf": "unknown"}

        cleaned = src
        passes  = []

        if detected == "Prometheus":
            new = re.sub(
                r'^do\s+local valid\s*=\s*[\'"][^\'"]+[\'"]\s*;.*?end\s*',
                '', cleaned, flags=re.DOTALL
            )
            if new != cleaned:
                passes.append("AntiTamper block removed")
                cleaned = new

            new = re.sub(
                r'local sethook\s*=\s*debug.*?sethook\(\)\s*',
                '', cleaned, flags=re.DOTALL
            )
            if new != cleaned:
                passes.append("Anti-beautify hook removed")
                cleaned = new

            def simplify(m):
                try:
                    a, op, b = int(m.group(1)), m.group(2), int(m.group(3))
                    return str(a + b if op == '+' else a - b)
                except:
                    return m.group(0)
            new = re.sub(r'(-?\d+)([+-])(-?\d+)', simplify, cleaned)
            if new != cleaned:
                passes.append("Math expressions simplified")
                cleaned = new

            new = re.sub(r'if\s+false\s+then.*?end\s*\n?', '', cleaned, flags=re.DOTALL)
            new = re.sub(r'do\s*end\s*\n?', '', new)
            new = re.sub(r'\n{3,}', '\n\n', new)
            if new != cleaned:
                passes.append("Dead code removed")
                cleaned = new

        elif detected == "WeAreDevs Obfuscator":
            def decode_dec(m):
                try: return chr(int(m.group(1)))
                except: return m.group(0)
            new = re.sub(r'\\(\d{1,3})', decode_dec, cleaned)
            if new != cleaned:
                passes.append("Decimal escapes decoded")
                cleaned = new

            new = re.sub(
                r'\b0x([0-9a-fA-F]+)\b',
                lambda m: str(int(m.group(1), 16)), cleaned
            )
            if new != cleaned:
                passes.append("Hex numbers decoded")
                cleaned = new

            new = re.sub(r'if\s+false\s+then.*?end\s*\n?', '', cleaned, flags=re.DOTALL)
            if new != cleaned:
                passes.append("Dead code removed")
                cleaned = new

        checks = [
            ("getrawmetatable",          "Hook detection via `getrawmetatable`"),
            ("string.dump",              "Bytecode verification via `string.dump`"),
            ("debug.getinfo",            "Stack inspection via `debug.getinfo`"),
            ("debug.sethook",            "Anti-beautify via `debug.sethook`"),
            ("os.clock",                 "Timing check via `os.clock`"),
            ("while true do",            "Infinite loop crash trigger"),
            ("newproxy",                 "Proxy object detection via `newproxy`"),
            ("DECRYPT",                  "String encryption (Prometheus `EncryptStrings`)"),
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

# ─── HELPERS ──────────────────────────────────────────────────────────────────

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

# ─── EVENTS ───────────────────────────────────────────────────────────────────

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
