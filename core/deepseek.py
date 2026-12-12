
import aiohttp

from config import DEEPSEEK_API_KEY, DEEPSEEK_MODEL


API_URL = "https://api.deepseek.com/chat/completions"


SYSTEM_PROMPT = (
    "You are a safe cybersecurity tutor. "
    "Teach defensive security, authorized labs, CTFs and analysis. "
    "Do not provide instructions for attacking real systems, "
    "flooding, malware, credential theft or evasion."
)


async def ask_deepseek(prompt, history=None):
    if not DEEPSEEK_API_KEY:
        return (
            "برای فعال‌کردن دستیار هوشمند، مدیر باید "
            "DEEPSEEK_API_KEY را در Environment هاست تنظیم کند."
        )

    messages = [
        {"role": "system", "content": SYSTEM_PROMPT}
    ]

    if history:
        for item in history[-6:]:
            if (
                isinstance(item, dict)
                and item.get("role") in ("user", "assistant")
                and isinstance(item.get("content"), str)
            ):
                messages.append({
                    "role": item["role"],
                    "content": item["content"][:3000]
                })

    messages.append({
        "role": "user",
        "content": str(prompt)[:3000]
    })

    payload = {
        "model": DEEPSEEK_MODEL,
        "messages": messages,
        "temperature": 0.4,
        "max_tokens": 1500
    }

    headers = {
        "Authorization": f"Bearer {DEEPSEEK_API_KEY}",
        "Content-Type": "application/json"
    }

    timeout = aiohttp.ClientTimeout(total=35)

    try:
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.post(
                API_URL,
                json=payload,
                headers=headers
            ) as response:

                if response.status != 200:
                    return (
                        f"خطای سرویس هوش مصنوعی "
                        f"({response.status}). تنظیمات API را بررسی کن."
                    )

                data = await response.json(content_type=None)

                choices = data.get("choices", [])

                if not choices:
                    return "سرویس هوش مصنوعی پاسخ معتبری برنگرداند."

                answer = choices[0].get("message", {}).get("content")

                if not isinstance(answer, str) or not answer.strip():
                    return "پاسخ هوش مصنوعی خالی بود."

                return answer[:3900]

    except aiohttp.ClientError:
        return "ارتباط شبکه با سرویس هوش مصنوعی برقرار نشد."

    except Exception:
        return "در پردازش پاسخ هوش مصنوعی خطایی رخ داد."
