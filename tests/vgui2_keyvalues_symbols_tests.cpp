#include "VGuiKeyValues.h"
#include "vgui_internal.h"

#include <cstring>

namespace vgui2
{
ILocalize* g_pLocalize = nullptr;
}

int main()
{
	CVGuiKeyValues keyValues;
	const HKeySymbol empty = keyValues.GetSymbolForString( "" );
	if ( empty != keyValues.GetSymbolForString( nullptr ) ||
		std::strcmp( "", keyValues.GetStringForSymbol( empty ) ) != 0 )
		return 1;

	const HKeySymbol name = keyValues.GetSymbolForString( "Name" );
	if ( empty == name || name != keyValues.GetSymbolForString( "name" ) ||
		empty != keyValues.GetSymbolForString( nullptr ) )
		return 2;

	return 0;
}
