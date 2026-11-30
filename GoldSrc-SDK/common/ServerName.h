#pragma once

#include <stddef.h>
#include <string.h>

// Capacity in UTF-8 bytes including the terminator, matching the server browser.
inline constexpr int SERVER_NAME_CAPACITY = 64;

// Copies a null-terminated UTF-8 name up to the last complete character that fits.
// The destination capacity includes the terminator. Returns the bytes copied before it.
inline size_t CopyServerName( char* destination, size_t capacity, const char* source )
{
	if ( !capacity )
		return 0;

	constexpr unsigned char UTF8_CONTINUATION_MASK = 0xC0;
	constexpr unsigned char UTF8_CONTINUATION_BYTE = 0x80;
	size_t length = strlen( source );
	if ( length >= capacity )
	{
		length = capacity - 1;
		while ( length && ( static_cast<unsigned char>( source[length] ) & UTF8_CONTINUATION_MASK ) == UTF8_CONTINUATION_BYTE )
			--length;
	}

	memcpy( destination, source, length );
	destination[length] = 0;
	return length;
}
