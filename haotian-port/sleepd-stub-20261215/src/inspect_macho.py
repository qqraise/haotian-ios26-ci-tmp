import struct, sys
names={0x19:"LC_SEGMENT_64",0x24:"LC_VERSION_MIN_MACOSX",0x25:"LC_VERSION_MIN_IPHONEOS",0x26:"LC_VERSION_MIN_TVOS",0x27:"LC_VERSION_MIN_WATCHOS",0x32:"LC_BUILD_VERSION",0xc:"LC_LOAD_DYLIB",0x80000022:"LC_DYLD_INFO_ONLY",0x80000028:"LC_MAIN",0x1b:"LC_UUID",0x2:"LC_SYMTAB",0x1d:"LC_CODE_SIGNATURE",0x80000034:"LC_DYLD_CHAINED_FIXUPS",0x80000033:"LC_DYLD_EXPORTS_TRIE"}
for p in sys.argv[1:]:
    d=open(p,'rb').read()
    n=struct.unpack_from('<I',d,16)[0]; off=32
    print('==',p,'size',len(d))
    for i in range(n):
        cmd,sz=struct.unpack_from('<II',d,off); extra=''
        if cmd==0x32: extra=str(struct.unpack_from('<IIII',d,off+8))
        if cmd in (0x24,0x25,0x26,0x27): extra=str(struct.unpack_from('<II',d,off+8))
        if cmd==0xc:
            noff=struct.unpack_from('<I',d,off+8)[0]
            extra=d[off+noff:off+sz].split(b'\0')[0].decode()
        print('  ',hex(cmd),names.get(cmd,''),extra)
        off+=sz
