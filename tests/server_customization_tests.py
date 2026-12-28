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


source = (ROOT / 'engine/sv_upld.cpp').read_text(encoding='utf-8')
run(r'''
#include <cassert>
#include <cstring>
#define Q_memcmp std::memcmp
#define Con_Printf(...) ((void)0)
#define Con_DPrintf(...) ((void)0)
enum { FALSE, TRUE, FCUST_FROMHPAK = 2, FCUST_WIPEDATA = 4 };
struct resource_t { resource_t* pNext; unsigned char rgucMD5_hash[16]; };
struct customization_t { customization_t* pNext; resource_t resource; int nUserData2; };
struct client_t { customization_t customdata; resource_t resourcesonhand; int uploading, edict; };
static client_t client, *host_client = &client;
static struct { int value; } sv_allow_upload;
static int clears, callbacks, broadcasts;
static void COM_ClearCustomizationList(customization_t* head, bool cleanDecals)
{
    assert(!cleanDecals);
    ++clears;
    while (head->pNext) {
        auto* old = head->pNext;
        head->pNext = old->pNext;
        delete old;
    }
}
static bool COM_CreateCustomization(customization_t* head, resource_t* res, int, int,
                                    customization_t** result, int* lumps)
{
    *lumps = 3;
    *result = head->pNext = new customization_t{head->pNext, *res, 0};
    return true;
}
static struct {
    void pfnPlayerCustomization(int, customization_t* item) {
        assert(3 == item->nUserData2);
        ++callbacks;
    }
} gEntityInterface;
static void SV_Customization(client_t* player, resource_t*, int)
{
    assert(&client == player);
    host_client = nullptr;
    ++broadcasts;
}
''' + extract(source, 'static void SV_CreateCustomizationList(') + '\n' +
    extract(source, 'void SV_RegisterResources()\n') + r'''
int main()
{
    auto& head = client.resourcesonhand;
    auto* uploaded = client.customdata.pNext = new customization_t{};
    head.pNext = &head;
    SV_RegisterResources();
    assert(uploaded == client.customdata.pNext && !clears);
    resource_t duplicate{&head, {1}}, second{&duplicate, {2}}, first{&second, {1}};
    head.pNext = &first;
    for (int batch = 1; batch <= 2; ++batch) {
        SV_RegisterResources();
        assert(batch == clears && 2 * batch == callbacks && 3 * batch == broadcasts);
        assert(&client == host_client);
    }
    COM_ClearCustomizationList(&client.customdata, false);
}
''')
