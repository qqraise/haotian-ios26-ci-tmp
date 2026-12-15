/* Process-scoped audio routing experiment. Never changes the kernel's identity.
 * The RAM injection allowlist includes audio, Preferences and the identity probe.
 * D84 enum was resolved from the official 23G90 DeviceTree product-id against
 * this phone's 23G90 MobileGestalt table, with the observed D22 record as control.
 */
typedef unsigned long size_t;
typedef const void *CFTypeRef;
typedef const void *CFStringRef;
extern int CFEqual(CFTypeRef, CFTypeRef);
extern CFStringRef CFStringCreateWithCString(void *, const char *, unsigned);
extern CFTypeRef MGCopyAnswer(CFStringRef);
extern CFTypeRef MGCopyMultipleAnswers(CFTypeRef, CFTypeRef);
extern CFStringRef MGGetStringAnswer(CFStringRef);
extern unsigned MGGetProductType(void);
extern int MGGetSInt32Answer(CFStringRef, int);
extern CFTypeRef MGCopyAnswerWithError(CFStringRef, CFTypeRef, int *);
extern CFTypeRef CFNumberCreate(void *, int, const void *);
extern CFTypeRef CFDataCreate(void *, const unsigned char *, long);
extern unsigned long CFGetTypeID(CFTypeRef);
extern unsigned long CFDictionaryGetTypeID(void);
extern CFTypeRef CFDictionaryCreateMutableCopy(void *, long, CFTypeRef);
extern void CFDictionarySetValue(CFTypeRef, const void *, const void *);
extern const void *CFDictionaryGetValue(CFTypeRef, const void *);
extern int CFStringGetCString(CFStringRef, char *, long, unsigned);
extern void CFRelease(CFTypeRef);
extern const char *getprogname(void);
extern unsigned IORegistryEntryFromPath(unsigned, const char *);
extern CFTypeRef IORegistryEntryCreateCFProperty(unsigned, CFStringRef, void *, unsigned);
extern CFTypeRef IORegistryEntrySearchCFProperty(unsigned, const char *, CFStringRef, void *, unsigned);
extern int sysctlbyname(const char *, void *, size_t *, void *, size_t);
extern int sysctl(int *, unsigned, void *, size_t *, void *, size_t);
extern int strcmp(const char *, const char *);
extern size_t strlen(const char *);
extern void *memcpy(void *, const void *, size_t);
extern int *__error(void);
extern int printf(const char *, ...);

static void trace(const char *text, size_t length)
{
    register long x0 __asm__("x0") = 2;
    register const char *x1 __asm__("x1") = text;
    register size_t x2 __asm__("x2") = length;
    register long x16 __asm__("x16") = 4;
    __asm__ volatile("svc #0x80" : "+r"(x0), "+r"(x1), "+r"(x2), "+r"(x16) : : "memory", "cc");
}
#define TRACE(text) trace(text, sizeof(text) - 1)

static CFStringRef product_key, board_key, product_alias, board_alias;
static CFStringRef marketing_key, marketing_alias, marketing;
static CFStringRef acoustic_key, acoustic_alias;
static CFStringRef acoustic_dt_key;
static CFStringRef product, board;
static int audio_process;
static unsigned audio_compat_entry;

/* UIKit can ask during dependency initialization, before our constructor.
 * This check and patch deliberately do not depend on constructor globals. */
static int artwork_question(CFStringRef key)
{
    char text[128];
    return key && CFStringGetCString(key, text, sizeof(text), 0x08000100) &&
        (!strcmp(text, "ArtworkTraits") || !strcmp(text, "oPeik/9e8lQWMszEjbPzng"));
}

static CFTypeRef patch_artwork(CFTypeRef owned)
{
    if (!owned || CFGetTypeID(owned) != CFDictionaryGetTypeID()) return owned;
    CFTypeRef copy = CFDictionaryCreateMutableCopy(0, 0, owned);
    if (!copy) return owned;
    CFStringRef key = CFStringCreateWithCString(0, "ArtworkDeviceProductDescription", 0x08000100);
    CFStringRef value = CFStringCreateWithCString(0, "iPhone 15 Pro Max", 0x08000100);
    if (key && value) {
        CFDictionarySetValue(copy, key, value);
        if (CFEqual(CFDictionaryGetValue(copy, key), value))
            TRACE("annibale: ArtworkDeviceProductDescription = iPhone 15 Pro Max (verified)\n");
    }
    if (key) CFRelease(key);
    if (value) CFRelease(value);
    CFRelease(owned);
    return copy;
}

