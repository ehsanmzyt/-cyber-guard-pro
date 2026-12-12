import aiohttp
from config import DEEPSEEK_API_KEY, DEEPSEEK_MODEL

async def ask_deepseek(prompt, history=None):
    if not DEEPSEEK_API_KEY:
        return "برای فعال‌کردن دستیار هوشمند، مدیر باید DEEPSEEK_API_KEY را در Environment هاست تنظیم کند."
    messages = [{"role": "system", "content":
        "You are a safe cybersecurity tutor. Teach defensive security, authorized labs, CTFs and analysis. "
        "Do not provide instructions for attacking real systems, flooding, malware, credential theft or evasion."}]
    if history:
        messages.extend(history[-6:])
    messages.append({"role": "user", "content": prompt})
    payload = {"model": DEEPSEEK_MODEL, "messages": messages, "temperature": 0.4}
    headers = {"Authorization": f"Bearer {DEEPSEEK_API_KEY}", "Content-Type": "application/json"}
    timeout = aiohttp.ClientTimeout(total=35)
    try:
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.post("https://api.deepseek.com/chat/completions",
                                    json=payload, headers=headers) as resp:
                data = await resp.json(content_type=None)
                if resp.status != 200:
                    return f"خطای سرویس هوش مصنوعی ({resp.status}). تنظیمات کلید و دسترسی را بررسی کن."
                return data["choices"][0]["message"]["content"][:3900]
    except Exception:
        return "ارتباط با سرویس هوش مصنوعی برقرار نشد. کمی بعد دوباره امتحان کن."
