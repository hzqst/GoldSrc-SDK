#pragma once

#include <cfloat>
#include <cstdlib>

namespace SpectatorOverview
{
constexpr float DefaultZoom = 1.0f;
constexpr float HalfMapSize = 4096.0f;

inline float ValidZoomOrDefault( double zoom )
{
	// The overview draws the full map width at this zoom, the camera uses half of it.
	constexpr float minZoom = ( 2.0f * HalfMapSize ) / FLT_MAX;
	return zoom >= minZoom && zoom <= FLT_MAX ? static_cast<float>( zoom ) : DefaultZoom;
}

inline float ParseZoom( const char *token )
{
	char *end;
	const double zoom = std::strtod( token, &end );
	return *end == '\0' ? ValidZoomOrDefault( zoom ) : DefaultZoom;
}

inline float ParseCoordinate( const char *token )
{
	char *end;
	const double value = std::strtod( token, &end );
	return *end == '\0' && value >= -FLT_MAX && value <= FLT_MAX ? static_cast<float>( value ) : 0.0f;
}

inline float CameraDistance( float zoom )
{
	return HalfMapSize / ValidZoomOrDefault( zoom );
}
}