static unsigned audio_IORegistryEntryFromPath(unsigned main_port, const char *path)
{
    unsigned entry = IORegistryEntryFromPath(main_port, path);
    if (!entry && audio_process && path && !strcmp(path, "IODeviceTree:/product/audio")) {
        entry = IORegistryEntryFromPath(main_port, "IODeviceTree:/product");
        if (entry) {
            audio_compat_entry = entry;
            TRACE("annibale: audio config: missing audio node bridged to product entry\n");
        }
    }
    return entry;
}

static CFTypeRef acoustic_dt_value(unsigned entry, CFStringRef key, void *allocator)
{
    if (audio_process && entry && entry == audio_compat_entry && key &&
        acoustic_dt_key && CFEqual(key, acoustic_dt_key)) {
        const unsigned char aid[] = {0x57, 0x1f, 0, 0}; /* little-endian 8023 */
        return CFDataCreate(allocator, aid, sizeof(aid));
    }
    return 0;
}

static CFTypeRef audio_IORegistryEntryCreateCFProperty(unsigned entry, CFStringRef key,
                                                       void *allocator, unsigned options)
{
    CFTypeRef value = acoustic_dt_value(entry, key, allocator);
    return value ? value : IORegistryEntryCreateCFProperty(entry, key, allocator, options);
}

static CFTypeRef audio_IORegistryEntrySearchCFProperty(unsigned entry, const char *plane,
    CFStringRef key, void *allocator, unsigned options)
{
    CFTypeRef value = acoustic_dt_value(entry, key, allocator);
    return value ? value : IORegistryEntrySearchCFProperty(entry, plane, key, allocator, options);
}

static int acoustic_question(CFStringRef key)
{
    return audio_process && key && acoustic_key &&
        (CFEqual(key, acoustic_key) || CFEqual(key, acoustic_alias));
}

static unsigned audio_MGGetProductType(void)
{
    return 0xaf4ede83U; /* iPhone16,2 / D84AP, 23G90 table record */
}

static CFStringRef answer(CFStringRef key)
{
    if (!key || !product_key) return 0;
    if (CFEqual(key, product_key) || CFEqual(key, product_alias)) return product;
    if (CFEqual(key, board_key) || CFEqual(key, board_alias)) return board;
    if (CFEqual(key, marketing_key) || CFEqual(key, marketing_alias)) return marketing;
    return 0;
}

/* Return owned strings; MGGetStringAnswer also returns a retained CF value. */
static CFTypeRef audio_MGCopyAnswer(CFStringRef key)
{
    if (artwork_question(key)) return patch_artwork(MGCopyAnswer(key));
    if (acoustic_question(key)) {
        int aid = 8023;
        return CFNumberCreate(0, 3, &aid);
    }
    CFStringRef value = answer(key);
    if (!value) return MGCopyAnswer(key);
    return CFStringCreateWithCString(0, value == product ? "iPhone16,2" :
        value == board ? "D84AP" : "iPhone 15 Pro Max", 0x08000100);
}

static CFTypeRef audio_MGCopyAnswerWithError(CFStringRef key, CFTypeRef options, int *error)
{
    if (artwork_question(key)) return patch_artwork(MGCopyAnswerWithError(key, options, error));
    if (answer(key) || acoustic_question(key)) {
        if (error) *error = 0;
        return audio_MGCopyAnswer(key);
    }
    return MGCopyAnswerWithError(key, options, error);
}

static CFTypeRef audio_MGCopyMultipleAnswers(CFTypeRef questions, CFTypeRef options)
{
    CFTypeRef original = MGCopyMultipleAnswers(questions, options);
    if (!original || CFGetTypeID(original) != CFDictionaryGetTypeID()) return original;
    CFTypeRef copy = 0;
    const char *const names[] = {"ArtworkTraits", "oPeik/9e8lQWMszEjbPzng"};
    for (unsigned i = 0; i < 2; i++) {
        CFStringRef key = CFStringCreateWithCString(0, names[i], 0x08000100);
        CFTypeRef value = key ? CFDictionaryGetValue(original, key) : 0;
        if (value && CFGetTypeID(value) == CFDictionaryGetTypeID()) {
            CFTypeRef nested = CFDictionaryCreateMutableCopy(0, 0, value);
            if (nested) {
                nested = patch_artwork(nested);
                if (!copy) copy = CFDictionaryCreateMutableCopy(0, 0, original);
                if (copy) CFDictionarySetValue(copy, key, nested);
                CFRelease(nested);
            }
        }
        if (key) CFRelease(key);
    }
    if (!copy) return original;
    CFRelease(original);
    return copy;
}

