#include <array>
#include <cassert>
#include <limits>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <memory>
#include <string>
#include "spectator_overview.h"

#ifdef _WIN32
#define stricmp _stricmp
#else
#include <strings.h>
#define stricmp strcasecmp
#endif

using vec3_t = std::array<float, 3>;
constexpr int OVERVIEW_MAX_LAYERS = 1;
struct SCREENINFO { int iSize, iWidth; };
struct CHudSpectator
{
	struct
	{
		char map[256], layersImages[OVERVIEW_MAX_LAYERS][256];
		int insetWindowX, insetWindowY, insetWindowWidth, insetWindowHeight, layers, rotated;
		float zoom, layersHeights[OVERVIEW_MAX_LAYERS];
		vec3_t origin;
	} m_OverviewData;
	vec3_t m_mapOrigin;
	float m_mapZoom;
	bool ParseOverviewFile();
#ifdef GEARBOX
	vec3_t m_mapAngles;
	void GetMapPosition( float *position );
#endif
};
static struct { CHudSpectator m_Spectator; } gHUD;

static struct
{
	std::string file;
#ifdef GEARBOX
	void pfnAngleVectors( vec3_t, vec3_t &forward, void *, void * ) { forward = {1, 0, 0}; }
#endif
	const char *pfnGetLevelName() { return "maps/example.bsp"; }
	void pfnGetScreenInfo( SCREENINFO *info ) { info->iWidth = 640; }
	char *COM_LoadFile( const char *, int, int * ) { return file.empty() ? nullptr : file.data(); }
	void COM_FreeFile( void *buffer ) { assert( buffer == file.data() ); }
	char *COM_ParseFile( const char *cursor, char *token )
	{
		while ( *cursor == ' ' )
			++cursor;
		if ( !*cursor )
			return nullptr;
		while ( *cursor && *cursor != ' ' )
			*token++ = *cursor++;
		*token = 0;
		return const_cast<char *>( cursor );
	}
	void Con_Printf( const char *, ... ) {}
	void Con_DPrintf( const char *, ... ) {}
} gEngfuncs;

// A unit forward vector makes the camera distance observable along X.
static void AngleVectors( float *, vec3_t &forward, void *, void * ) { forward = {1, 0, 0}; }
static void VectorNormalize( vec3_t & ) {}
static void VectorCopy( float *src, float *dst ) { std::memcpy( dst, src, 3 * sizeof(float) ); }
static void VectorMA( vec3_t start, float scale, vec3_t direction, float *out )
{
	for ( int i = 0; i < 3; ++i )
		out[i] = start[i] + scale * direction[i];
}

#ifdef GEARBOX
static void VectorScale( vec3_t src, float scale, vec3_t &out )
{
	for ( int i = 0; i < 3; ++i )
		out[i] = src[i] * scale;
}
#endif

#include "overview.inc"

static void CheckDefaultCamera()
{
	float origin[3];
#ifdef GEARBOX
	gHUD.m_Spectator.GetMapPosition( origin );
#else
	float input[3] = {}, angles[3];
	V_GetMapFreePosition( input, origin, angles );
#endif
	assert( -4096.0f == origin[0] );
	assert( 0.0f == origin[1] && 0.0f == origin[2] );
}

static void CheckDefaults()
{
	const auto &spec = gHUD.m_Spectator;
	assert( 1.0f == spec.m_OverviewData.zoom );
	assert( vec3_t{} == spec.m_OverviewData.origin );
	assert( 1.0f == spec.m_mapZoom );
	assert( vec3_t{} == spec.m_mapOrigin );
	CheckDefaultCamera();
}

int main()
{
	auto &spec = gHUD.m_Spectator;
	assert( !spec.ParseOverviewFile() );
	CheckDefaults();

	gEngfuncs.file = "global { zoom 1.5 origin 12 -34 56 }";
	assert( spec.ParseOverviewFile() );
	assert( 1.5f == spec.m_mapZoom );
	assert( (vec3_t{12, -34, 56} == spec.m_mapOrigin) );

	gEngfuncs.file.clear();
	assert( !spec.ParseOverviewFile() );
	CheckDefaults();

	gEngfuncs.file = "global { zoom 2 origin 1 2 3 unknown }";
	assert( !spec.ParseOverviewFile() );
	CheckDefaults();

	for ( const char *zoom : {"0", "-1", "nan", "inf", "1e-38", "1e100", "bad", "2junk"} )
	{
		gEngfuncs.file = std::string( "global { zoom " ) + zoom + " origin nan inf -inf }";
		assert( spec.ParseOverviewFile() );
		CheckDefaults();
	}

	// The camera may be called before a map has initialized the spectator HUD.
	for ( float zoom : {0.0f, -1.0f, std::numeric_limits<float>::quiet_NaN(), std::numeric_limits<float>::infinity()} )
	{
		spec.m_mapZoom = zoom;
		CheckDefaultCamera();
	}
}
