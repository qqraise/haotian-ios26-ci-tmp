/* Check the exact nested value through both MobileGestalt query APIs. */
typedef const void *CFTypeRef;
extern CFTypeRef CFStringCreateWithCString(void *,const char *,unsigned);
extern CFTypeRef CFArrayCreate(void *,const void **,long,const void *);
extern const char kCFTypeArrayCallBacks[];
extern CFTypeRef CFDictionaryGetValue(CFTypeRef,const void *);
extern unsigned long CFGetTypeID(CFTypeRef);
extern unsigned long CFDictionaryGetTypeID(void);
extern unsigned long CFStringGetTypeID(void);
extern int CFStringGetCString(CFTypeRef,char *,long,unsigned);
extern void CFRelease(CFTypeRef);
extern CFTypeRef MGCopyAnswer(CFTypeRef);
extern CFTypeRef MGCopyMultipleAnswers(CFTypeRef,CFTypeRef);
extern int strcmp(const char *,const char *);
extern int printf(const char *,...);

static int check(CFTypeRef dictionary,const char *mode,CFTypeRef field) {
    CFTypeRef value=dictionary && CFGetTypeID(dictionary)==CFDictionaryGetTypeID()
        ? CFDictionaryGetValue(dictionary,field):0;
    char text[128]="(missing)";
    int ok=value && CFGetTypeID(value)==CFStringGetTypeID() &&
        CFStringGetCString(value,text,sizeof(text),0x08000100) && !strcmp(text,"iPhone 15 Pro Max");
    printf("artwork_probe: %s ArtworkDeviceProductDescription=%s verified=%d\n",mode,text,ok);
    return ok;
}

int main(void) {
    CFTypeRef field=CFStringCreateWithCString(0,"ArtworkDeviceProductDescription",0x08000100);
    const char *const names[]={"ArtworkTraits","oPeik/9e8lQWMszEjbPzng"};
    int passed=0;
    for (unsigned i=0;i<2;i++) {
        CFTypeRef key=CFStringCreateWithCString(0,names[i],0x08000100);
        CFTypeRef direct=MGCopyAnswer(key);
        passed+=check(direct,i?"hashed direct":"direct",field);
        if (direct) CFRelease(direct);
        CFTypeRef questions=CFArrayCreate(0,&key,1,kCFTypeArrayCallBacks);
        CFTypeRef bulk=MGCopyMultipleAnswers(questions,0);
        CFTypeRef nested=bulk && CFGetTypeID(bulk)==CFDictionaryGetTypeID()?CFDictionaryGetValue(bulk,key):0;
        passed+=check(nested,i?"hashed bulk":"bulk",field);
        if (bulk) CFRelease(bulk);
        CFRelease(questions);CFRelease(key);
    }
    CFRelease(field);
    return passed==4?0:1;
}
