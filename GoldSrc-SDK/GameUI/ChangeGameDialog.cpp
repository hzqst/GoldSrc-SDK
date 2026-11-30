//========= Copyright © 1996-2002, Valve LLC, All rights reserved. ============
//
// Purpose: 
//
// $NoKeywords: $
//=============================================================================

#include "ChangeGameDialog.h"

#include "GameUI_Interface.h"
#include "ModInfo.h"
#include "StringUtils.h"

#include "ListPanel.h"
#include "wrect.h"
#include "cl_dll.h"
#include "filesystem.h"
#include "vgui/KeyValues.h"
#include "vgui_controls/Controls.h"
#include "../external/steamworks/isteamapps.h"

#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#ifndef _WIN32
#include <strings.h>
#define stricmp strcasecmp
#endif

CChangeGameDialog::CChangeGameDialog( vgui2::Panel* parent ) : Frame( parent, "ChangeGameDialog", true, false )
{
	SetSize( GetProportionalScaledValue( 400 ), GetProportionalScaledValue( 340 ) );
	SetMinimumSize( GetProportionalScaledValue( 400 ), GetProportionalScaledValue( 340 ) );
	SetTitle( "#GameUI_ChangeGame", true );

	m_pModList = new vgui2::ListPanel( this, "ModList" );
	m_pModList->SetEmptyListText( "#GameUI_NoOtherGamesAvailable" );
	m_pModList->AddColumnHeader( 0, "ModName", "#GameUI_Game", GetProportionalScaledValue( 128 ), 0 );

	SetCloseSound( "sound/UI/launch_dnmenu1.wav" );
	LoadModList();
	LoadControlSettings( "Resource/ChangeGameDialog.res", NULL );

	// if there's a mod in the list, select the first one
	if ( m_pModList->GetItemCount() > 0 )
		m_pModList->SetSingleSelectedItem( m_pModList->GetItemIDFromRow( 0 ) );
}

//-----------------------------------------------------------------------------
// Purpose: Destructor
//-----------------------------------------------------------------------------
CChangeGameDialog::~CChangeGameDialog()
{
}

// Game directories are searched in the base directory, which the engine adds as "BASE"
#define CHANGE_GAME_SEARCH_PATH_ID "BASE"
// Room for a directory name of the base directory and the liblist.gam inside it
#define CHANGE_GAME_MAX_PATH 512

static bool IsGameDirOverlaySuffix( const char* suffix )
{
	static const char* const suffixes[] = {
		"hd", "addon", "lv", "downloads",
		"english", "french", "german", "italian", "spanish", "russian",
		"korean", "schinese", "tchinese", "japanese", "thai", "portuguese", "polish",
	};
	for ( const char* knownSuffix : suffixes )
	{
		if ( !stricmp( suffix, knownSuffix ) )
			return true;
	}

	const char* language = SteamApps() ? SteamApps()->GetCurrentGameLanguage() : NULL;
	return language && !stricmp( suffix, language );
}

//-----------------------------------------------------------------------------
// Purpose: Returns whether dirName is <mod>_<suffix> for a mod in the same
//			directory, such as <mod>_hd, <mod>_addon, <mod>_lv, <mod>_downloads
//			or <mod>_<language>. The engine mounts these over <mod> as extra
//			search paths; they are not games of their own even when they carry
//			a liblist.gam
//-----------------------------------------------------------------------------
static bool IsGameDirOverlay( const char* dirName )
{
	const char* separator = strrchr( dirName, '_' );
	if ( !separator || separator == dirName || !IsGameDirOverlaySuffix( separator + 1 ) )
		return false;

	char szBaseLiblist[CHANGE_GAME_MAX_PATH];
	if ( !UTIL_FormatString( szBaseLiblist, sizeof( szBaseLiblist ), "%.*s/liblist.gam", (int)( separator - dirName ), dirName ) )
		return false;

	FileHandle_t file = vgui2::filesystem()->Open( szBaseLiblist, "rb", CHANGE_GAME_SEARCH_PATH_ID );
	if ( !file )
		return false;

	vgui2::filesystem()->Close( file );
	return true;
}

