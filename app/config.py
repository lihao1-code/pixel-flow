import os
from pathlib import Path

MAX_FILES = 20
MAX_FILE_BYTES = 10 * 1024 * 1024
MAX_REQUEST_BYTES = 100 * 1024 * 1024
MAX_PIXELS = 24_000_000
DATA_DIR = Path(os.getenv('DATA_DIR', '/data'))
FONT_PATH = os.getenv('FONT_PATH', str(Path(__file__).resolve().parent.parent / 'assets' / 'NotoSansCJKsc-Regular.otf'))
REDIS_URL = os.getenv('REDIS_URL', 'redis://redis:6379/0')
QUEUE_NAME = 'images'
