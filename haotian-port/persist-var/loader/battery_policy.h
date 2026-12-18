/* Per-run diagnostic control, independent of the kernel's battery= setting.
 * Absent: on SM8750 phones (annibale, haotian) the running kernel owns the ADSP
 * and the gauge, so the loader's EFI battery service stays off, as upstream
 * has it for annibale; elsewhere the original battery=1 rule holds.
 * 0: no loader EFI battery calls/cache export this run.
 * 1: request the loader service independently (diagnostic only on SM8750).
 * No firmware deinitialization is attempted; use a fresh loader per A/B run.
 */
#ifndef HAOTIAN_LOADER_BATTERY_POLICY_H
#define HAOTIAN_LOADER_BATTERY_POLICY_H

static int
loader_battery_parse(const char *arguments, int *mode)
{
	static const char key[] = "loader_battery=";
	int selected = -1;
	if (!arguments || !mode) return 0;
	for (const char *p = arguments; *p;) {
		while (*p == ' ') p++;
		if (!*p) break;
		unsigned n = 0;
		while (key[n] && p[n] && key[n] == p[n]) n++;
		if (!key[n]) {
			if (selected != -1 || (p[n] != '0' && p[n] != '1') ||
			    (p[n + 1] != 0 && p[n + 1] != ' ')) return 0;
			selected = p[n] - '0';
		}
		while (*p && *p != ' ') p++;
	}
	*mode = selected;
	return 1;
}

static int
loader_battery_start_requested(int mode, int kernel_battery, int kernel_owns_charger)
{
	return mode < 0 ? kernel_battery != 0 && !kernel_owns_charger : mode == 1;
}

#endif
