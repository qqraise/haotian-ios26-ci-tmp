/* One temporary read-only bind mount before launchd loads the audio plugins.
 * Freestanding Darwin/arm64: no SDK libraries, patching or persistent writes.
 * Exec this as PID 1 from the root init script, after /annibale is rebound.
 * bindfs already permits PID 1 in this kernel. After mounting, hand PID 1
 * directly to the original launchd with the same environment as init uses.
 */
typedef unsigned long word;
static word call4(word number, word a, word b, word c, word d)
{
    register word x0 __asm__("x0") = a;
    register word x1 __asm__("x1") = b;
    register word x2 __asm__("x2") = c;
    register word x3 __asm__("x3") = d;
    register word x16 __asm__("x16") = number;
    word failed;
    __asm__ volatile("svc #0x80\n\tcset %1, cs"
        : "+r"(x0), "=&r"(failed), "+r"(x1), "+r"(x2), "+r"(x3), "+r"(x16)
        :
        : "cc", "memory");
    return failed ? 0 - x0 : x0;
}

__attribute__((used, noreturn)) void audio_mount_main(void)
{
    static const char type[] = "bindfs";
    static const char source[] = "/annibale/hal";
    static const char target[] = "/System/Library/Audio/Plug-Ins/HAL";
    static const char good[] = "haotian-audio: HAL restricted to AnnibaleAudio.driver (read-only RAM mount)\n";
    static const char bad[] = "haotian-audio: HAL restriction mount FAILED\n";
    static const char wrong[] = "haotian-audio: HAL mount helper must be exec'd as PID 1\n";
    if (call4(20, 0, 0, 0, 0) != 1) { /* SYS_getpid */
        (void)call4(4, 1, (word)wrong, sizeof(wrong) - 1, 0);
        (void)call4(1, 1, 0, 0, 0);
        __builtin_trap();
    }
    /* Darwin SYS_mount=167, MNT_RDONLY=1. bindfs takes a source path as data. */
    word result = call4(167, (word)type, (word)target, 1, (word)source);
    const char *message = result == 0 ? good : bad;
    word bytes = result == 0 ? sizeof(good) - 1 : sizeof(bad) - 1;
    (void)call4(4, 1, (word)message, bytes, 0); /* SYS_write */
    static const char launchd[] = "/sbin/launchd";
    static const char launchd_ios[] = "/sbin/launchd.ios";
    static const char path[] = "PATH=/var/jb/usr/bin:/var/jb/bin:/var/jb/usr/sbin:/var/jb/sbin:/bin:/sbin:/usr/bin:/usr/sbin";
    static const char home[] = "HOME=/var/mobile";
    static const char term[] = "TERM=dumb";
    const char *arguments[] = { launchd_ios, (void *)0 };
    const char *environment[] = { path, home, term, (void *)0 };
    /* Prepared system images retain Apple's binary at launchd.ios and use
     * launchd for stage0. Untouched flash roots use launchd itself. This is
     * init's same selection rule; fall back only when launchd.ios is absent. */
    word exec_error = call4(59, (word)launchd_ios, (word)arguments, (word)environment, 0);
    if (exec_error == (word)-2) { /* ENOENT */
        arguments[0] = launchd;
        (void)call4(59, (word)launchd, (word)arguments, (word)environment, 0);
    }
    static const char failed_exec[] = "haotian-audio: launchd exec FAILED\n";
    (void)call4(4, 1, (word)failed_exec, sizeof(failed_exec) - 1, 0);
    (void)call4(1, 1, 0, 0, 0); /* SYS_exit: only if execve failed */
    __builtin_trap();
}

__attribute__((naked, used)) void _start(void)
{
    __asm__ volatile("b _audio_mount_main");
}
