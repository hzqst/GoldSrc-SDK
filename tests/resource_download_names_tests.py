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
run(r'''
#include <cassert>
#include <cstring>
#include <initializer_list>
using byte = unsigned char;
using qboolean = int;
enum { FALSE, TRUE, t_sound, t_generic, t_eventscript, t_model, ca_disconnected,
       MD5_DIGEST_BYTES = 16, RES_WASMISSING = 1, RES_CUSTOM = 2 };
#define Q_strlen std::strlen
#define Q_memcmp std::memcmp
#define Q_memset std::memset
#define Q_strnicmp std::strncmp
#define Q_strcasecmp std::strcmp
#define Con_Printf(...) ((void)0)
#define COM_HexConvert(...) ((void)0)
#define HPAK_AddLump(...) ((void)0)
#define CL_RegisterCustomization(...) ((void)0)
#define Mem_Free(...) ((void)0)
#define Netchan_CreateFragments(...) ((void)0)
#define Netchan_FragSend(...) ((void)0)
struct resource_t {
    resource_t* pNext;
    const char* szFileName;
    int type, ucFlags, nDownloadSize;
    byte rgucMD5_hash[MD5_DIGEST_BYTES];
};
struct sizebuf_t { const char* buffername; byte* data; int maxsize, cursize; };
static struct { resource_t resourcesneeded; } cl;
static struct { int state; struct { void* tempbuffer; int tempbuffersize; } netchan; } cls;
static int registered;
static bool CL_PrecacheResources() { return true; }
static void CL_RegisterResources(sizebuf_t*) { ++registered; }
static void CL_MoveToOnHandList(resource_t* res) { cl.resourcesneeded.pNext = res->pNext; }
''' + extract(source, 'void CL_ProcessFile( qboolean successfully_received, const char* filename )\n') + r'''
int main()
{
    auto& head = cl.resourcesneeded;
    for (int type : {t_sound, t_generic, t_eventscript, t_model}) {
        for (int success : {TRUE, FALSE}) {
            resource_t item{&head, type == t_sound ? "item" : "sound/item", type, RES_WASMISSING};
            head.pNext = &item;
            registered = 0;
            CL_ProcessFile(success, "sound/item");
            assert(&head == head.pNext && 1 == registered);
            assert((success ? 0 : RES_WASMISSING) == item.ucFlags);
        }
    }
    resource_t unrelated{&head, "item", t_model, RES_WASMISSING};
    head.pNext = &unrelated;
    CL_ProcessFile(TRUE, "sound/item");
    assert(&unrelated == head.pNext);
}
''')
