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


clients = ('bshift', 'cstrike', 'czeror', 'dmc', 'dod', 'gearbox', 'ricochet', 'tfc', 'valve')
code = r'''
#include <cassert>
#include <initializer_list>
static struct Destinations {
    void pIN_ClearStates() {}
} destinations, *g_pcldstAddrs = &destinations;
static bool mouseactive;
static int mx_accum, my_accum, old_mouse_x, old_mouse_y, mouse_oldbuttonstate;
'''
for client in clients:
    source = (ROOT / client / 'cl_dll/inputw32.cpp').read_text(encoding='latin-1')
    function = extract(source, ' IN_ClearStates')
    code += 'namespace ' + client + ' {\nvoid' + function + '\n}\n'

run(code + '\nint main() {\n    for (auto clear : {' +
    ', '.join(client + '::IN_ClearStates' for client in clients) + r'''}) {
        for (bool active : {false, true}) {
            mouseactive = active;
            old_mouse_x = 30;
            old_mouse_y = -12;
            mx_accum = my_accum = mouse_oldbuttonstate = 1;
            clear();
            assert(0 == old_mouse_x && 0 == old_mouse_y);
            if (active) assert(!mx_accum && !my_accum && !mouse_oldbuttonstate);
        }
    }
}
''')
