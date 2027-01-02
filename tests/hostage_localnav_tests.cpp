#include <cassert>
#include <cmath>
#include <cstdlib>
#include <cstring>

#ifndef M_PI
#define M_PI 3.14159265358979323846
#endif

// cstrike/dlls/extdll.h defines them before including vector.h
typedef float         vec_t;
typedef int           BOOL;
typedef unsigned char byte;
#define TRUE  1
#define FALSE 0

#include "cstrike/dlls/vector.h"

// The parts of the game DLL headers that hostage_localnav.cpp uses; HOSTAGE_H leaves out the real hostage.h
#define HOSTAGE_H
#define CONTENTS_LADDER -16
#define STRING(offset)  (offset)

struct edict_t;

struct entvars_t
{
    const char* classname;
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
    Vector   vecPlaneNormal;
    edict_t* pHit;
};

struct cvar_t
{
    float value;
};

struct globalvars_t
{
    float time;
};

struct enginefuncs_t
{
    void (*pfnAngleVectors)(const float*, float*, float*, float*);
};

class CBaseEntity
{
public:
    edict_t* edict() { return &m_Edict; }

    entvars_t* pev = &m_Edict.v;

private:
    edict_t m_Edict = {};
};

class CHostage : public CBaseEntity
{
public:
    void PreThink() {}
    void NavReady() {}
};

class EHANDLE
{
public:
    CHostage* operator=(CHostage* pEntity) { return m_pEntity = pEntity; }
    operator CHostage*() { return m_pEntity; }
    CHostage* operator->() { return m_pEntity; }

private:
    CHostage* m_pEntity = nullptr;
};

static globalvars_t  s_Globals;
static globalvars_t* gpGlobals      = &s_Globals;
static enginefuncs_t g_engfuncs     = {};
static cvar_t        s_StepSizeCvar = {18.0f};

static cvar_t*   CVAR_GET_POINTER(const char*) { return &s_StepSizeCvar; }
static CHostage* GetClassPtr(CHostage* pHostage) { return pHostage; }
static int       UTIL_PointContents(const Vector&) { return 0; }
static Vector    UTIL_VecToAngles(const Vector&) { return Vector(90.0f, 0.0f, 0.0f); }

// Upper bound of traces of one path, well above what any scenario needs
constexpr int   MaxTraces   = 64;
constexpr float FloorHeight = 0.0f;

static edict_t s_World      = {{"worldspawn"}};
static int     s_TraceCount = 0;

// An open level with a flat floor
static void TRACE_MONSTER_HULL(edict_t*, const Vector& start, const Vector& end, int, edict_t*, TraceResult* ptr)
{
    ++s_TraceCount;
    assert(s_TraceCount <= MaxTraces);

    ptr->fStartSolid    = 0;
    ptr->flFraction     = 1.0f;
    ptr->vecEndPos      = end;
    ptr->vecPlaneNormal = Vector(0.0f, 0.0f, 0.0f);
    ptr->pHit           = nullptr;
    if (start.z >= FloorHeight && end.z < FloorHeight)
    {
        ptr->flFraction     = (start.z - FloorHeight) / (start.z - end.z);
        ptr->vecEndPos      = start + (end - start) * ptr->flFraction;
        ptr->vecEndPos.z    = FloorHeight;
        ptr->vecPlaneNormal = Vector(0.0f, 0.0f, 1.0f);
        ptr->pHit           = &s_World;
    }
}

#include "cstrike/dlls/hostage/hostage_localnav.cpp"

constexpr int NoMonsters     = 1;
constexpr int NotTraversable = 0;
constexpr int Traversable    = 1;

static void AssertPosition(const Vector& expected, const Vector& actual)
{
    assert(expected.x == actual.x);
    assert(expected.y == actual.y);
    assert(expected.z == actual.z);
}

static void TestReachesDestination(CLocalNav& nav)
{
    Vector       source(100.0f, 200.0f, FloorHeight);
    const Vector expected(200.0f, 200.0f, FloorHeight);
    Vector       destination = expected;

    s_TraceCount = 0;
    assert(Traversable == nav.PathTraversable(source, destination, NoMonsters));
    AssertPosition(expected, destination);
}

// There is nothing to walk within one unit, so the destination must stay as it is
static void TestKeepsDestinationAtHostage(CLocalNav& nav)
{
    Vector       source(100.0f, 200.0f, FloorHeight);
    const Vector nearby(100.5f, 200.0f, FloorHeight);
    Vector       destination = nearby;

    s_TraceCount = 0;
    assert(NotTraversable == nav.PathTraversable(source, destination, NoMonsters));
    assert(0 == s_TraceCount);
    AssertPosition(nearby, destination);

    destination = source;
    assert(NotTraversable == nav.PathTraversable(source, destination, NoMonsters));
    AssertPosition(source, destination);
}

// A hostage standing on a node keeps the path it checks again in its next think, from a little further on
static void TestKeepsPathNodes(CLocalNav& nav)
{
    const Vector reachedNode(100.5f, 200.0f, FloorHeight);
    const Vector nextNode(126.0f, 200.0f, FloorHeight);
    Vector       nodes[] = {reachedNode, nextNode};
    Vector       origin(100.0f, 200.0f, FloorHeight);

    s_TraceCount = 0;
    assert(1 == nav.GetFurthestTraversableNode(origin, nodes, 2, NoMonsters));
    AssertPosition(reachedNode, nodes[0]);
    AssertPosition(nextNode, nodes[1]);

    origin.x     = 110.0f;
    s_TraceCount = 0;
    assert(0 == nav.GetFurthestTraversableNode(origin, nodes, 2, NoMonsters));
    AssertPosition(reachedNode, nodes[0]);
}

int main()
{
    CHostage  hostage;
    CHostage  target;
    CLocalNav nav(&hostage);
    nav.SetTargetEnt(&target);
    // Reads the step size
    CLocalNav::Think();

    TestReachesDestination(nav);
    TestKeepsDestinationAtHostage(nav);
    TestKeepsPathNodes(nav);
    return 0;
}
