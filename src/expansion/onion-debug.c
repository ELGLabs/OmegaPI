/* SPDX-License-Identifier: AGPL-3.0-only
 * OnionIoT i2c-exp-driver. Adapted for OmegaPI, December 2026. See README.md. */
#include <onion-debug.h>
int onionVerbosityLevel = ONION_VERBOSITY_NONE;


void onionSetVerbosity (int verbosityLevel)
{
	onionVerbosityLevel 	= verbosityLevel;
}

int onionGetVerbosity ()
{
	return (onionVerbosityLevel);
}

void onionPrint (int severity, const char* msg, ...)
{
	va_list 	argptr;

	if (onionVerbosityLevel >= severity) {
		va_start(argptr, msg);
		vfprintf(stderr, msg, argptr);
		va_end(argptr);
	}
}
