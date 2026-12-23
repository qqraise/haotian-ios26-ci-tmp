"""Read-only bounded host transfer evidence; apply after dada-fix overlay."""
from pathlib import Path
import hashlib,json,sys
EXPECTED='b14502da1be387a42b1e316c345fc4125b80cf774345a8b9fae0aca56907d73b'
def main():
 root=Path(sys.argv[1]).resolve()
 source=Path(__file__).with_name('haotian_panel_mode.inc').read_text(encoding='utf-8')
 paths=[root/t/'iokit/Kernel/haotian_panel_mode.inc' for t in ('xnu/files','xnu-src/xnu-12377.121.6')]
 for path in paths:
  old=path.read_text(encoding='utf-8')
  assert 'gPanelTransferTrace' not in old,'transfer probe already applied'
  assert hashlib.sha256(old.encode()).hexdigest()==EXPECTED,f'display baseline changed: {path}'
 for path in paths:
  path.write_text(source,encoding='utf-8')
  print(json.dumps({'path':str(path),'sha256':hashlib.sha256(source.encode()).hexdigest()}))
if __name__=='__main__':main()
