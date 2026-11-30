#include <cassert>
#include <cmath>
#include <cstdlib>
#include <cstring>
#include <vector>

// cstrike/dlls/extdll.h defines it before including vector.h
typedef float vec_t;

#include "cstrike/dlls/vector.h"

// The parts of the game DLL headers that IsWalkableTraceLineClear() uses
#define DAMAGE_NO  0
#define DAMAGE_YES 1

struct entvars_t
{
    const char* classname;
    float       takedamage;
};

struct edict_t
{
    entvars_t v;
};

struct TraceResult
{
    int      fStartSolid;
    float    flFraction;
    Vector   vecEndPos;
    edict_t* pHit;
};

typedef enum
{
    ignore_monsters      = 1,
    dont_ignore_monsters = 0
} IGNORE_MONSTERS;

static entvars_t* VARS(edict_t* pent)
{
    return &pent->v;
}

static bool FClassnameIs(entvars_t* pev, const char* szClassname)
{
    return std::strcmp(pev->classname, szClassname) == 0;
}

static void UTIL_TraceLine(const Vector& vecStart, const Vector& vecEnd, IGNORE_MONSTERS igmon, edict_t* pentIgnore, TraceResult* ptr);

#include "cstrike/game_shared/bot/nav.h"

// The lines run along x, and every solid spans [lo, hi] of x
struct Solid
{
    float    lo;
    float    hi;
    edict_t* pEdict;
};

constexpr float LineStart = 0.0f;
constexpr float LineEnd   = 100.0f;

// Upper bound of traces of one line, well above what any scenario needs
constexpr int MaxTraces = 16;

static edict_t s_World    = {{"worldspawn", DAMAGE_NO}};
static edict_t s_Door     = {{"func_door", DAMAGE_NO}};
static edict_t s_Glass    = {{"func_breakable", DAMAGE_YES}};
static edict_t s_Wall     = {{"func_wall", DAMAGE_NO}};
static edict_t s_Rotating = {{"func_door_rotating", DAMAGE_NO}};

static std::vector<Solid> s_Solids;
static int                s_TraceCount = 0;

struct SolidTrace
{
    bool  startSolid;
    bool  allSolid;
    float fraction;
};

static SolidTrace TraceSolid(const Solid& solid, float start, float end)
{
    SolidTrace trace{false, false, 1.0f};
    if (start >= solid.lo && start <= solid.hi)
    {
        trace.startSolid = true;
        trace.allSolid   = end <= solid.hi;
        trace.fraction   = trace.allSolid ? 0.0f : 1.0f;
    }
    else if (start < solid.lo && end >= solid.lo)
    {
        trace.fraction = (solid.lo - start) / (end - start);
    }
    return trace;
}

// Combines the world and the entities the way SV_Move() and SV_ClipToLinks() do: the world is traced first, the
// entities only up to where the world stops the line, and an entity the line starts in replaces the hit entity while
// the start stays solid
static void UTIL_TraceLine(const Vector& vecStart, const Vector& vecEnd, IGNORE_MONSTERS, edict_t* pentIgnore, TraceResult* ptr)
{
    ++s_TraceCount;
    assert(s_TraceCount <= MaxTraces);

    const float start = vecStart.x;
    const float end   = vecEnd.x;

    SolidTrace clip{false, false, 1.0f};
    edict_t*   pHit = &s_World;
    for (const Solid& solid : s_Solids)
    {
        if (solid.pEdict != &s_World)
            continue;
        const SolidTrace trace = TraceSolid(solid, start, end);
        clip.startSolid        = clip.startSolid || trace.startSolid;
        clip.allSolid          = clip.allSolid || trace.allSolid;
        if (trace.fraction < clip.fraction)
            clip.fraction = trace.fraction;
    }

    const float worldEnd = start + clip.fraction * (end - start);
    for (const Solid& solid : s_Solids)
    {
        if (clip.allSolid)
            break;
        if (solid.pEdict == &s_World || solid.pEdict == pentIgnore)
            continue;
        const SolidTrace trace       = TraceSolid(solid, start, worldEnd);
        const float      fraction    = trace.fraction * clip.fraction;
        const bool       bReplaceHit = trace.allSolid || trace.startSolid || fraction < clip.fraction;
        if (bReplaceHit)
        {
            const bool bStartSolid = clip.startSolid || trace.startSolid;
            clip                   = SolidTrace{bStartSolid, trace.allSolid, fraction};
            pHit                   = solid.pEdict;
        }
    }

    ptr->fStartSolid = clip.startSolid;
    ptr->flFraction  = clip.fraction;
    ptr->vecEndPos   = vecStart + clip.fraction * (vecEnd - vecStart);
    ptr->pHit        = pHit;
}

