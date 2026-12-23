"""Opt-in target DT MAFR candidate plus read-only TE evidence; apply after rate overlay."""
from pathlib import Path
import hashlib,json,sys
EXPECTED='a40653153c5b5c518146ede238e073d1288cb72b66021d71d17e3c6612af95b0'
def main():
 root=Path(sys.argv[1]).resolve()
 source=Path(__file__).with_name('haotian_panel_mode.inc').read_text(encoding='utf-8')
 paths=[root/t/'iokit/Kernel/haotian_panel_mode.inc' for t in ('xnu/files','xnu-src/xnu-12377.121.6')]
 for path in paths:
  old=path.read_text(encoding='utf-8')
  assert 'gPanelMafrOff' not in old,'MAFR candidate already applied'
  assert hashlib.sha256(old.encode()).hexdigest()==EXPECTED,f'display baseline changed: {path}'
 for path in paths:
  path.write_text(source,encoding='utf-8')
  print(json.dumps({'path':str(path),'sha256':hashlib.sha256(source.encode()).hexdigest()}))
if __name__=='__main__':main()
