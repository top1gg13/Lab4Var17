import argparse
import hashlib
import io
import json
import logging
import time
from datetime import UTC, datetime
from pathlib import Path
from urllib.error import URLError
from urllib.request import Request, urlopen
from zipfile import BadZipFile, ZipFile

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
ARCHIVE_NAME = "student-performance.zip"
SOURCE_PAGE = "https://archive.ics.uci.edu/dataset/320/student-performance"
SOURCE_URL = (
    "https://archive.ics.uci.edu/static/public/320/student-performance.zip"
)
MEMBERS = ("student-mat.csv", "student-por.csv", "student.txt")


def fetch(url):
    for attempt in range(3):
        try:
            request = Request(
                url, headers={"User-Agent": "StudentPerformanceLab/1.0"}
            )
            with urlopen(request, timeout=60) as response:
                return response.read()
        except (URLError, TimeoutError, OSError) as error:
            if attempt == 2:
                raise RuntimeError(
                    f"Не удалось загрузить Student Performance: {error}"
                ) from error
            logging.warning("Повторная попытка загрузки %s", attempt + 2)
            time.sleep(2)
    raise RuntimeError("Данные недоступны")


def unpack(payload):
    with ZipFile(io.BytesIO(payload)) as archive:
        names = {Path(name).name: name for name in archive.namelist()}
        if all(name in names for name in MEMBERS):
            return {name: archive.read(names[name]) for name in MEMBERS}
        if "student.zip" in names:
            return unpack(archive.read(names["student.zip"]))
    raise ValueError(
        "Архив не содержит обязательные файлы Student Performance"
    )


def save_snapshot(payload):
    files = unpack(payload)
    if any(not value for value in files.values()):
        raise ValueError("Источник содержит пустой файл")
    RAW.mkdir(parents=True, exist_ok=True)
    files = {ARCHIVE_NAME: payload, **files}
    for name, value in files.items():
        (RAW / name).write_bytes(value)
    manifest = {
        "dataset": "Student Performance",
        "author": "Paulo Cortez",
        "doi": "10.24432/C5TG7T",
        "source_page": SOURCE_PAGE,
        "source_url": SOURCE_URL,
        "downloaded_at_utc": datetime.now(UTC).isoformat(),
        "synthetic": False,
        "license": "CC BY 4.0",
        "license_url": "https://creativecommons.org/licenses/by/4.0/",
        "analysis_file": "student-mat.csv",
        "files": [
            {
                "file": name,
                "bytes": len(value),
                "sha256": hashlib.sha256(value).hexdigest(),
            }
            for name, value in files.items()
        ],
    }
    (RAW / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def main():
    parser = argparse.ArgumentParser(description="Загрузить датасет Student Performance")
    parser.add_argument("--archive", type=Path, help="Путь к скачанному архиву UCI")
    args = parser.parse_args()
    if args.archive:
        payload = args.archive.read_bytes()
    else:
        cached_archive = RAW / ARCHIVE_NAME
        if cached_archive.is_file():
            logging.info("Использую локальный архив %s", cached_archive)
            payload = cached_archive.read_bytes()
        else:
            payload = fetch(SOURCE_URL)
    save_snapshot(payload)
    logging.info("Архив, исходные CSV, описание и SHA-256 сохранены в %s", RAW)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    try:
        main()
    except (RuntimeError, ValueError, OSError, BadZipFile) as error:
        logging.error("Ошибка загрузки: %s", error)
        raise SystemExit(1) from None
