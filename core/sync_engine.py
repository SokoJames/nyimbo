import difflib
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import urllib.request
import zipfile

from PyQt6.QtCore import QObject, QRunnable, pyqtSignal


class AlignmentCancelled(Exception):
    pass


class WordAlignmentSignals(QObject):
    status = pyqtSignal(str, str)
    completed = pyqtSignal(str, str, str)
    finished = pyqtSignal(str)


class WordAlignmentWorker(QRunnable):
    def __init__(self, audio_path, lyrics_content):
        super().__init__()
        self.setAutoDelete(False)
        self.audio_path = audio_path
        self.source_content = lyrics_content
        self.signals = WordAlignmentSignals()
        self._cancel_event = threading.Event()
        self.result_sent = False

    def cancel(self):
        self._cancel_event.set()

    def run(self):
        aligned_content = ""
        error = ""
        try:
            engine = SyncEngine(cancel_event=self._cancel_event)
            aligned_content = engine.align_lyrics(
                self.audio_path,
                self.source_content,
                lambda message: self.signals.status.emit(
                    self.audio_path, message
                ),
            )
        except AlignmentCancelled:
            error = "Word alignment cancelled."
        except Exception as exc:
            error = str(exc)
            print(f"Word alignment failed for '{self.audio_path}': {exc}")
        self.result_sent = True
        self.signals.completed.emit(self.audio_path, aligned_content, error)
        self.signals.finished.emit(self.audio_path)


