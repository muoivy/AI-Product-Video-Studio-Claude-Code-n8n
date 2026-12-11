"""Create a safe first-run configuration without overwriting existing secrets."""
from pathlib import Path
import os
import secrets

ROOT = Path(__file__).resolve().parent


def initialize(root=ROOT):
    root = Path(root)
    p = root / '.env'
    if p.exists():
        print('.env already exists; preserved.')
        return False
    template = (root / '.env.example').read_text(encoding='utf-8')
    values = {'STUDIO_TOKEN': secrets.token_hex(24), 'N8N_ENCRYPTION_KEY': secrets.token_hex(32),
              'HOST_UID': str(os.getuid()) if hasattr(os, 'getuid') else '1000',
              'HOST_GID': str(os.getgid()) if hasattr(os, 'getgid') else '1000'}
    text = '\n'.join(f'{line.split("=", 1)[0]}={values[line.split("=", 1)[0]]}'
                     if line.split('=', 1)[0] in values else line
                     for line in template.splitlines()) + '\n'
    (root / 'data' / 'requests').mkdir(parents=True, exist_ok=True)
    try:
        fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        print('.env already exists; preserved.')
        return False
    with os.fdopen(fd, 'w', encoding='utf-8') as f:
        f.write(text)
    print('Created .env. Paid services are disabled.')
    return True


if __name__ == '__main__':
    initialize()
