// SPDX-License-Identifier: GPL-2.0-only
#include <assert.h>
#include <stdbool.h>
#include <string.h>
#include "hid-duet7-map.h"

int main(void)
{
	unsigned char data[650] = {0};
	const unsigned char end[] = {0xff, 0, 0x75, 8, 0x96, 0};

	_Static_assert(DUET7_MAP_SIZE == sizeof(data), "unexpected map size");
	memcpy(data + 506, end, sizeof(end));
	assert(duet7_map_truncated(0x17ef, 0x60f8, data, 512));
	assert(!duet7_map_truncated(0x17ef, 0x60f8, NULL, 512));
	assert(!duet7_map_truncated(0x17ef, 0x60f8, data, 511));
	assert(!duet7_map_truncated(0x17ef, 0x60f9, data, 512));
	assert(!duet7_map_truncated(0x17ee, 0x60f8, data, 512));
	for (unsigned i = 506; i < 512; i++) {
		data[i] ^= 1;
		assert(!duet7_map_truncated(0x17ef, 0x60f8, data, 512));
		data[i] ^= 1;
	}
	memcpy(data + 512, duet7_bt_tail, sizeof(duet7_bt_tail));
	assert(!duet7_map_truncated(0x17ef, 0x60f8, data, sizeof(data)));
	assert(data[512] == 1 && data[649] == 0xc0);
	return 0;
}