//-----------------------------------------------------------------------------
// Purpose: Fills the mod list
//-----------------------------------------------------------------------------
void CChangeGameDialog::LoadModList()
{
	// look for third party games
	FileFindHandle_t handle;
	const char* name = vgui2::filesystem()->FindFirst( "*", &handle, CHANGE_GAME_SEARCH_PATH_ID );
	if ( !name )
		return;

	while ( name )
	{
		// The directory name goes into _setgamedir unquoted, so names that could add commands are not listed
		if ( name[0] != '.' && vgui2::filesystem()->FindIsDirectory( handle ) &&
			UTIL_IsUnquotedCommandArgument( name ) && !IsGameDirOverlay( name ) )
		{
			AddMod( name );
		}
		name = vgui2::filesystem()->FindNext( handle );
	}
	vgui2::filesystem()->FindClose( handle );
}

//-----------------------------------------------------------------------------
// Purpose: Adds the game in dirName when its liblist.gam names a game other
//			than the running one
//-----------------------------------------------------------------------------
void CChangeGameDialog::AddMod( const char* dirName )
{
	char szLiblist[CHANGE_GAME_MAX_PATH];
	if ( !UTIL_FormatString( szLiblist, sizeof( szLiblist ), "%s/liblist.gam", dirName ) )
		return;

	FileHandle_t file = vgui2::filesystem()->Open( szLiblist, "rb", CHANGE_GAME_SEARCH_PATH_ID );
	if ( !file )
		return;

	unsigned int size = vgui2::filesystem()->Size( file );
	char* buf = size < INT_MAX ? (char*)malloc( size + 1 ) : NULL;
	if ( buf && vgui2::filesystem()->Read( buf, (int)size, file ) == (int)size )
	{
		buf[size] = 0;

		CModInfo modInfo;
		modInfo.LoadGameInfoFromBuffer( buf, size );

		if ( stricmp( modInfo.GetGameDescription(), ModInfo()->GetGameDescription() ) )
		{
			// Add the game directory.
			char szModDir[CHANGE_GAME_MAX_PATH];
			UTIL_CopyString( szModDir, sizeof( szModDir ), dirName );
#ifdef _WIN32
			// Directory names are case-insensitive only on Windows
			strlwr( szModDir );
#endif
			KeyValues* itemData = new KeyValues( "Mod" );
			itemData->SetString( "ModName", modInfo.GetGameDescription() );
			itemData->SetString( "ModDir", szModDir );
			m_pModList->AddItem( itemData, 0, false, false );
			itemData->deleteThis();
		}
	}

	free( buf );
	vgui2::filesystem()->Close( file );
}

//-----------------------------------------------------------------------------
// Purpose: 
//-----------------------------------------------------------------------------
void CChangeGameDialog::OnCommand( const char* command )
{
	if ( !stricmp( command, "OK" ) )
	{
		if ( m_pModList->GetSelectedItemsCount() > 0 )
		{
			KeyValues* kv = m_pModList->GetItem( m_pModList->GetSelectedItem( 0 ) );
			if ( kv )
			{
				// change the game dir and restart the engine
				char szCmd[256];
				const char* modDir = kv->GetString( "ModDir", "" );
				if ( !UTIL_IsUnquotedCommandArgument( modDir ) || !UTIL_FormatString( szCmd, sizeof( szCmd ), "_setgamedir %s\n", modDir ) )
					return;
				engine->pfnClientCmd( szCmd );

				// Force restart of entire engine
				engine->pfnClientCmd( "_restart\n" );
			}
		}
	}
	else if ( !stricmp( command, "Cancel" ) )
	{
		Close();
	}
	else
	{
		BaseClass::OnCommand( command );
	}
}

//-----------------------------------------------------------------------------
// Purpose: 
//-----------------------------------------------------------------------------
void CChangeGameDialog::OnClose()
{
	BaseClass::OnClose();
	MarkForDeletion();
}
