"""Exercise visible physent insertion and the PMove capacity report."""
from pathlib import Path
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from cxx_toolchain import compile_program

ROOT = Path(__file__).resolve().parents[1] / 'GoldSrc-SDK/engine'


def extract(filename, signature, occurrence=0, end='\n}'):
    source = (ROOT / filename).read_text(encoding='utf-8')
    start = -1
    for _ in range(occurrence + 1):
        start = source.index(signature, start + 1)
    return source[start:source.index(end, start) + len(end)]


STUBS = r'''
#include <cassert>
#include <cstdarg>
#include <cstdio>
#include <cstring>
#include "pmove_overflow.h"
#define Q_memcpy std::memcpy
#define Q_memset std::memset
constexpr int MAX_PHYSENTS = 3;
constexpr int MAX_MOVEENTS = 2;
using physent_t = int;
using edict_t = int;
static struct { int numvisent; physent_t visents[MAX_PHYSENTS]; int sentinel; } move, *pmove = &move;
static void SV_CopyEdictToPhysent(physent_t* dest, int index, edict_t*) { *dest = index; }
static PMoveOverflow overflow;
static double now;
static double Sys_FloatTime() { return now; }
static int reports;
static char lastReport[256];
static void Con_Printf(const char* format, ...)
{
    ++reports;
    va_list args;
    va_start(args, format);
    std::vsnprintf(lastReport, sizeof(lastReport), format, args);
    va_end(args);
}
'''

TESTS = r'''
int main()
{
    move.numvisent = MAX_PHYSENTS - 1;
    move.sentinel = 13;
    int physical = 0;
    AddVisible(42, nullptr, &physical);
    assert(MAX_PHYSENTS == move.numvisent);
    assert(42 == move.visents[MAX_PHYSENTS - 1]);
    assert(42 == physical);
    AddVisible(99, nullptr, &physical);
    assert(MAX_PHYSENTS == move.numvisent);
    assert(13 == move.sentinel && 42 == move.visents[MAX_PHYSENTS - 1]);
    assert(99 == physical);

    assert(1 == overflow.visentDrops);
    overflow.Report("server");
    assert(1 == reports && 0 == overflow.visentDrops);
    assert(std::strstr(lastReport, "1 visents dropped"));
    AddVisible(99, nullptr, &physical);
    AddVisible(99, nullptr, &physical);
    now = 0.5;
    overflow.Report("server");
    assert(1 == reports && 2 == overflow.visentDrops);
    ++overflow.physentHits;
    ++overflow.moveentDrops;
    now = 1.0;
    overflow.Report("server");
    assert(2 == reports && 0 == overflow.visentDrops);
    assert(std::strstr(lastReport, "2 visents dropped"));
    assert(std::strstr(lastReport, "1 physent limit hits"));
    assert(std::strstr(lastReport, "1 moveents dropped"));
    now = 2.0;
    overflow.Report("server");
    assert(2 == reports);
}
'''


def main():
    source_text = (ROOT / 'sv_user.cpp').read_text(encoding='utf-8')
    start = source_text.index('int entityIndex = NUM_FOR_EDICT( entity );', source_text.index('static void SV_AddLinksToPM_('))
    start = source_text.index('\n', start)
    end = source_text.index('\n\t\t\tif ( entity->v.solid', start)
    copy_start = source_text.index('\n\t\t\tif ( visible )', end)
    copy_end = source_text.index('\n\t\t}', copy_start)
    production = [
        'void AddVisible(int entityIndex, edict_t* entity, physent_t* physical) {'
        + source_text[start:end] + source_text[copy_start:copy_end] + '\n}',
        extract('pmove.cpp', 'void PMoveOverflow::Report('),
    ]
    with tempfile.TemporaryDirectory(prefix='goldsrc-sv-pmove-visibility-') as folder:
        work = Path(folder)
        source = work / 'test.cpp'
        source.write_text('\n'.join([STUBS, *production, TESTS]), encoding='utf-8')
        executable = compile_program([source], work / 'test', includes=[ROOT], sanitizers=['address', 'undefined'])
        subprocess.run([str(executable)], cwd=work, check=True)


if __name__ == '__main__':
    main()
