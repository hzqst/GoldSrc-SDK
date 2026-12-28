from pathlib import Path
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from cxx_toolchain import compile_program

ROOT = Path(__file__).resolve().parents[1] / 'GoldSrc-SDK'


def extract(source, signature):
    start = source.index(signature)
    return source[start:source.index('\n}', start) + 2]


def run(code):
    with tempfile.TemporaryDirectory() as folder:
        work = Path(folder)
        source = work / 'test.cpp'
        source.write_text(code, encoding='utf-8')
        program = compile_program([source], work / 'test', sanitizers=['address', 'undefined'])
        subprocess.run([str(program)], cwd=work, check=True)


source = (ROOT / 'engine/cl_main.cpp').read_text(encoding='utf-8')
register = extract(source, 'void CL_RegisterResources( sizebuf_t* msg )\n')
assert register.index('CL_ClearSurfaceDecals();') < register.index('R_NewMap();')
run(r'''
#include <cassert>
#include <cstddef>
enum { mod_brush, mod_studio, NL_PRESENT, NL_NEEDS_LOADED };
struct surface_t { int* pdecals; };
struct model_t { int type, needload; const char* name; int numsurfaces; surface_t* surfaces; };
static struct { model_t* model_precache[8]; int model_precache_count; } cl;
''' + extract(source, 'static void CL_ClearSurfaceDecals()') + r'''
int main()
{
    int poolSlot;
    surface_t map[] = {{&poolSlot}, {&poolSlot}}, door{&poolSlot};
    model_t world{mod_brush, NL_PRESENT, "map", 2, map};
    model_t external{mod_brush, NL_PRESENT, "door", 1, &door};
    model_t unloaded{mod_brush, NL_NEEDS_LOADED, "old", 1, nullptr};
    model_t studio{mod_studio, NL_PRESENT, "player", 1, nullptr};
    model_t shared{mod_brush, NL_PRESENT, "*1", 1, nullptr};
    cl = {{nullptr, &world, nullptr, &external, &unloaded, &studio, &shared}, 7};
    CL_ClearSurfaceDecals();
    assert(!map[0].pdecals && !map[1].pdecals && !door.pdecals);
    map[1].pdecals = &poolSlot;
    CL_ClearSurfaceDecals();
    assert(!map[1].pdecals);
}
''')
