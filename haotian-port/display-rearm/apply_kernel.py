"""Read-only bracketed rearm evidence; apply after transfer-probe overlay."""
from pathlib import Path
import hashlib,json,sys
EXPECTED='32727f34ce6e1022f696209dde1b511b1ce58fd1bb17c1b3c361341a29ded2da'
def main():
 root=Path(sys.argv[1]).resolve()
 source=Path(__file__).with_name('haotian_panel_mode.inc').read_text(encoding='utf-8')
 paths=[root/t/'iokit/Kernel/haotian_panel_mode.inc' for t in ('xnu/files','xnu-src/xnu-12377.121.6')]
 for path in paths:
  old=path.read_text(encoding='utf-8')
  assert 'gPanelRearmTrace' not in old,'rearm probe already applied'
  assert hashlib.sha256(old.encode()).hexdigest()==EXPECTED,f'display baseline changed: {path}'
 for path in paths:
  path.write_text(source,encoding='utf-8')
  print(json.dumps({'path':str(path),'sha256':hashlib.sha256(source.encode()).hexdigest()}))
if __name__=='__main__':main()
