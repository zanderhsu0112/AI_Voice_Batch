'''使用者參考音檔的 multipart 解析、驗證與正規化落地。'''

from __future__ import annotations

import hashlib
import io
import os
import shutil
import subprocess
import uuid
from email import policy
from email.parser import BytesParser
from pathlib import Path
from typing import Any, Callable

import numpy as np
import soundfile as sf

from pipeline_common import move_temporary_audio_to_trash, safe_filename_part
from webui.security import PathSecurity


DIRECT_FORMATS = {'.wav', '.flac', '.ogg'}
FFMPEG_FORMATS = {'.mp3', '.m4a'}
UPLOAD_FORMATS = DIRECT_FORMATS | FFMPEG_FORMATS
MIN_DURATION_SECONDS = 2.0
MAX_DURATION_SECONDS = 60.0
RECOMMENDED_MIN_SECONDS = 5.0
RECOMMENDED_MAX_SECONDS = 15.0
SILENCE_THRESHOLD_DBFS = -40.0
MAX_UPLOAD_BYTES = 100 * 1024 * 1024


class RefAudioError(ValueError):
    '''參考音檔屬於使用者可修正的上傳錯誤。'''

    def __init__(self, message: str, *, status_code: int = 422) -> None:
        super().__init__(message)
        self.status_code = status_code


def parse_multipart_upload(content_type: str, body: bytes) -> tuple[str, str, bytes]:
    '''以標準函式庫解析 character 與 file 欄位，不依賴額外 multipart 套件。'''
    if 'multipart/form-data' not in str(content_type).casefold():
        raise RefAudioError('請使用 multipart/form-data 上傳參考音檔', status_code=415)
    if len(body) > MAX_UPLOAD_BYTES:
        raise RefAudioError('參考音檔上傳大小不可超過 100 MB', status_code=413)

    envelope = (
        f'Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n'.encode('utf-8')
        + body
    )
    try:
        message = BytesParser(policy=policy.default).parsebytes(envelope)
    except Exception as error:
        raise RefAudioError(f'無法解析上傳內容：{error}', status_code=400) from error
    if not message.is_multipart():
        raise RefAudioError('multipart 上傳內容格式錯誤', status_code=400)

    fields: dict[str, str] = {}
    filename = ''
    audio_bytes = b''
    for part in message.iter_parts():
        name = str(part.get_param('name', header='content-disposition') or '').strip()
        part_filename = part.get_filename()
        payload = part.get_payload(decode=True) or b''
        if part_filename is not None and name in {'file', 'audio'}:
            filename = Path(str(part_filename)).name
            audio_bytes = payload
        elif name:
            charset = part.get_content_charset() or 'utf-8'
            try:
                fields[name] = payload.decode(charset).strip()
            except (LookupError, UnicodeDecodeError) as error:
                raise RefAudioError(f'欄位 {name} 不是有效文字', status_code=400) from error

    character = fields.get('character', '')
    if not character:
        raise RefAudioError('角色名稱 character 不可為空')
    if not filename or not audio_bytes:
        raise RefAudioError('請選擇要上傳的參考音檔')
    return character, filename, audio_bytes


