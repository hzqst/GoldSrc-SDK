#include <cassert>
#include <set>
#include <vector>

#include "game_shared/cstrike/bot_buy_preference.h"

// Upper bound of buy state updates in one simulated round, well above what any scenario needs
constexpr int MaxUpdates = 64;

static BotBuyPreference Preference(int weaponId, WeaponClassType weaponClass)
{
    return BotBuyPreference{weaponId, weaponClass, true};
}

static const BotBuyPreference Shield = Preference(WEAPON_SHIELDGUN, WEAPONCLASS_PISTOL);
static const BotBuyPreference Deagle = Preference(WEAPON_DEAGLE, WEAPONCLASS_PISTOL);
static const BotBuyPreference P228   = Preference(WEAPON_P228, WEAPONCLASS_PISTOL);
static const BotBuyPreference Elite  = Preference(WEAPON_ELITE, WEAPONCLASS_PISTOL);
static const BotBuyPreference M4A1   = Preference(WEAPON_M4A1, WEAPONCLASS_RIFLE);
static const BotBuyPreference MP5    = Preference(WEAPON_MP5N, WEAPONCLASS_SUBMACHINEGUN);

static const BotBuyInventory EmptyInventory{false, WEAPON_NONE, WEAPON_NONE};

// Stands in for the buy commands: a purchase fails for unavailable weapons (money, map restrictions)
// and for elites while holding a shield, which CanBuyThis() rejects
struct Shop
{
    std::set<int> unavailable;
    int           failuresBeforeSuccess = 0;
};

struct Round
{
    std::vector<int>      attempts;
    std::vector<int>      purchases;
    BotBuyInventory       inventory;
    BotBuyPreferenceState state;
};

static void Purchase(const BotBuyPreference& preference, Round& round)
{
    if (preference.weaponId == WEAPON_SHIELDGUN)
    {
        round.inventory.hasShield = true;
    }
    else if (IsBotPistolPreference(preference.weaponId, preference.weaponClass))
    {
        round.inventory.pistolWeaponId = preference.weaponId;
    }
    else
    {
        round.inventory.primaryWeaponId = preference.weaponId;
    }
    round.purchases.push_back(preference.weaponId);
}

static bool CanPurchase(const BotBuyPreference& preference, const Round& round, Shop& shop)
{
    const bool bUnavailable  = shop.unavailable.count(preference.weaponId) != 0;
    const bool bShieldElites = preference.weaponId == WEAPON_ELITE && round.inventory.hasShield;
    if (bUnavailable || bShieldElites)
        return false;
    if (shop.failuresBeforeSuccess > 0)
    {
        --shop.failuresBeforeSuccess;
        return false;
    }
    return true;
}

// Runs the preference loop the way BuyState::OnUpdate() does until it hands over to the regular purchases
static Round Run(const std::vector<BotBuyPreference>& preferences, const BotBuyInventory& inventory, Shop shop = {})
{
    Round      round{{}, {}, inventory, MakeBotBuyPreferenceState()};
    const auto GetPreference = [&preferences](int index) {
        return preferences.at(index);
    };
    for (int update = 0; update < MaxUpdates; ++update)
    {
        const auto step = UpdateBotBuyPreference(round.state, static_cast<int>(preferences.size()), round.inventory, GetPreference);
        if (step == BotBuyPreferenceStep::Continue)
            return round;
        if (step == BotBuyPreferenceStep::Buy)
        {
            const BotBuyPreference& preference = preferences.at(round.state.index);
            round.attempts.push_back(preference.weaponId);
            if (CanPurchase(preference, round, shop))
                Purchase(preference, round);
        }
    }
    assert(!"the preference loop did not finish");
    return round;
}

static void TestShieldThenPistol()
{
    const Round round = Run({Shield, Deagle}, EmptyInventory);
    assert((std::vector<int>{WEAPON_SHIELDGUN, WEAPON_DEAGLE}) == round.purchases);
    assert(round.inventory.hasShield);
    assert(WEAPON_DEAGLE == round.inventory.pistolWeaponId);
}

static void TestOwnedPistolSettlesPistolFallbacks()
{
    const Round round = Run({Shield, Deagle, P228}, EmptyInventory);
    assert((std::vector<int>{WEAPON_SHIELDGUN, WEAPON_DEAGLE}) == round.attempts);
}

static void TestUnavailablePistolFallsBack()
{
    Shop shop;
    shop.unavailable.insert(WEAPON_DEAGLE);
    const Round round = Run({Shield, Deagle, P228}, EmptyInventory, shop);
    assert((std::vector<int>{WEAPON_SHIELDGUN, WEAPON_DEAGLE, WEAPON_DEAGLE, WEAPON_P228}) == round.attempts);
    assert(WEAPON_P228 == round.inventory.pistolWeaponId);
}

static void TestShieldRejectsElites()
{
    const Round round = Run({Shield, Elite, P228}, EmptyInventory);
    assert((std::vector<int>{WEAPON_SHIELDGUN, WEAPON_ELITE, WEAPON_ELITE, WEAPON_P228}) == round.attempts);
    assert((std::vector<int>{WEAPON_SHIELDGUN, WEAPON_P228}) == round.purchases);
}