class SyncEngine:
    MODEL_NAME = "vosk-model-small-en-us-0.15"
    MODEL_URL = f"https://alphacephei.com/vosk/models/{MODEL_NAME}.zip"
    MIN_WORD_CONFIDENCE = 0.72
    MIN_ALIGNMENT_COVERAGE = 0.35
    MAX_SPOKEN_LOOKAHEAD = 8
    WORD_PATTERN = re.compile(r"\w+(?:['’]\w+)*", re.UNICODE)
    LINE_TIME_PATTERN = re.compile(
        r"^\[(\d+):(\d{2})(?:[.,](\d{1,3}))?\]\s*"
    )
    INLINE_TIME_PATTERN = re.compile(
        r"<(\d+):(\d{2})(?:[.,](\d{1,3}))?>"
    )

    def __init__(self, model_path=None, cancel_event=None):
        self.model = None
        self.model_path = model_path or os.path.join(
            os.path.expanduser("~"), ".vosk", self.MODEL_NAME
        )
        self.cancel_event = cancel_event or threading.Event()

    def align_lyrics(self, audio_path, lyrics_content, status_callback=None):
        self.status_callback = status_callback or (lambda _message: None)
        entries = self._parse_lyrics(lyrics_content)
        if not entries:
            raise ValueError("There are no lyric lines to align.")
        if not os.path.isfile(audio_path):
            raise FileNotFoundError(f"Media file not found: {audio_path}")

        model = self._load_model()
        self._check_cancelled()
        self.status_callback("Recognizing actual speech locally...")
        spoken_words = self._transcribe_media(audio_path, model)
        aligned_content = self._build_aligned_lrc(entries, spoken_words)
        total_words = sum(len(entry["tokens"]) for entry in entries)
        matched_words = self._timestamp_count(aligned_content)
        if not aligned_content or matched_words < max(
            1, total_words * self.MIN_ALIGNMENT_COVERAGE
        ):
            if not spoken_words:
                raise RuntimeError(
                    "No speech words were recognized in this media."
                )
            raise RuntimeError(
                "Speech recognition could not confidently match enough of "
                "the supplied lyrics. The existing sync was left unchanged."
            )
        return aligned_content

    @staticmethod
    def _timestamp_count(aligned_content):
        return len(SyncEngine.INLINE_TIME_PATTERN.findall(aligned_content))

    def _check_cancelled(self):
        if self.cancel_event.is_set():
            raise AlignmentCancelled()

    def _load_model(self):
        self._check_cancelled()
        if self.model is not None:
            return self.model
        if not os.path.isfile(os.path.join(self.model_path, "conf", "model.conf")):
            self._download_model()
        self._check_cancelled()
        try:
            from vosk import Model
        except ImportError as exc:
            raise RuntimeError(
                "The offline speech recognizer is missing. Reinstall Nyimbo "
                "to enable word alignment."
            ) from exc

        self.status_callback("Loading local English speech model...")
        self.model = Model(self.model_path)
        return self.model

    def _download_model(self):
        parent_dir = os.path.dirname(self.model_path)
        os.makedirs(parent_dir, exist_ok=True)
        self.status_callback("Downloading the local English speech model...")

        with tempfile.TemporaryDirectory(
            prefix="nyimbo-vosk-", dir=parent_dir
        ) as working_dir:
            archive_path = os.path.join(working_dir, "model.zip")
            with urllib.request.urlopen(self.MODEL_URL, timeout=15) as response:
                with open(archive_path, "wb") as archive_file:
                    while True:
                        self._check_cancelled()
                        chunk = response.read(1024 * 1024)
                        if not chunk:
                            break
                        archive_file.write(chunk)

            extract_dir = os.path.join(working_dir, "extracted")
            os.makedirs(extract_dir)
            root = os.path.abspath(extract_dir)
            with zipfile.ZipFile(archive_path) as archive:
                for member in archive.infolist():
                    target = os.path.abspath(
                        os.path.join(root, member.filename)
                    )
                    if os.path.commonpath((root, target)) != root:
                        raise ValueError(
                            "The speech model archive contains an invalid path."
                        )
                    self._check_cancelled()
                    archive.extract(member, root)

            extracted_model = os.path.join(root, self.MODEL_NAME)
            if not os.path.isfile(
                os.path.join(extracted_model, "conf", "model.conf")
            ):
                raise RuntimeError(
                    "The downloaded English speech model is incomplete."
                )

            if os.path.exists(self.model_path):
                shutil.rmtree(self.model_path)
            os.replace(extracted_model, self.model_path)

    def _transcribe_media(self, media_path, model):
        try:
            import imageio_ffmpeg
        except ImportError as exc:
            raise RuntimeError(
                "FFmpeg is required to read audio for word alignment."
            ) from exc
        try:
            from vosk import KaldiRecognizer
        except ImportError as exc:
            raise RuntimeError(
                "The offline speech recognizer is missing. Reinstall Nyimbo "
                "to enable word alignment."
            ) from exc

        ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
        command = [
            ffmpeg,
            "-nostdin",
            "-v",
            "error",
            "-i",
            media_path,
            "-map",
            "0:a:0?",
            "-vn",
            "-ac",
            "1",
            "-ar",
            "16000",
            "-f",
            "s16le",
            "pipe:1",
        ]
        process = subprocess.Popen(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        recognizer = KaldiRecognizer(model, 16000)
        recognizer.SetWords(True)
        words = []

        try:
            while True:
                self._check_cancelled()
                audio_chunk = process.stdout.read(8000)
                if not audio_chunk:
                    break
                if recognizer.AcceptWaveform(audio_chunk):
                    self._append_recognized_words(words, recognizer.Result())

            self._append_recognized_words(words, recognizer.FinalResult())
            error_output = process.stderr.read().decode(
                "utf-8", errors="replace"
            ).strip()
            return_code = process.wait()
        except AlignmentCancelled:
            self._stop_process(process)
            raise
        except Exception:
            self._stop_process(process)
            raise

        if return_code:
            raise RuntimeError(
                error_output or "FFmpeg could not read audio from this media."
            )
        return words

    @staticmethod
    def _stop_process(process):
        process.terminate()
        try:
            process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()

    @staticmethod
    def _append_recognized_words(words, result_json):
        result = json.loads(result_json)
        for word_info in result.get("result", []):
            word = SyncEngine._normalize_word(word_info.get("word", ""))
            if not word:
                continue
            words.append(
                {
                    "text": word,
                    "start": round(float(word_info["start"]) * 1000),
                    "end": round(float(word_info["end"]) * 1000),
                    "confidence": float(word_info.get("conf", 0.0)),
                }
            )

    @staticmethod
    def _normalize_word(word):
        return re.sub(r"[^a-z0-9']", "", word.casefold())

    @classmethod
    def _parse_lyrics(cls, lyrics_content):
        entries = []
        for raw_line in lyrics_content.splitlines():
            line = raw_line.strip()
            line_times = []
            while True:
                match = cls.LINE_TIME_PATTERN.match(line)
                if not match:
                    break
                line_times.append(cls._parse_time(match))
                line = line[match.end():]

            line = cls.INLINE_TIME_PATTERN.sub("", line).strip()
            if (
                not line
                or re.fullmatch(r"\[[a-z]+:.*\]", line, re.IGNORECASE)
            ):
                continue
            if not line_times:
                line_times = [None]

            for line_time in line_times:
                entries.append(
                    {
                        "time": line_time,
                        "text": line,
                        "tokens": list(cls.WORD_PATTERN.finditer(line)),
                    }
                )
        return entries

    @staticmethod
    def _parse_time(match):
        minutes = int(match.group(1))
        seconds = int(match.group(2))
        fraction = (match.group(3) or "").ljust(3, "0")
        milliseconds = int(fraction[:3])
        return (minutes * 60 + seconds) * 1000 + milliseconds

    @staticmethod
    def _format_time(time_ms):
        centiseconds = max(0, round(time_ms / 10))
        minutes, remainder = divmod(centiseconds, 6000)
        seconds, fraction = divmod(remainder, 100)
        return f"{minutes:02d}:{seconds:02d}.{fraction:02d}"

    @classmethod
    def _build_aligned_lrc(cls, entries, spoken_words):
        spoken_words = [
            word
            for word in spoken_words
            if word.get("confidence", 1.0) >= cls.MIN_WORD_CONFIDENCE
            and word.get("end", 0) > word.get("start", 0)
        ]
        lyric_tokens = []
        for line_index, entry in enumerate(entries):
            for word_index, token in enumerate(entry["tokens"]):
                normalized = cls._normalize_word(token.group())
                if normalized:
                    lyric_tokens.append(
                        (normalized, line_index, word_index)
                    )

        if not lyric_tokens or not spoken_words:
            return ""

        matched_times = {}
        spoken_cursor = 0
        for lyric_word, line_index, word_index in lyric_tokens:
            window_end = min(
                len(spoken_words),
                spoken_cursor + cls.MAX_SPOKEN_LOOKAHEAD + 1,
            )
            window = range(spoken_cursor, window_end)
            exact = next(
                (
                    index for index in window
                    if spoken_words[index]["text"] == lyric_word
                ),
                None,
            )
            candidate = exact

            if candidate is None and len(lyric_word) >= 4:
                fuzzy_candidates = []
                for index in window:
                    spoken_word = spoken_words[index]
                    if spoken_word.get("confidence", 1.0) < 0.90:
                        continue
                    similarity = difflib.SequenceMatcher(
                        None, lyric_word, spoken_word["text"]
                    ).ratio()
                    if similarity >= 0.90:
                        fuzzy_candidates.append(
                            (similarity, spoken_word.get("confidence", 1.0), index)
                        )
                if fuzzy_candidates:
                    candidate = max(fuzzy_candidates)[2]

            if candidate is None:
                continue
            matched_times[(line_index, word_index)] = spoken_words[
                candidate
            ]["start"]
            spoken_cursor = candidate + 1

        if not matched_times:
            return ""

        line_anchors = {}
        for line_index, entry in enumerate(entries):
            matched_line_times = [
                matched_times[(line_index, word_index)]
                for word_index in range(len(entry["tokens"]))
                if (line_index, word_index) in matched_times
            ]
            if matched_line_times:
                line_anchors[line_index] = min(matched_line_times)
            elif entry["time"] is not None:
                line_anchors[line_index] = entry["time"]

        line_times = []
        anchors = sorted(line_anchors.items())
        for line_index in range(len(entries)):
            if line_index in line_anchors:
                line_times.append(line_anchors[line_index])
                continue
            earlier = [item for item in anchors if item[0] < line_index]
            later = [item for item in anchors if item[0] > line_index]
            if earlier and later:
                left_index, left_time = earlier[-1]
                right_index, right_time = later[0]
                fraction = (line_index - left_index) / (right_index - left_index)
                line_time = left_time + (right_time - left_time) * fraction
            elif earlier:
                left_index, left_time = earlier[-1]
                line_time = left_time + (line_index - left_index) * 4000
            elif later:
                right_index, right_time = later[0]
                line_time = max(
                    0, right_time - (right_index - line_index) * 4000
                )
            else:
                line_time = line_index * 4000
            line_times.append(round(line_time))

        aligned_lines = []
        for line_index, entry in enumerate(entries):
            text = entry["text"]
            tokens = entry["tokens"]
            parts = []
            cursor = 0
            for word_index, token in enumerate(tokens):
                parts.append(text[cursor:token.start()])
                matched_time = matched_times.get((line_index, word_index))
                if matched_time is not None:
                    parts.append(f"<{cls._format_time(matched_time)}>")
                parts.append(token.group())
                cursor = token.end()
            parts.append(text[cursor:])
            aligned_lines.append(
                f"[{cls._format_time(line_times[line_index])}]"
                + "".join(parts)
            )
        return "\n".join(aligned_lines)