class RefAudioService:
    '''把上傳內容正規化為不覆寫的 PCM16 單聲道 wav。'''

    def __init__(
        self,
        root_dir: Path,
        *,
        path_guard: PathSecurity | None = None,
        ffmpeg_finder: Callable[[], str | None] | None = None,
    ) -> None:
        self.root_dir = Path(root_dir).resolve()
        self.path_guard = path_guard or PathSecurity(self.root_dir)
        self.ffmpeg_finder = ffmpeg_finder or (lambda: shutil.which('ffmpeg'))

    def _decode(self, filename: str, content: bytes) -> tuple[np.ndarray, int]:
        '''依副檔名使用 soundfile 或 ffmpeg 解碼為二維 float32 音訊。'''
        suffix = Path(filename).suffix.casefold()
        if suffix not in UPLOAD_FORMATS:
            raise RefAudioError('不支援此格式；可用格式：wav、flac、ogg、mp3、m4a')

        decoded = content
        if suffix in FFMPEG_FORMATS:
            ffmpeg = self.ffmpeg_finder()
            if not ffmpeg:
                raise RefAudioError(
                    '系統未找到 ffmpeg，現在可上傳的格式為 wav、flac、ogg；'
                    '安裝 ffmpeg 後才可使用 mp3、m4a'
                )
            command = [
                ffmpeg,
                '-hide_banner',
                '-loglevel',
                'error',
                '-i',
                'pipe:0',
                '-f',
                'wav',
                '-acodec',
                'pcm_f32le',
                'pipe:1',
            ]
            try:
                completed = subprocess.run(
                    command,
                    input=content,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    check=False,
                    timeout=90,
                )
            except (OSError, subprocess.TimeoutExpired) as error:
                raise RefAudioError(f'ffmpeg 轉檔失敗：{error}') from error
            if completed.returncode != 0 or not completed.stdout:
                detail = completed.stderr.decode('utf-8', errors='replace').strip()
                raise RefAudioError(f'ffmpeg 無法讀取此音檔：{detail or "未知錯誤"}')
            decoded = completed.stdout

        try:
            audio_data, sample_rate = sf.read(
                io.BytesIO(decoded),
                dtype='float32',
                always_2d=True,
            )
        except (RuntimeError, TypeError, ValueError) as error:
            raise RefAudioError(f'音檔內容無法讀取：{error}') from error
        if sample_rate < 1 or audio_data.shape[0] < 1 or audio_data.shape[1] < 1:
            raise RefAudioError('音檔沒有可用的聲音資料')
        if not np.isfinite(audio_data).all():
            raise RefAudioError('音檔包含無效的取樣值')
        return audio_data, int(sample_rate)

    @staticmethod
    def _trim_silence(audio_data: np.ndarray) -> tuple[np.ndarray, int]:
        '''依 -40 dBFS 門檻只裁掉頭尾靜音，保留語音內部停頓。'''
        threshold = 10 ** (SILENCE_THRESHOLD_DBFS / 20.0)
        audible = np.flatnonzero(np.abs(audio_data) > threshold)
        if audible.size == 0:
            return audio_data, 0
        start = int(audible[0])
        end = int(audible[-1]) + 1
        removed = start + max(0, audio_data.shape[0] - end)
        return audio_data[start:end], removed

    @staticmethod
    def _encode_pcm16(audio_data: np.ndarray, sample_rate: int) -> bytes:
        '''在全新記憶體緩衝區編碼 PCM16 wav，不接觸既有磁碟檔。'''
        buffer = io.BytesIO()
        with sf.SoundFile(
            buffer,
            mode='w',
            samplerate=sample_rate,
            channels=1,
            format='WAV',
            subtype='PCM_16',
        ) as wav_file:
            wav_file.write(audio_data)
        return buffer.getvalue()

    def upload(
        self,
        character: str,
        filename: str,
        content: bytes,
        *,
        trim_silence: bool = True,
    ) -> dict[str, Any]:
        '''驗證、正規化並以原始內容 hash 命名；同內容重傳直接沿用。'''
        character_name = str(character or '').strip()
        if not character_name:
            raise RefAudioError('角色名稱 character 不可為空')
        if not content:
            raise RefAudioError('參考音檔內容不可為空')
        if len(content) > MAX_UPLOAD_BYTES:
            raise RefAudioError('參考音檔上傳大小不可超過 100 MB', status_code=413)

        digest = hashlib.sha256(content).hexdigest()
        audio_data, sample_rate = self._decode(filename, content)
        original_channels = int(audio_data.shape[1])
        warnings: list[str] = []
        mono = np.mean(audio_data, axis=1, dtype=np.float32)
        if original_channels > 1:
            warnings.append(f'已自動將 {original_channels} 聲道混為單聲道')

        removed_frames = 0
        if trim_silence:
            mono, removed_frames = self._trim_silence(mono)
            if removed_frames:
                warnings.append('已自動移除頭尾靜音')

        duration = len(mono) / sample_rate
        if duration < MIN_DURATION_SECONDS:
            raise RefAudioError(f'參考音檔至少需要 2 秒；目前為 {duration:.2f} 秒')
        if duration > MAX_DURATION_SECONDS:
            raise RefAudioError(f'參考音檔不可超過 60 秒；目前為 {duration:.2f} 秒')
        if not RECOMMENDED_MIN_SECONDS <= duration <= RECOMMENDED_MAX_SECONDS:
            warnings.append('建議使用 5～15 秒、語音清楚且背景安靜的參考音檔')

        safe_character = safe_filename_part(character_name)
        relative_path = Path('data') / 'ref_audio' / f'{safe_character}_{digest[:8]}.wav'
        destination = self.path_guard.resolve_ref_audio_destination(
            str(self.root_dir / relative_path),
            must_exist=False,
        )
        if destination.is_file():
            try:
                existing_info = sf.info(destination)
            except RuntimeError as error:
                raise RefAudioError(
                    '相同 hash 的既有參考音檔無法讀取；為避免覆寫，請先處理該檔案'
                ) from error
            warnings.append('相同內容已存在，沿用既有正規化檔')
            return {
                'path': relative_path.as_posix(),
                'duration': round(existing_info.duration, 4),
                'sample_rate': existing_info.samplerate,
                'hash': digest,
                'warnings': warnings,
                'deduplicated': True,
            }

        normalized = self._encode_pcm16(mono, sample_rate)
        staging_dir = self.root_dir / 'out' / 'ref_audio_upload'
        staging_dir.mkdir(parents=True, exist_ok=True)
        staging = staging_dir / f'{safe_character}.__comfy_tmp_{uuid.uuid4().hex}.wav'
        try:
            with staging.open('xb') as file:
                file.write(normalized)
                file.flush()
                os.fsync(file.fileno())
            destination.parent.mkdir(parents=True, exist_ok=True)
            if destination.exists():
                move_temporary_audio_to_trash(staging, trigger='ref_upload_race')
                deduplicated = True
            else:
                staging.rename(destination)
                deduplicated = False
        except Exception:
            move_temporary_audio_to_trash(staging, trigger='ref_upload_error')
            raise

        return {
            'path': relative_path.as_posix(),
            'duration': round(duration, 4),
            'sample_rate': sample_rate,
            'hash': digest,
            'warnings': warnings,
            'deduplicated': deduplicated,
        }


ROOT_DIR = Path(__file__).resolve().parents[2]
ref_audio_service = RefAudioService(ROOT_DIR)
