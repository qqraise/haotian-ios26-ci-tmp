/* Minimal XPC stub for com.apple.sleepd.sleepserver.
 * Registers the sleepd MachService so SpringBoard's HKSPSleepStore connection
 * succeeds instead of looping on lookup failure. Every request gets an empty
 * reply carrying an "error" string; nothing is persisted.
 */
typedef void *xpc_object_t;
typedef const void *xpc_type_t;
typedef void *xpc_connection_t;
typedef void *dispatch_queue_t;

extern xpc_type_t xpc_get_type(xpc_object_t);
extern const char _xpc_type_connection[];
extern const char _xpc_type_dictionary[];
extern const char _xpc_type_error[];
extern xpc_connection_t xpc_connection_create_mach_service(const char *, dispatch_queue_t, unsigned long);
extern void xpc_connection_set_event_handler(xpc_connection_t, void (^)(xpc_object_t));
extern void xpc_connection_resume(xpc_connection_t);
extern void xpc_connection_send_message(xpc_connection_t, xpc_object_t);
extern int xpc_connection_get_pid(xpc_connection_t);
extern xpc_object_t xpc_dictionary_create_reply(xpc_object_t);
extern xpc_connection_t xpc_dictionary_get_remote_connection(xpc_object_t);
extern void xpc_dictionary_set_string(xpc_object_t, const char *, const char *);
extern char *xpc_copy_description(xpc_object_t);
extern void xpc_release(xpc_object_t);
extern void free(void *);
extern int dprintf(int, const char *, ...);
extern int pause(void);
extern void dispatch_main(void);

#define XPC_TYPE_CONNECTION ((xpc_type_t)&_xpc_type_connection)
#define XPC_TYPE_DICTIONARY ((xpc_type_t)&_xpc_type_dictionary)
#define XPC_TYPE_ERROR      ((xpc_type_t)&_xpc_type_error)
#define XPC_CONNECTION_MACH_SERVICE_LISTENER 1UL

static void
handle_request(xpc_object_t message)
{
    char *desc = xpc_copy_description(message);
    dprintf(1, "sleepd-stub: request %s\n", desc ? desc : "(null)");
    if (desc) {
        free(desc);
    }
    xpc_object_t reply = xpc_dictionary_create_reply(message);
    if (reply != 0) {
        xpc_dictionary_set_string(reply, "error", "sleepd-stub: unavailable");
        xpc_connection_t remote = xpc_dictionary_get_remote_connection(message);
        if (remote != 0) {
            xpc_connection_send_message(remote, reply);
        }
        xpc_release(reply);
    }
}

static void
connection_event(xpc_object_t event)
{
    xpc_type_t type = xpc_get_type(event);
    if (type == XPC_TYPE_DICTIONARY) {
        handle_request(event);
    } else if (type == XPC_TYPE_ERROR) {
        char *desc = xpc_copy_description(event);
        dprintf(1, "sleepd-stub: connection error %s\n", desc ? desc : "(null)");
        if (desc) {
            free(desc);
        }
    }
}

static void
listener_event(xpc_object_t event)
{
    xpc_type_t type = xpc_get_type(event);
    if (type == XPC_TYPE_CONNECTION) {
        xpc_connection_t connection = (xpc_connection_t)event;
        dprintf(1, "sleepd-stub: new connection pid %d\n", xpc_connection_get_pid(connection));
        xpc_connection_set_event_handler(connection, ^(xpc_object_t message) {
            connection_event(message);
        });
        xpc_connection_resume(connection);
    } else if (type == XPC_TYPE_ERROR) {
        char *desc = xpc_copy_description(event);
        dprintf(1, "sleepd-stub: listener error %s\n", desc ? desc : "(null)");
        if (desc) {
            free(desc);
        }
    }
}

static void
sleepd_stub_main(void)
{
    dprintf(1, "sleepd-stub: starting, service com.apple.sleepd.sleepserver\n");
    xpc_connection_t listener = xpc_connection_create_mach_service("com.apple.sleepd.sleepserver", 0, XPC_CONNECTION_MACH_SERVICE_LISTENER);
    if (listener == 0) {
        dprintf(1, "sleepd-stub: create_mach_service failed\n");
        for (;;) {
            pause();
        }
    }
    xpc_connection_set_event_handler(listener, ^(xpc_object_t event) {
        listener_event(event);
    });
    xpc_connection_resume(listener);
    dprintf(1, "sleepd-stub: listening\n");
    dispatch_main();
}

__attribute__((used, noreturn)) void
stub_start(void)
{
    sleepd_stub_main();
    for (;;) {
        pause();
    }
}

__attribute__((naked, used)) void
_start(void)
{
    __asm__ volatile("b _stub_start");
}
