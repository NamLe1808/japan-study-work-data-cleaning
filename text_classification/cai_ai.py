"""Install the pinned Windows x64 inference runtime and model for this checkout."""

import hashlib
import os
from pathlib import Path
import platform
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile


RUNTIME = Path(__file__).resolve().parent / 'ai_runtime'
RELEASE = 'https://github.com/ggml-org/llama.cpp/releases/download/b12900'
MODEL_URL = ('https://huggingface.co/Qwen/Qwen3-4B-GGUF/resolve/'
             'bc640142c66e1fdd12af0bd68f40445458f3869b/Qwen3-4B-Q4_K_M.gguf')
MODEL_SHA = '7485fe6f11af29433bc51cab58009521f205840f5b4ae3a32fa7f92e8534fdf5'
ARCHIVE_SHA = {
    'vulkan': '7434b12aca65439475cf5c91d7cc48d08c3e4ee13ca804aaab0dc21aae9e4585',
    'cpu': 'a42bf47b04636cc41a7bde6f3c8da2ce42435d8d8f5403123dc172aaf64316cc',
}


def sha256(path):
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(4 * 1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def fetch(path, url, expected):
    if path.is_file() and sha256(path) == expected:
        print(f'Đã có đúng tệp {path.name}.', flush=True)
        return
    part = path.with_suffix(path.suffix + '.part')
    print(f'Đang tải {path.name}…', flush=True)
    subprocess.run(['curl.exe', '--fail', '--location', '--retry', '3', '--connect-timeout', '30',
                    '--continue-at', '-', '--output', str(part), url], check=True)
    if sha256(part) != expected:
        part.unlink()
        raise ValueError(f'Tệp {path.name} sai SHA-256. Hãy chạy lại trình cài để tải lại.')
    part.replace(path)


def install():
    if sys.platform != 'win32' or platform.machine().lower() not in ('amd64', 'x86_64'):
        raise ValueError('Trình cài này dành cho Python 64-bit trên Windows x64.')
    import msvcrt

    backend = 'vulkan' if (Path(os.environ['SystemRoot']) / 'System32/vulkan-1.dll').is_file() else 'cpu'
    RUNTIME.mkdir(exist_ok=True)
    with (RUNTIME / '.install.lock').open('a+b') as lock:
        lock.seek(0)
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        archive = RUNTIME / f'llama-win-{backend}.zip'
        fetch(archive, f'{RELEASE}/llama-b12900-bin-win-{backend}-x64.zip', ARCHIVE_SHA[backend])
        # Download the model before publishing the server to the GUI.
        fetch(RUNTIME / 'qwen3-4b-q4.gguf', MODEL_URL, MODEL_SHA)
        with ZipFile(archive) as bundle, TemporaryDirectory(dir=RUNTIME) as temp:
            stage = Path(temp)
            bundle.extractall(stage)
            servers = list(stage.rglob('llama-server.exe'))
            if len(servers) != 1:
                raise ValueError('Không tìm thấy llama-server.exe duy nhất trong gói đã tải.')
            files = [f for f in servers[0].parent.iterdir() if f.is_file() and f != servers[0]]
            for file in [*files, servers[0]]:
                destination = RUNTIME / file.name
                if not destination.is_file() or sha256(destination) != sha256(file):
                    file.replace(destination)
        subprocess.run([str(RUNTIME / 'llama-server.exe'), '--version'], check=True)
    print('AI đã sẵn sàng. Mở Mo-phan-loai.cmd và bật Dùng AI cục bộ cho câu khó.')


if __name__ == '__main__':
    try:
        install()
    except (OSError, ValueError, subprocess.CalledProcessError, BadZipFile) as error:
        sys.exit(f'Cài AI chưa xong. Đóng phiên cài khác nếu đang mở rồi chạy lại Cai-AI.cmd.\n{error}')
