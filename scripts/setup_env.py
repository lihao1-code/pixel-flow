"""Create only this project's private .env; never overwrite existing credentials."""
import secrets
from pathlib import Path
root = Path(__file__).resolve().parent.parent
dest = root / '.env'
if dest.exists():
    print('.env 已存在，保留原配置')
else:
    with dest.open('x', encoding='utf-8') as out:
        out.write('POSTGRES_DB=imagebatch\nPOSTGRES_USER=imagebatch\nPOSTGRES_PASSWORD='
                  + secrets.token_urlsafe(32) + '\nHTTP_PORT=8088\n')
    dest.chmod(0o600)
    print('已生成本项目私有 .env，未显示或复制真实密码')
