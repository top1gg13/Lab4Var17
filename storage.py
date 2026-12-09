import json
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Lock


NOTES_FILE = Path(__file__).with_name("notes.json")
notes_lock = Lock()


class StorageError(Exception):
    pass


def _read_data():
    try:
        with NOTES_FILE.open(encoding="utf-8") as file:
            data = json.load(file)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as error:
        raise StorageError("Не удалось прочитать notes.json") from error

    if not isinstance(data, dict):
        raise StorageError("Ожидался JSON-объект с заметками")
    for notes in data.values():
        if not isinstance(notes, list) or any(
            not isinstance(note, dict)
            or "title" not in note
            or "text" not in note
            for note in notes
        ):
            raise StorageError("Некорректный формат заметок")
    return data


def _write_data(data):
    temporary_path = None
    try:
        # Заменяем основной файл только после успешной записи JSON.
        with NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=NOTES_FILE.parent,
            prefix=".notes-", suffix=".tmp", delete=False,
        ) as file:
            temporary_path = Path(file.name)
            json.dump(data, file, ensure_ascii=False, indent=2)
        temporary_path.replace(NOTES_FILE)
    except (OSError, ValueError) as error:
        raise StorageError("Не удалось сохранить notes.json") from error
    finally:
        if temporary_path is not None:
            try:
                temporary_path.unlink(missing_ok=True)
            except OSError:
                pass


def load_notes(chat_id):
    with notes_lock:
        return _read_data().get(str(chat_id), [])


def save_note(chat_id, title, text):
    with notes_lock:
        data = _read_data()
        data.setdefault(str(chat_id), []).append({"title": title, "text": text})
        _write_data(data)


def remove_note(chat_id, index):
    with notes_lock:
        data = _read_data()
        notes = data.get(str(chat_id), [])
        if not 0 <= index < len(notes):
            return False
        notes.pop(index)
        _write_data(data)
        return True


def update_note(chat_id, index, text):
    with notes_lock:
        data = _read_data()
        notes = data.get(str(chat_id), [])
        if not 0 <= index < len(notes):
            return False
        notes[index]["text"] = text
        _write_data(data)
        return True
