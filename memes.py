import random
from io import BytesIO
from threading import Lock

import requests
import telebot

APISH_KEY = "ash_live_HFDyoZbbfVaj3586hKEJy6BfukGBPz4C"

meme_urls = None
meme_lock = Lock()


def send_meme(bot, chat_id):
    global meme_urls

    try:
        with meme_lock:
            if meme_urls is None:
                urls = []
                params = {"url": "https://www.pinterest.com/egortopmat/мемы/"}

                seen_cursors = set()
                while True:
                    response = requests.get(
                        "https://api.api.sh/pinterest/v1/board",
                        params=params,
                        headers={"x-api-key": APISH_KEY},
                        timeout=15,
                        allow_redirects=False,
                    )
                    response.raise_for_status()
                    data = response.json()

                    if not isinstance(data, dict) or not isinstance(data.get("pins", []), list):
                        raise ValueError("Некорректный ответ Pinterest API")

                    for pin in data.get("pins", []):
                        if not isinstance(pin, dict):
                            continue
                        url = pin.get("image_original") or pin.get("image") or ""
                        if (
                            isinstance(url, str)
                            and url.startswith("https://i.pinimg.com/")
                            and not pin.get("is_promoted")
                        ):
                            urls.append(url)

                    cursor = data.get("next_cursor")
                    if not cursor:
                        break
                    if not isinstance(cursor, str) or cursor in seen_cursors:
                        raise ValueError("Некорректный курсор Pinterest API")
                    seen_cursors.add(cursor)
                    params["cursor"] = cursor

                meme_urls = urls

        if not meme_urls:
            return

        media = requests.get(
            random.choice(meme_urls), timeout=10, allow_redirects=False
        )
        media.raise_for_status()
        if media.status_code != 200:
            return

        file = BytesIO(media.content)
        content_type = media.headers.get("Content-Type", "").split(";")[0]

        if content_type == "image/gif":
            file.name = "meme.gif"
            bot.send_animation(chat_id, file)
        elif content_type in ("image/jpeg", "image/png"):
            file.name = "meme.png" if content_type == "image/png" else "meme.jpg"
            bot.send_photo(chat_id, file)

    except (ValueError, requests.RequestException, telebot.apihelper.ApiException) as error:
        print(f"Не удалось отправить мем ({type(error).__name__}).")