static bool IsClear(const std::vector<Solid>& solids, float start, unsigned int flags)
{
    s_Solids     = solids;
    s_TraceCount = 0;
    Vector from(start, 0.0f, 0.0f);
    Vector to(LineEnd, 0.0f, 0.0f);
    return IsWalkableTraceLineClear(from, to, flags);
}

static const unsigned int WalkThroughAll = WALK_THRU_DOORS | WALK_THRU_BREAKABLES;

static void TestOpenAndBlockedLines()
{
    assert(true == IsClear({}, LineStart, 0));
    assert(false == IsClear({{40.0f, 50.0f, &s_World}}, LineStart, WalkThroughAll));
    assert(false == IsClear({{40.0f, 50.0f, &s_Wall}}, LineStart, WalkThroughAll));
}

static void TestWalkableEntities()
{
    const std::vector<Solid> door{{40.0f, 50.0f, &s_Door}};
    assert(true == IsClear(door, LineStart, WALK_THRU_DOORS));
    assert(false == IsClear(door, LineStart, WALK_THRU_BREAKABLES));

    const std::vector<Solid> rotating{{40.0f, 50.0f, &s_Rotating}};
    assert(true == IsClear(rotating, LineStart, WALK_THRU_DOORS));

    const std::vector<Solid> glass{{40.0f, 50.0f, &s_Glass}};
    assert(true == IsClear(glass, LineStart, WALK_THRU_BREAKABLES));
    assert(false == IsClear(glass, LineStart, WALK_THRU_DOORS));

    const std::vector<Solid> doorThenGlass{{20.0f, 30.0f, &s_Door}, {60.0f, 70.0f, &s_Glass}};
    assert(true == IsClear(doorThenGlass, LineStart, WalkThroughAll));

    const std::vector<Solid> doorThenWall{{20.0f, 30.0f, &s_Door}, {60.0f, 70.0f, &s_World}};
    assert(false == IsClear(doorThenWall, LineStart, WalkThroughAll));
}

// #34: the trace leaves the solid it starts in and reaches the end without hitting anything else
static void TestStartInsideSolid()
{
    assert(false == IsClear({{-10.0f, 10.0f, &s_World}}, LineStart, WalkThroughAll));
    assert(false == IsClear({{-10.0f, 10.0f, &s_Wall}}, LineStart, WalkThroughAll));

    const std::vector<Solid> door{{-10.0f, 10.0f, &s_Door}};
    assert(true == IsClear(door, LineStart, WALK_THRU_DOORS));
    assert(false == IsClear(door, LineStart, 0));
}

// The engine reports the door the line starts in even when the start is also in the world
static void TestStartInsideDoorAndWorld()
{
    const std::vector<Solid> doorInFrame{{-10.0f, 10.0f, &s_World}, {-10.0f, 10.0f, &s_Door}};
    assert(false == IsClear(doorInFrame, LineStart, WALK_THRU_DOORS));
}

// Retracing from just beyond the door starts inside the wall behind it
static void TestWallRightBehindDoor()
{
    const std::vector<Solid> doorAgainstWall{{40.0f, 43.0f, &s_Door}, {43.0f, 60.0f, &s_World}};
    assert(false == IsClear(doorAgainstWall, LineStart, WALK_THRU_DOORS));
}

// Two walkable entities that both contain the start must not retrace forever
static void TestStartInsideOverlappingWalkables()
{
    const std::vector<Solid> doorInGlass{{-10.0f, 10.0f, &s_Door}, {-10.0f, 10.0f, &s_Glass}};
    assert(false == IsClear(doorInGlass, LineStart, WalkThroughAll));
}

int main()
{
    TestOpenAndBlockedLines();
    TestWalkableEntities();
    TestStartInsideSolid();
    TestStartInsideDoorAndWorld();
    TestWallRightBehindDoor();
    TestStartInsideOverlappingWalkables();
    return 0;
}
