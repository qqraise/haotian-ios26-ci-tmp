/* Only the haotian read-only gauge path calls these helpers. The bit edges
 * remain the existing 5 us busy waits. Longer waits run in battery_thread,
 * with interrupts enabled and without holding pmic_glink_lock/SPMI locks.
 * Absolute deadlines bound the requested waits; scheduler latency may exceed
 * them. This is a scheduling mitigation, not proof of the watchdog cause.
 */
static void
haotian_battery_sleep_until(uint64_t deadline)
{
	static char wait_event;
	while (mach_absolute_time() < deadline) {
		assert_wait_deadline((event_t)&wait_event, THREAD_UNINT, deadline);
		thread_block(THREAD_CONTINUE_NULL);
	}
}

static void
haotian_battery_sleep_ms(uint32_t milliseconds)
{
	uint64_t deadline;
	clock_interval_to_deadline(milliseconds, NSEC_PER_MSEC, &deadline);
	haotian_battery_sleep_until(deadline);
}

static bool
haotian_battery_clock_high(void)
{
	uint64_t deadline, spin_until;
	line(SCL, true);
	/* Preserve the gauge's documented 40.08 ms stretching allowance, with
	 * the same 50 ms total budget. Poll briefly, then yield in 1 ms slices.
	 * SCL stays released; a slave releasing it between polls is not an edge
	 * we need to synthesize. Sample SDA only after observing SCL high.
	 */
	clock_interval_to_deadline(50, NSEC_PER_MSEC, &deadline);
	clock_interval_to_deadline(50, NSEC_PER_USEC, &spin_until);
	for (;;) {
		uint64_t now = mach_absolute_time();
		if (now >= deadline) break;
		if (rd(SCL, 4) & 1) return true;
		if (now < spin_until) {
			pause_bus();
		} else {
			uint64_t next;
			clock_interval_to_deadline(1, NSEC_PER_MSEC, &next);
			haotian_battery_sleep_until(next < deadline ? next : deadline);
		}
	}
	bus_ok = false;
	return false;
}
