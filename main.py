import sys

import requests
import telebot

from handlers import register_handlers


BOT_TOKEN = "9120066439:AAFXUjV5Fba87C1iMMnYb8HAodVNzitPBlU"


def main():
    try:
        bot = telebot.TeleBot(BOT_TOKEN)
    except ValueError:
        print("Некорректный формат BOT_TOKEN.", file=sys.stderr)
        return 1

    register_handlers(bot)
    print("Бот запущен.")
    try:
        bot.polling(non_stop=False)
    except KeyboardInterrupt:
        pass
    except (requests.RequestException, telebot.apihelper.ApiException):
        print("Ошибка подключения к Telegram. Проверьте токен и сеть.", file=sys.stderr)
        return 1
    finally:
        print("Бот остановлен.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
