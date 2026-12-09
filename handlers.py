from functools import wraps

from telebot import types, util

from memes import send_meme
from storage import StorageError, load_notes, remove_note, save_note, update_note


def note_index(text):
    number = (text or "").strip()
    if not number.isdecimal():
        return None
    try:
        value = int(number)
    except ValueError:
        return None
    return value - 1 if value > 0 else None


def register_handlers(bot):
    def handle_storage_errors(handler):
        @wraps(handler)
        def wrapped(message, *args):
            try:
                return handler(message, *args)
            except StorageError:
                bot.send_message(
                    message.chat.id,
                    "Не удалось прочитать или сохранить заметки. Проверьте файл notes.json.",
                    reply_markup=menu,
                )
        return wrapped

    menu = types.ReplyKeyboardMarkup(row_width=2, resize_keyboard=True)
    menu.row("Добавить", "Посмотреть")
    menu.row("Изменить", "Удалить")

    @bot.message_handler(commands=["start"])
    def start(message):
        text = "Добро пожаловать в бот для заметок! Выберите действие:"
        bot.send_message(message.chat.id, text, reply_markup=menu)

    @bot.message_handler(commands=["help"])
    def help(message):
        help_text = (
            "Как пользоваться ботом:\n\n"
            "Добавить — отправь заголовок, затем текст заметки.\n"
            "Посмотреть — показывает список заметок.\n"
            "Изменить — отправь номер заметки, затем новый текст.\n"
            "Удалить — отправь номер заметки для удаления.\n"
            "/start — открыть меню.\n"
            "/help — показать справку."
        )
        bot.send_message(message.chat.id, help_text, reply_markup=menu)

    @bot.message_handler(content_types=["text"])
    @handle_storage_errors
    def handle_text(message):
        chat_id = message.chat.id
        text = message.text.strip()

        if text == "Отмена":
            bot.send_message(chat_id, "Выбери действие: ", reply_markup=menu)
            return

        if text == "Посмотреть":
            notes = load_notes(chat_id)
            if not notes:
                bot.send_message(chat_id, "У Вас нет заметок.", reply_markup=menu)
                return
            answer = "\n\n".join(
                f"{i + 1}. {note['title']}\n{note['text']}" for i, note in enumerate(notes)
            )
            for part in util.smart_split(answer, chars_per_string=2000):
                bot.send_message(chat_id, part, reply_markup=menu)
            send_meme(bot, chat_id)

        if text == "Добавить":
            prompt = bot.send_message(chat_id, "Введите заголовок заметки:")
            bot.register_next_step_handler(prompt, read_note_title)
            return

        if text == "Удалить":
            if not load_notes(chat_id):
                bot.send_message(chat_id, "У Вас нет заметок.", reply_markup=menu)
                return
            prompt = bot.send_message(chat_id, "Введите номер заметки для удаления:")
            bot.register_next_step_handler(prompt, delete_note)
            return

        if text == "Изменить":
            prompt = bot.send_message(chat_id, "Введите номер заметки для изменения:")
            bot.register_next_step_handler(prompt, read_edit_number)
            return


    def read_note_title(message):
        chat_id = message.chat.id

        if message.content_type != "text":
            prompt = bot.send_message(chat_id, "Отправьте заголовок текстом.")
            bot.register_next_step_handler(prompt, read_note_title)
            return

        title = message.text
        prompt = bot.send_message(chat_id, "Введите текст заметки:")
        bot.register_next_step_handler(prompt, read_note_text, title)

    @handle_storage_errors
    def read_note_text(message, title):
        chat_id = message.chat.id

        if message.content_type != "text":
            prompt = bot.send_message(chat_id, "Отправьте заметку текстом.")
            bot.register_next_step_handler(prompt, read_note_text, title)
            return

        save_note(chat_id, title, message.text)
        bot.send_message(chat_id, "Заметка сохранена.", reply_markup=menu)
        send_meme(bot, chat_id)


    @handle_storage_errors
    def delete_note(message):
        chat_id = message.chat.id
        number = note_index(message.text)
        if number is None or not remove_note(chat_id, number):
            bot.send_message(chat_id, "Некорректный номер заметки.", reply_markup=menu)
            return

        bot.send_message(chat_id, "Заметка удалена.")
        send_meme(bot, chat_id)

    @handle_storage_errors
    def read_edit_number(message):
        chat_id = message.chat.id
        index = note_index(message.text)
        notes = load_notes(chat_id)
        if index is None or index >= len(notes):
            bot.send_message(chat_id, "Заметки с таким номером нет.", reply_markup=menu)
            return
        prompt = bot.send_message(chat_id, "Введите новый текст заметки:")
        bot.register_next_step_handler(prompt, edit_note, index)

    @handle_storage_errors
    def edit_note(message, index):
        chat_id = message.chat.id

        if message.content_type != "text":
            prompt = bot.send_message(chat_id, "Отправьте новый текст заметки.")
            bot.register_next_step_handler(prompt, edit_note, index)
            return

        if not update_note(chat_id, index, message.text):
            bot.send_message(chat_id, "Заметки с таким номером нет.", reply_markup=menu)
            return

        bot.send_message(chat_id, "Заметка изменена.", reply_markup=menu)
        send_meme(bot, chat_id)