static int audio_MGGetSInt32Answer(CFStringRef key, int fallback)
{
    if (acoustic_question(key)) return 8023;
    return MGGetSInt32Answer(key, fallback);
}

static CFStringRef audio_MGGetStringAnswer(CFStringRef key)
{
    CFStringRef value = answer(key);
    return value ? audio_MGCopyAnswer(key) : MGGetStringAnswer(key);
}

static int copy_identity(const char *value, void *out, size_t *length)
{
    if (!length) { *__error() = 14; return -1; }
    size_t need = strlen(value) + 1, available = *length;
    *length = need;
    if (!out) return 0;
    memcpy(out, value, available < need ? available : need);
    if (available < need) { *__error() = 12; return -1; }
    return 0;
}

static int audio_sysctlbyname(const char *name, void *out, size_t *length,
                            void *new_value, size_t new_length)
{
    if (!new_value && !new_length && name) {
        if (!strcmp(name, "hw.machine")) return copy_identity("iPhone16,2", out, length);
        if (!strcmp(name, "hw.model")) return copy_identity("D84AP", out, length);
    }
    return sysctlbyname(name, out, length, new_value, new_length);
}

static int audio_sysctl(int *mib, unsigned count, void *out, size_t *length,
                        void *new_value, size_t new_length)
{
    /* Darwin CTL_HW=6, HW_MACHINE=1, HW_MODEL=2. */
    if (!new_value && !new_length && mib && count == 2 && mib[0] == 6) {
        if (mib[1] == 1) return copy_identity("iPhone16,2", out, length);
        if (mib[1] == 2) return copy_identity("D84AP", out, length);
    }
    return sysctl(mib, count, out, length, new_value, new_length);
}

__attribute__((constructor)) static void audio_identity_init(void)
{
    TRACE("annibale: audio identity: constructor entered\n");
    product_key = CFStringCreateWithCString(0, "ProductType", 0x08000100);
    board_key = CFStringCreateWithCString(0, "HWModelStr", 0x08000100);
    product_alias = CFStringCreateWithCString(0, "h9jDsbgj7xIVeIQ8S3/X3Q", 0x08000100);
    board_alias = CFStringCreateWithCString(0, "/YYygAofPDbhrwToVsXdeA", 0x08000100);
    marketing_key = CFStringCreateWithCString(0, "marketing-name", 0x08000100);
    marketing_alias = CFStringCreateWithCString(0, "Z/dqyWS6OZTRy10UcmUAhw", 0x08000100);
    acoustic_key = CFStringCreateWithCString(0, "AcousticID", 0x08000100);
    acoustic_dt_key = CFStringCreateWithCString(0, "acoustic-id", 0x08000100);
    acoustic_alias = CFStringCreateWithCString(0, "XWAyufZ2SrclH9F9EDmBKw", 0x08000100);
    marketing = CFStringCreateWithCString(0, "iPhone 15 Pro Max", 0x08000100);
    product = CFStringCreateWithCString(0, "iPhone16,2", 0x08000100);
    board = CFStringCreateWithCString(0, "D84AP", 0x08000100);
    const char *name = getprogname();
    audio_process = name && (!strcmp(name, "audiomxd") || !strcmp(name, "mg_test"));
    if (audio_process) TRACE("annibale: audio config: donor AcousticID 8023 enabled\n");
    TRACE("annibale: audio identity: iPhone16,2 / D84AP / MG 0xaf4ede83 ready\n");
}

__attribute__((used, section("__DATA,__interpose")))
static const struct { const void *ours, *original; } hooks[] = {
    {audio_MGCopyAnswer, MGCopyAnswer},
    {audio_MGCopyAnswerWithError, MGCopyAnswerWithError},
    {audio_MGCopyMultipleAnswers, MGCopyMultipleAnswers},
    {audio_MGGetSInt32Answer, MGGetSInt32Answer},
    {audio_MGGetStringAnswer, MGGetStringAnswer},
    {audio_MGGetProductType, MGGetProductType},
    {audio_sysctlbyname, sysctlbyname},
    {audio_sysctl, sysctl},
    {audio_IORegistryEntryFromPath, IORegistryEntryFromPath},
    {audio_IORegistryEntryCreateCFProperty, IORegistryEntryCreateCFProperty},
    {audio_IORegistryEntrySearchCFProperty, IORegistryEntrySearchCFProperty},
};
