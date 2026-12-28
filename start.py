"""Launch the local stack with Docker Compose. No third-party Python packages required."""
from pathlib import Path
import subprocess
import sys

root = Path(__file__).resolve().parent
subprocess.run([sys.executable, 'scripts/setup_env.py'], cwd=root, check=True)
subprocess.run(['docker', 'compose', 'up', '--build', '-d', '--wait'], cwd=root, check=True)
subprocess.run(['docker', 'compose', 'port', 'nginx', '80'], cwd=root, check=True)
