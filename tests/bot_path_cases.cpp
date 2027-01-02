#include <algorithm>
#include <cassert>
#include <cmath>

// cstrike/dlls/extdll.h defines it before including vector.h
typedef float vec_t;

#include "cstrike/dlls/vector.h"

// The parts of the game DLL headers that the functions of bot_path.inc use
#define ENT(pev) (pev)

constexpr float HalfHumanHeight = 36.0f;

enum
{
    dont_ignore_monsters = 0,
    ignore_glass         = 1
};

struct entvars_t
{
};

struct TraceResult
{
    float  flFraction;
    Vector vecEndPos;
};

// Nothing is close enough to push the target away
static void UTIL_TraceLine(const Vector&, const Vector& end, int, int, entvars_t*, TraceResult* ptr)
{
    ptr->flFraction = 1.0f;
    ptr->vecEndPos  = end;
}

class CCSBot
{
public:
    struct PathSegment
    {
        Vector position;
    };

    bool FindGrenadeTossPathTarget(Vector* target);
    int  FindClosestPointOnPath(const Vector* position, int start, int end, Vector* closest) const;
    bool FVisible(const Vector& position) const { return position.x <= m_VisibleLimit; }

    PathSegment m_path[8]      = {};
    int         m_pathLength   = 0;
    int         m_pathIndex    = 0;
    float       m_VisibleLimit = 0.0f;
    entvars_t*  pev            = nullptr;
};

struct Extent
{
    Vector lo;
    Vector hi;
};

class CNavArea
{
public:
    const Extent* GetExtent() const { return &m_extent; }
    float         GetZ(const Vector*) const { return m_extent.lo.z; }
    float         GetDistanceSquaredToPoint(const Vector* pos) const;

    Extent m_extent;
    float  m_neZ = 0.0f;
    float  m_swZ = 0.0f;
};

#include "bot_path.inc"

// A path along x of three nodes, and what a longer path left behind it
constexpr int   PathLength     = 3;
constexpr float NodeSpacing    = 100.0f;
constexpr float PathEnd        = NodeSpacing * (PathLength - 1);
constexpr float StaleY         = 400.0f;
constexpr float SeesEverything = 10000.0f;
// The target is at eye height above the path, raised a little more
constexpr float TargetHeight = HalfHumanHeight + 10.0f;

static CCSBot CreateBot(float visibleLimit)
{
    CCSBot bot;
    for (int i = 0; i < PathLength; ++i)
        bot.m_path[i].position = Vector(NodeSpacing * i, 0.0f, 0.0f);
    bot.m_path[PathLength].position = Vector(PathEnd, StaleY, 0.0f);
    bot.m_pathLength                = PathLength;
    bot.m_pathIndex                 = 1;
    bot.m_VisibleLimit              = visibleLimit;
    return bot;
}

static void AssertPosition(const Vector& expected, const Vector& actual)
{
    assert(expected.x == actual.x);
    assert(expected.y == actual.y);
    assert(expected.z == actual.z);
}

static void TestGrenadeTargetWhereSightEnds()
{
    // The target steps 25 units at a time from the last visible node
    constexpr float SightEnd   = 160.0f;
    constexpr float LastInView = 150.0f;

    CCSBot bot = CreateBot(SightEnd);
    Vector target(0.0f, 0.0f, 0.0f);
    assert(true == bot.FindGrenadeTossPathTarget(&target));
    AssertPosition(Vector(LastInView, 0.0f, TargetHeight), target);

    CCSBot blocked = CreateBot(0.0f);
    assert(false == blocked.FindGrenadeTossPathTarget(&target));
}

// There is no node to walk towards behind the end of the path
static void TestGrenadeTargetWithWholePathInSight()
{
    CCSBot bot = CreateBot(SeesEverything);
    Vector target(0.0f, 0.0f, 0.0f);
    assert(true == bot.FindGrenadeTossPathTarget(&target));
    AssertPosition(Vector(PathEnd, 0.0f, TargetHeight), target);
}

static void TestClosestPointStaysOnPath()
{
    const CCSBot bot = CreateBot(SeesEverything);
    Vector       closest(0.0f, 0.0f, 0.0f);

    const Vector besidePath(150.0f, 20.0f, 0.0f);
    assert(1 == bot.FindClosestPointOnPath(&besidePath, 1, PathLength, &closest));
    AssertPosition(Vector(150.0f, 0.0f, 0.0f), closest);

    const Vector besideStaleNode(PathEnd, StaleY, 0.0f);
    assert(1 == bot.FindClosestPointOnPath(&besideStaleNode, 0, PathLength, &closest));
    AssertPosition(Vector(PathEnd, 0.0f, 0.0f), closest);

    // No segment of the path is in the range
    assert(0 == bot.FindClosestPointOnPath(&besidePath, PathLength, PathLength, &closest));
}

static void TestDistanceToEachSideOfArea()
{
    CNavArea area;
    area.m_extent.lo = Vector(0.0f, 0.0f, 0.0f);
    area.m_extent.hi = Vector(100.0f, 100.0f, 0.0f);

    constexpr float Distance        = 30.0f;
    constexpr float DistanceSquared = Distance * Distance;
    const Vector    sides[]         = {
        Vector(-Distance, 50.0f, 7.0f),
        Vector(100.0f + Distance, 50.0f, 7.0f),
        Vector(50.0f, -Distance, 7.0f),
        Vector(50.0f, 100.0f + Distance, 7.0f),
    };
    for (const Vector& side : sides)
        assert(DistanceSquared == area.GetDistanceSquaredToPoint(&side));
}

int main()
{
    TestGrenadeTargetWhereSightEnds();
    TestGrenadeTargetWithWholePathInSight();
    TestClosestPointStaysOnPath();
    TestDistanceToEachSideOfArea();
    return 0;
}
