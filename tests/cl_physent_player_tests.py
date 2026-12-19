"""Exercise player flags when client prediction reuses a physent slot."""
from pathlib import Path
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from cxx_toolchain import compile_program

ROOT = Path(__file__).resolve().parents[1] / 'GoldSrc-SDK/engine'

STUBS = r'''
#include <cassert>
#include <cstring>
#include <initializer_list>
#define Q_memcpy std::memcpy
#define Q_strncpy std::strncpy
#define VectorCopy(a,b) std::memcpy(b,a,sizeof(float)*3)
constexpr int SOLID_BBOX = 2, SOLID_BSP = 4, mod_studio = 3, STUDIO_TRACE_HITBOX = 1, DAMAGE_NO = 0;
struct model_t { char name[32]; int type, flags; };
static model_t brush = {"door", 0, 0}, studio = {"player", mod_studio, STUDIO_TRACE_HITBOX};
static struct { int maxclients; } cl = {4};
struct entity_state_t {
 int number, modelindex, solid, sequence, rendermode, skin, movetype, team, playerclass;
 int iuser1, iuser2, iuser3, iuser4;
 float frame, fuser1, fuser2, fuser3, fuser4;
 float origin[3], angles[3], mins[3], maxs[3], vuser1[3], vuser2[3], vuser3[3], vuser4[3];
 unsigned char controller[4], blending[2];
};
struct physent_t : entity_state_t {
 int info, player, takedamage, blooddecal, classnumber;
 model_t *model, *studiomodel;
 char name[32];
};
static model_t* CL_GetModelByIndex(int index) { return index == 1 ? &studio : &brush; }
using qboolean = int;
'''

TESTS = r'''
int main()
{
 physent_t slot = {};
 entity_state_t state = {};
 // Both player-number boundaries are players; all other numbers clear a reused slot.
 for (int player : {1, cl.maxclients}) {
  state.number = player; state.solid = SOLID_BBOX; state.modelindex = 1;
  CL_AddStateToEntlist(&slot, &state);
  assert(player == slot.player);
  assert(&studio == slot.studiomodel);
  for (int nonPlayer : {0, cl.maxclients + 1, cl.maxclients + 20}) {
   for (int solid : {SOLID_BBOX, SOLID_BSP}) {
    slot.player = player;
    state.number = nonPlayer; state.solid = solid; state.modelindex = 0;
    state.origin[0] = 42; state.team = 2; state.playerclass = 3;
    CL_AddStateToEntlist(&slot, &state);
    assert(0 == slot.player);
    assert(nonPlayer == slot.info);
    assert(42 == slot.origin[0]);
    assert(2 == slot.team && 3 == slot.classnumber);
    assert(0 == std::strcmp("door", slot.name));
    assert((solid == SOLID_BSP ? &brush : nullptr) == slot.model);
   }
  }
 }
}
'''


def extract(source, signature):
    start = source.index(signature)
    return source[start:source.index('\n}', start) + 2]


def main():
    source = (ROOT / 'cl_ents.cpp').read_text(encoding='utf-8')
    production = '\n'.join(extract(source, signature) for signature in
                           ('qboolean CL_IsPlayerIndex( int index )\n',
                            'void CL_AddStateToEntlist( physent_t* pe, entity_state_t* state )\n'))
    with tempfile.TemporaryDirectory(prefix='goldsrc-cl-physent-player-') as folder:
        work = Path(folder)
        test = work / 'test.cpp'
        test.write_text('\n'.join([STUBS, production, TESTS]), encoding='utf-8')
        executable = compile_program([test], work / 'test', sanitizers=['address', 'undefined'])
        subprocess.run([str(executable)], cwd=work, check=True)
    print('PASS: client physent slot reuse clears non-player flags and preserves player indices')


if __name__ == '__main__':
    main()
