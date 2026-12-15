/*
 * annibale-keepawake: injected into SpringBoard, resets the global idle timer every 5 s so the
 * display never auto-dims/locks. On this port the display-off path resets the phone within a few
 * seconds; keeping the idle timer fresh avoids it. No headers: only the runtime symbols used.
 */
typedef struct objc_class *Class;
typedef struct objc_object *id;
typedef struct objc_selector *SEL;

extern Class objc_getClass(const char *name);
extern const char *getprogname(void);
extern int strcmp(const char *a, const char *b);
extern void *dispatch_get_main_queue(void);
extern unsigned long long dispatch_time(unsigned long long when, long long delta);
extern void dispatch_after_f(unsigned long long when, void *queue, void *context, void (*work)(void *));
extern void *CFStringCreateWithCString(void *alloc, const char *cStr, unsigned int encoding);
extern void CFRelease(void *cf);

static void keepawake_tick(void *context);

static void
keepawake_reset(void)
{
    Class cls = objc_getClass("SBIdleTimerGlobalCoordinator");
    id coord;
    void *reason;

    if (!cls) {
        return;
    }
    coord = [(id)cls sharedInstanceIfExists];
    if (!coord) {
        return;
    }
    reason = CFStringCreateWithCString(0, "annibale-keepawake", 0x08000100u /* UTF-8 */);
    if (!reason) {
        return;
    }
    [(id)coord resetIdleTimerForReason:(id)reason];
    CFRelease(reason);
}

static void
keepawake_tick(void *context)
{
    (void)context;
    keepawake_reset();
    dispatch_after_f(dispatch_time(0, 5000000000LL), dispatch_get_main_queue(), 0, keepawake_tick);
}

__attribute__((constructor)) static void
keepawake_init(void)
{
    const char *prog = getprogname();

    if (!prog || strcmp(prog, "SpringBoard") != 0) {
        return;
    }
    dispatch_after_f(dispatch_time(0, 3000000000LL), dispatch_get_main_queue(), 0, keepawake_tick);
}
