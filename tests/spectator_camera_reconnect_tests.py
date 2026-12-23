"""Exercise third-person queries while the observer has no local entity."""
from pathlib import Path
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from cxx_toolchain import compile_program

ROOT = Path(__file__).resolve().parents[1] / 'GoldSrc-SDK'
CLIENTS = ['bshift', 'cstrike', 'czeror', 'dod', 'gearbox', 'tfc', 'valve']

STUBS = r'''
#include <cassert>

#define CL_DLLEXPORT
#define EXPORT
struct cl_entity_t { int index; };
static int cam_thirdperson, g_iUser1, g_iUser2;
static cl_entity_t *localPlayer;
static int lookups;
static struct {
    cl_entity_t *GetLocalPlayer() { ++lookups; return localPlayer; }
} gEngfuncs;

// Day of Defeat also forwards this query to its recording callback.
static int recordings;
static struct {
    void pCL_IsThirdPerson() { ++recordings; }
} callbacks, *g_pcldstAddrs = &callbacks;
'''

TESTS = r'''
int main()
{
    cl_entity_t player{3};
    assert(CL_IsThirdPerson() == 0);
    assert(lookups == 0);

    g_iUser1 = 1;
    g_iUser2 = player.index;
    cam_thirdperson = 1;
    assert(CL_IsThirdPerson() == 1);
    assert(lookups == 0);

    cam_thirdperson = 0;
    localPlayer = &player;
    assert(CL_IsThirdPerson() == 1);
    assert(lookups == 1);

    // Reconnect before the server sends a new observer mode or target.
    localPlayer = nullptr;
    assert(CL_IsThirdPerson() == 0);
    assert(lookups == 2);
    localPlayer = &player;
    assert(CL_IsThirdPerson() == 1);
    assert(lookups == 3);
    g_iUser2 = player.index + 1;
    assert(CL_IsThirdPerson() == 0);
    assert(lookups == 4);

    g_iUser1 = 0;
    assert(CL_IsThirdPerson() == 0);
    assert(lookups == 4);

    // The Day of Defeat recording callback runs on every path.
    assert(recordings == EXPECTED_RECORDINGS);
}
'''


def main():
    for client in CLIENTS:
        source = (ROOT / client / 'cl_dll/in_camera.cpp').read_text(encoding='utf-8')
        start = source.rindex('\n', 0, source.index('CL_IsThirdPerson(')) + 1
        production = source[start:source.index('\n}', start) + 2]
        with tempfile.TemporaryDirectory(prefix='goldsrc-camera-reconnect-') as folder:
            work = Path(folder)
            test_source = work / 'test.cpp'
            test_source.write_text('\n'.join([STUBS, production, TESTS]), encoding='utf-8')
            executable = compile_program([test_source], work / 'test',
                                         defines=[f'EXPECTED_RECORDINGS={7 if client == "dod" else 0}'],
                                         sanitizers=['address', 'undefined'])
            subprocess.run([str(executable)], cwd=work, check=True)
        print(f'PASS: {client} CL_IsThirdPerson during reconnect')


if __name__ == '__main__':
    main()
