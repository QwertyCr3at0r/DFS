# bot.py
import discord
import aiohttp
import os

intents = discord.Intents.default()
intents.message_content = True
client = discord.Client(intents=intents)

@client.event
async def on_ready():
    print(f'Бот запущен: {client.user}')

@client.event
async def on_message(message: discord.Message):
    if message.author.bot:
        return
    if not message.content.startswith('.l'):
        return

    raw_code: bytes | None = None
    source_name = 'input.lua'

    if message.attachments:
        for att in message.attachments:
            if att.filename.endswith(('.lua', '.txt')):
                raw_code = await att.read()
                source_name = att.filename
                break

    if raw_code is None:
        url = message.content[2:].strip()
        if url.startswith('http'):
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

    await message.reply(f"✅ Файл получен: `{source_name}` ({len(raw_code)} байт)\nДвижок подключим следующим шагом.")

client.run(os.environ['DISCORD_TOKEN'])
