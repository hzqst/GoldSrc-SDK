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


source = (ROOT / 'engine/cl_ents.cpp').read_text(encoding='utf-8')
run(r'''
#include <cassert>
#include <cmath>
#include <initializer_list>
using qboolean = int;
using vec3_t = float[3];
enum { FALSE, TRUE };
struct cl_entity_t { struct { vec3_t origin; } curstate, prevstate; };
static void VectorSubtract(vec3_t a, vec3_t b, vec3_t out) {
    for (int i = 0; i < 3; ++i) out[i] = a[i] - b[i];
}
''' + extract(source, 'qboolean CL_EntityTeleported( cl_entity_t* ent )\n') + r'''
int main()
{
    for (int axis = 0; axis < 3; ++axis) {
        for (int direction : {-1, 1}) {
            cl_entity_t ent{};
            ent.prevstate.origin[axis] = 32;
            ent.curstate.origin[axis] = 32 + direction * 128;
            assert(FALSE == CL_EntityTeleported(&ent));
            ent.curstate.origin[axis] += direction;
            assert(TRUE == CL_EntityTeleported(&ent));
        }
    }
}
''')