static void TestPrimaryThenPistol()
{
    const Round round = Run({M4A1, Deagle}, EmptyInventory);
    assert((std::vector<int>{WEAPON_M4A1, WEAPON_DEAGLE}) == round.purchases);
}

static void TestPistolThenShield()
{
    const Round round = Run({Deagle, Shield}, EmptyInventory);
    assert((std::vector<int>{WEAPON_DEAGLE, WEAPON_SHIELDGUN}) == round.purchases);
}

static void TestOwnedPrimarySettlesPrimaryFallbacks()
{
    const Round round = Run({M4A1, MP5, Shield}, EmptyInventory);
    assert((std::vector<int>{WEAPON_M4A1}) == round.attempts);
}

static void TestUnavailablePrimaryFallsBack()
{
    Shop shop;
    shop.unavailable.insert(WEAPON_M4A1);
    const Round round = Run({M4A1, MP5}, EmptyInventory, shop);
    assert((std::vector<int>{WEAPON_M4A1, WEAPON_M4A1, WEAPON_MP5N}) == round.attempts);
    assert(WEAPON_MP5N == round.inventory.primaryWeaponId);
}

static void TestAlreadyOwnedWeaponsNeedNoPurchase()
{
    const BotBuyInventory inventory{true, WEAPON_NONE, WEAPON_DEAGLE};
    const Round           round = Run({Shield, Deagle}, inventory);
    assert(round.attempts.empty());
}

static void TestPurchaseOnLastAttemptIsOwned()
{
    // the last attempt succeeds, the next update must see the weapon instead of falling back to P228
    Shop shop;
    shop.failuresBeforeSuccess = BOT_BUY_PREFERENCE_ATTEMPTS - 1;
    const Round round          = Run({Deagle, P228}, EmptyInventory, shop);
    assert((std::vector<int>{WEAPON_DEAGLE, WEAPON_DEAGLE}) == round.attempts);
    assert(WEAPON_DEAGLE == round.inventory.pistolWeaponId);
}

static void TestDisallowedPreferenceContinuesThenWaits()
{
    BotBuyPreference disallowed = Deagle;
    disallowed.allowed          = false;
    const std::vector<BotBuyPreference> preferences{disallowed, P228};
    const auto                          GetPreference = [&preferences](int index) {
        return preferences.at(index);
    };
    const int             count = static_cast<int>(preferences.size());
    BotBuyPreferenceState state = MakeBotBuyPreferenceState();
    for (int attempt = 0; attempt < BOT_BUY_PREFERENCE_ATTEMPTS; ++attempt)
    {
        assert(BotBuyPreferenceStep::Continue == UpdateBotBuyPreference(state, count, EmptyInventory, GetPreference));
        assert(0 == state.index);
    }
    assert(BotBuyPreferenceStep::Wait == UpdateBotBuyPreference(state, count, EmptyInventory, GetPreference));
    assert(1 == state.index);
    assert(BotBuyPreferenceStep::Buy == UpdateBotBuyPreference(state, count, EmptyInventory, GetPreference));
}

static void TestNoPreferencesContinue()
{
    const std::vector<BotBuyPreference> preferences;
    const Round                         round = Run(preferences, EmptyInventory);
    assert(round.attempts.empty());
}

static void TestPistolPreference()
{
    assert(!IsBotPistolPreference(WEAPON_SHIELDGUN, WEAPONCLASS_PISTOL));
    assert(IsBotPistolPreference(WEAPON_DEAGLE, WEAPONCLASS_PISTOL));
    assert(!IsBotPistolPreference(WEAPON_M4A1, WEAPONCLASS_RIFLE));
}

static void TestSecondaryPlan()
{
    const BotBuySecondaryPlan random = GetBotBuySecondaryPlan(true, true, false);
    assert(random.buyRandomPistol && random.buySecondaryAmmo);

    const BotBuySecondaryPlan preferred = GetBotBuySecondaryPlan(true, true, true);
    assert(!preferred.buyRandomPistol && preferred.buySecondaryAmmo);

    const BotBuySecondaryPlan noRandom = GetBotBuySecondaryPlan(true, false, false);
    assert(!noRandom.buyRandomPistol && noRandom.buySecondaryAmmo);

    const BotBuySecondaryPlan disallowed = GetBotBuySecondaryPlan(false, true, false);
    assert(!disallowed.buyRandomPistol && !disallowed.buySecondaryAmmo);
}

int main()
{
    TestShieldThenPistol();
    TestOwnedPistolSettlesPistolFallbacks();
    TestUnavailablePistolFallsBack();
    TestShieldRejectsElites();
    TestPrimaryThenPistol();
    TestPistolThenShield();
    TestOwnedPrimarySettlesPrimaryFallbacks();
    TestUnavailablePrimaryFallsBack();
    TestAlreadyOwnedWeaponsNeedNoPurchase();
    TestPurchaseOnLastAttemptIsOwned();
    TestDisallowedPreferenceContinuesThenWaits();
    TestNoPreferencesContinue();
    TestPistolPreference();
    TestSecondaryPlan();
    return 0;
}
