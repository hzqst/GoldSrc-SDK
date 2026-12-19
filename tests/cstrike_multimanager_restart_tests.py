"""Exercise production Counter-Strike multi_manager restarts on cyclic target graphs."""
from pathlib import Path
import re
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from cxx_toolchain import compile_program

ROOT = Path(__file__).resolve().parents[1] / 'GoldSrc-SDK'

STUBS = r'''
#include <cassert>
#include <cstring>
#include <vector>
using BOOL = int;
using string_t = int;
constexpr int TRUE = 1, FALSE = 0, FCAP_ACROSS_TRANSITION = 1, MAX_MULTI_TARGETS = 16, FL_KILLME = 2;
#define EXPORT
struct KeyValueData {};
struct CSave {};
struct CRestore {};
struct TYPEDESCRIPTION {};
enum USE_TYPE { USE_OFF };
class CBaseEntity;
struct edict_t { CBaseEntity* entity; const char* name; };
struct entvars_t { unsigned int spawnflags = 0; int flags = 0; };
class CBaseEntity {
public:
 entvars_t vars;
 entvars_t* pev = &vars;
 bool thinking = true, usable = false;
 int removals = 0;
 virtual ~CBaseEntity() = default;
 virtual void Restart() {}
 static CBaseEntity* Instance(edict_t* edict) { return edict->entity; }
 template<typename T> void SetThink(T) { thinking = false; }
 template<typename T> void SetUse(T value) { usable = value != 0; }
};
class CBaseToggle : public CBaseEntity {
public:
 int ObjectCaps() { return FCAP_ACROSS_TRANSITION; }
};
static void UTIL_Remove(CBaseEntity* entity) { ++entity->removals; }
static bool FNullEnt(edict_t* edict) { return edict == nullptr; }
static const char* names[] = {nullptr, "a", "b", "leaf", "shared"};
static const char* STRING(int index) { return names[index]; }
static std::vector<edict_t*> entities;
static int lookups;
static edict_t* FIND_ENTITY_BY_TARGETNAME(edict_t* previous, const char* name) {
 // Bound the harness so broken recursion fails without exhausting the process stack.
 constexpr int lookupLimit = 128;
 assert(++lookups < lookupLimit);
 bool afterPrevious = previous == nullptr;
 for (edict_t* edict : entities) {
  if (!afterPrevious) { if (edict == previous) afterPrevious = true; continue; }
  if (std::strcmp(name, edict->name) == 0) return edict;
 }
 return nullptr;
}
'''

TESTS = r'''
int CMultiManager::Save(CSave&) { return 1; }
int CMultiManager::Restore(CRestore&) { return 1; }
void CMultiManager::ManagerUse(CBaseEntity*, CBaseEntity*, USE_TYPE, float) {}
void CMultiManager::ManagerThink() {}
struct Leaf : CBaseEntity {
 int restarts = 0;
 void Restart() override { ++restarts; }
};

static void CheckCycles(bool self)
{
 CMultiManager first = {}, second = {};
 Leaf leaf;
 edict_t a = {&first, "a"}, b = {&second, "b"}, target = {&leaf, "leaf"};
 entities = {&a, &b, &target};
 first.m_cTargets = 2; first.m_iTargetName[0] = self ? 1 : 2; first.m_iTargetName[1] = 3;
 second.m_cTargets = 1; second.m_iTargetName[0] = 1;
 for (int restart = 1; restart <= 2; ++restart) {
  lookups = 0;
  first.thinking = true; first.usable = false; first.m_index = 7;
  first.Restart();
  assert(restart == leaf.restarts);
  assert(!first.thinking && first.usable && 0 == first.m_index);
  assert(0 == first.removals);
  if (!self) assert(!second.thinking && second.usable);
 }
}

static void CheckSharedTargetsAndClones()
{
 CMultiManager first = {}, second = {};
 Leaf shared, killed;
 killed.pev->flags = FL_KILLME;
 edict_t a = {&first, "shared"}, b = {&second, "shared"};
 edict_t target = {&shared, "leaf"}, dead = {&killed, "leaf"};
 entities = {&a, &b, &target, &dead};
 first.m_cTargets = second.m_cTargets = 1;
 first.m_iTargetName[0] = second.m_iTargetName[0] = 3;
 CMultiManager root = {};
 root.m_cTargets = 1; root.m_iTargetName[0] = 4;
 lookups = 0;
 root.Restart();
 // A completed sibling traversal may visit the same target again: this is not a cycle.
 assert(2 == shared.restarts && 0 == killed.restarts);
 root.pev->spawnflags = SF_MULTIMAN_CLONE;
 root.usable = false;
 lookups = 0;
 root.Restart();
 assert(4 == shared.restarts);
 assert(1 == root.removals && !root.usable && !root.thinking);
 // A different instance remains restartable after a clone has been retired.
 lookups = 0;
 first.Restart();
 assert(5 == shared.restarts && 0 == first.removals);
}

int main(int argc, char** argv)
{
 assert(2 == argc);
 if (std::strcmp(argv[1], "self") == 0) CheckCycles(true);
 else if (std::strcmp(argv[1], "cycle") == 0) CheckCycles(false);
 else if (std::strcmp(argv[1], "shared") == 0) CheckSharedTargetsAndClones();
 else return 1;
}
'''


def main():
    source = (ROOT / 'cstrike/dlls/triggers.cpp').read_text(encoding='utf-8')
    start = source.index('class CMultiManager :')
    definition = source[start:source.index('\n};', start) + 3]
    flags = '\n'.join(re.findall(r'^#define SF_MULTIMAN_.*', source, re.MULTILINE))
    start = source.index('void CMultiManager::Restart( void )\n')
    restart = source[start:source.index('\n}', start) + 2]
    with tempfile.TemporaryDirectory(prefix='goldsrc-multimanager-restart-') as folder:
        work = Path(folder)
        test = work / 'test.cpp'
        test.write_text('\n'.join([STUBS, flags, definition, restart, TESTS]), encoding='utf-8')
        executable = compile_program([test], work / 'test', sanitizers=['address', 'undefined'])
        for case in sys.argv[1:] or ['self', 'cycle', 'shared']:
            subprocess.run([str(executable), case], cwd=work, check=True)
            print('PASS: multi_manager restart', case, flush=True)


if __name__ == '__main__':
    main()
