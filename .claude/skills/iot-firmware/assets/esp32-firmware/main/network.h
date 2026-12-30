#pragma once

/* Starts the configured network and returns at once: sampling must not wait for an address, or an outage at boot
 * would lose readings without a trace. Does nothing when the network is "none". */
void network_start(void);
