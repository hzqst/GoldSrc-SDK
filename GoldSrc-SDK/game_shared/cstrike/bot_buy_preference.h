#ifndef BOT_BUY_PREFERENCE_H
#define BOT_BUY_PREFERENCE_H

#include "weapontype.h"

// Decisions of the bot buy state, kept free of engine state so tests/BotBuy can drive them directly.
//
// Each weapon preference fills one of two slots: the primary slot (primary weapons and the shield)
// or the pistol slot. Preferences of the same slot are fallbacks in priority order, so once a bot
// owns one of them the remaining preferences of that slot are skipped. The other slot is still tried,
// which lets "shield, deagle" or "m4a1, deagle" buy both weapons.

// Purchase attempts per preference before falling back to the next one
const int BOT_BUY_PREFERENCE_ATTEMPTS = 2;

struct BotBuyPreference
{
	int		weaponId;
	int		weaponClass;	///< WeaponIDToWeaponClass( weaponId )
	bool	allowed;		///< the bot_allow_* cvars permit buying it
};

struct BotBuyInventory
{
	bool	hasShield;
	int		primaryWeaponId;	///< WEAPON_NONE when the primary slot is empty
	int		pistolWeaponId;		///< WEAPON_NONE when the pistol slot is empty
};

struct BotBuyPreferenceState
{
	int		index;			///< current preference
	int		attempts;		///< purchase attempts of the current preference
	bool	primaryOwned;	///< a primary slot preference is owned
	bool	pistolOwned;	///< a pistol slot preference is owned
};

enum class BotBuyPreferenceStep
{
	Buy,		///< buy the preference at state.index
	Wait,		///< gave up on a preference, try the next one on the next update
	Continue	///< preferences are done or not allowed, continue with the regular purchases
};

struct BotBuySecondaryPlan
{
	bool	buyRandomPistol;
	bool	buySecondaryAmmo;
};

inline BotBuyPreferenceState MakeBotBuyPreferenceState( void )
{
	BotBuyPreferenceState state = { 0, 0, false, false };
	return state;
}

/**
 * Return true if the preference fills the pistol slot.
 * The weapon class table lists the shield as a pistol, but the shield takes the primary slot.
 */
inline bool IsBotPistolPreference( int weaponId, int weaponClass )
{
	return weaponId != WEAPON_SHIELDGUN && weaponClass == WEAPONCLASS_PISTOL;
}

inline bool IsBotBuyPreferenceOwned( const BotBuyPreference& preference, const BotBuyInventory& inventory )
{
	if ( preference.weaponId == WEAPON_SHIELDGUN )
		return inventory.hasShield;
	if ( IsBotPistolPreference( preference.weaponId, preference.weaponClass ) )
		return inventory.pistolWeaponId == preference.weaponId;
	return inventory.primaryWeaponId == preference.weaponId;
}

/**
 * Advance the preference loop by one update.
 * getPreference( index ) returns the BotBuyPreference of the profile preference at index.
 */
template < typename GetPreference >
BotBuyPreferenceStep UpdateBotBuyPreference( BotBuyPreferenceState& state, int count,
	const BotBuyInventory& inventory, GetPreference getPreference )
{
	while ( state.index < count )
	{
		const BotBuyPreference preference = getPreference( state.index );
		bool& slotOwned = IsBotPistolPreference( preference.weaponId, preference.weaponClass )
			? state.pistolOwned : state.primaryOwned;
		if ( !slotOwned && IsBotBuyPreferenceOwned( preference, inventory ) )
			slotOwned = true;

		// the owned weapon settles the lower priority fallbacks of its slot
		if ( slotOwned )
		{
			++state.index;
			state.attempts = 0;
			continue;
		}

		if ( state.attempts >= BOT_BUY_PREFERENCE_ATTEMPTS )
		{
			++state.index;
			state.attempts = 0;
			return BotBuyPreferenceStep::Wait;
		}

		++state.attempts;
		return preference.allowed ? BotBuyPreferenceStep::Buy : BotBuyPreferenceStep::Continue;
	}
	return BotBuyPreferenceStep::Continue;
}

/**
 * A pistol preference replaces the random pistol, but the owned pistol still gets its ammo.
 */
inline BotBuySecondaryPlan GetBotBuySecondaryPlan( bool allowPistols, bool buyPistol, bool hasPistolPreference )
{
	BotBuySecondaryPlan plan;
	plan.buyRandomPistol = allowPistols && buyPistol && !hasPistolPreference;
	plan.buySecondaryAmmo = allowPistols;
	return plan;
}

#endif
