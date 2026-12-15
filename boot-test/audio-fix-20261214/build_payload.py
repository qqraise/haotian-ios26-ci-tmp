#!/usr/bin/env python3
import argparse,hashlib,json,struct,subprocess,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parent
p=argparse.ArgumentParser();p.add_argument('kernel',type=Path);p.add_argument('manifest',type=Path);p.add_argument('--name',required=True);p.add_argument('--return-after',type=int,choices=(90,150,600),default=90);p.add_argument('--verify-program',type=int,choices=(0,1),default=0);p.add_argument('--tone',type=int,choices=(0,1),default=0);p.add_argument('--audio-services',action='store_true');p.add_argument('--diagnostic',type=int,choices=(0,1),default=0);a=p.parse_args()
assert a.name.replace('-','').isalnum()
base=json.loads((ROOT.parent/'host-manual-fix/payload-manifest.json').read_text());record=json.loads(a.manifest.read_text())
sha=lambda b:hashlib.sha256(b).hexdigest()
kernel=a.kernel.resolve();assert sha(kernel.read_bytes())==record['kernel_sha256']
ramdisk=ROOT.parent/'host-trigger-ab/payload-inputs/ramdisk'
ramdisk_sha=base['entries']['ramdisk']['sha256']
if a.audio_services:
 service=json.loads((ROOT/'audio-ramdisk.json').read_text())
 assert service['source_sha256']==ramdisk_sha and service['stock_build']=='23G90'
 assert service['launchd_cache_updated'] is True
 assert service['hal_restricted_before_launchd'] is True
 assert {job['label'] for job in service['audio_jobs']}=={'com.apple.audiomxd','com.apple.mediaremoted'}
 ramdisk=Path(service['ramdisk']).resolve();ramdisk_sha=service['sha256']
assert sha(ramdisk.read_bytes())==ramdisk_sha
changes={'epoch':str(int(time.time())),'loader_return_after':str(a.return_after),'rec_mb':'0','rec_scanout':'0','rec_secs':'0','haotian_audio_play':'1','annibale_speaker':'1','haotian_audio_pm_verify':str(a.verify_program),'haotian_audio_tone':str(a.tone),'haotian_audio_diag':str(a.diagnostic)}
tokens=[]
for token in base['cmdline'].split():
 key=token.split('=')[0];tokens.append(key+'='+changes.pop(key) if key in changes else token)
tokens += [k+'='+v for k,v in changes.items()]
assert len(tokens)==len({t.split('=')[0] for t in tokens})
cmd=' '.join(tokens);out=ROOT/(a.name+'.bin')
args=[sys.executable,str(ROOT.parent/'host-trigger-ab/source/mkpayload.py'),'-o',str(out),f'kernel={kernel}',f'ramdisk={ramdisk}',f'rdimage={ROOT.parent/"host-trigger-ab/payload-inputs/rdimage"}','--memsize','2ce000000','--cmdline',cmd,'--exact-cmd',cmd,'--require',f'kernel={record["kernel_sha256"]}']
for n in ('ramdisk','rdimage'):args+=['--require',n+'='+(ramdisk_sha if n=='ramdisk' else base['entries'][n]['sha256'])]
for t in ('haotian_audio_play=1','annibale_speaker=1',f'loader_return_after={a.return_after}','root_apfs=ufs_dsu_system','ufs_native=0','dsu_ramvar=1'):args+=['--require-cmd',t]
for n in ('rdfile','rdres','checkpoint','physbase','usb','identity'):args+=['--forbid-entry',n]
subprocess.run(args,check=True,capture_output=True)
b=out.read_bytes();assert len(b)<32*1024*1024 and struct.unpack_from('<II',b)==(0x50554e58,len(b)-8)
result={'payload':str(out),'sha256':sha(b),'bytes':len(b),'cmdline':cmd,'loader_sha256':base['loader_sha256'],'kernel_sha256':record['kernel_sha256'],'source_kernel_sha256':record['source_kernel_sha256'],'hardware_playback_verified':False,'audio_services_restored':a.audio_services,'ramdisk_sha256':ramdisk_sha}
(ROOT/'payload-manifest.json').write_text(json.dumps(result,indent=2)+'\n')
print(json.dumps(result,indent=2))
