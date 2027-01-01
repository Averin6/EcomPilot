"""Create local Compose settings once. Existing credentials must survive rebuilds."""
from pathlib import Path
import secrets,base64,os

def init(path):
    if path.exists():
        return
    config='EP_PORT=8767\n'
    for name in ('ROOT_PASSWORD','MYSQL_PASSWORD','REDIS_PASSWORD'):
        config+=f'EP_{name}={secrets.token_hex(32)}\n'
    config+='EP_VAULT_KEY='+base64.urlsafe_b64encode(secrets.token_bytes(32)).decode()+'\n'
    with os.fdopen(os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),'w',encoding='ascii') as out:
        out.write(config)

if __name__=='__main__':
    init(Path(__file__).with_name('.env.compose'))
