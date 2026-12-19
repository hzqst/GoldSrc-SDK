"""Exercise broadcast message sizing and dropping an overflowing server datagram."""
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
#include <cstdint>
#include <cstring>
#include <stdexcept>
#include <string>
#define Q_memcpy std::memcpy
using byte = unsigned char;
using qboolean = int;
constexpr int FALSE = 0, TRUE = 1, FL_FAKECLIENT = 1;
constexpr int FSB_ALLOWOVERFLOW = 1, FSB_OVERFLOWED = 2;
constexpr int MAX_USER_MSG_DATA = 255, svc_lastmsg = 63;
enum {MSG_BROADCAST, MSG_ONE, MSG_ONE_UNRELIABLE, MSG_INIT, MSG_ALL,
      MSG_PVS, MSG_PAS, MSG_PVS_R, MSG_PAS_R, MSG_FL_PVS, MSG_FL_PAS};
constexpr int capacity = 32, payloadBytes = 4;
struct sizebuf_t { const char* buffername; std::uint16_t flags; byte* data; int maxsize, cursize; };
struct edict_t { struct { int flags; } v; };
struct client_t {
 edict_t* edict;
 int sendinfo, fakeclient, active, connected, hasusrmsgs, spawned, proxy;
 float sendinfo_time;
 const char* name;
 struct { sizebuf_t message; } netchan;
 sizebuf_t datagram;
};
struct UserMsg { int iMsg, iSize; const char* szName; UserMsg* next; };
static UserMsg *sv_gpUserMsgs, *sv_gpNewUserMsgs;
static struct { sizebuf_t datagram, reliable_datagram, spectator; byte datagram_buf[capacity]; } sv;
static struct { int maxclients; client_t* clients; } svs;
static client_t* host_client;
static double realtime;
static int gMsgStarted, gMsgType, gMsgDest;
static edict_t* gMsgEntity;
static sizebuf_t gMsgBuffer;
static float gMsgOrigin[3];
[[noreturn]] static void Sys_Error(const char*, ...) { throw std::runtime_error("Sys_Error"); }
[[noreturn]] static void Host_Error(const char*, ...) { throw std::runtime_error("Host_Error"); }
static void Con_DPrintf(const char*, ...) {}
static void Con_Printf(const char*, ...) {}
static sizebuf_t* WriteDest_Parm(int) { return &sv.datagram; }
static int NUM_FOR_EDICT(edict_t*) { return 1; }
static void SV_Multicast(edict_t*, float*, int, int) {}
static void SV_ExtractFromUserinfo(client_t*) {}
static void SV_FullClientUpdate(client_t*, sizebuf_t*) {}
static void SV_SendUserReg(sizebuf_t*) {}
static void Netchan_CreateFragments(int, void*, sizebuf_t*) { assert(false); }
'''

TESTS = r'''
static void CheckHeaders(bool variable, bool builtin)
{
 byte payload[payloadBytes] = {1, 2, 3, 4};
 UserMsg message = {svc_lastmsg + 1, variable ? -1 : payloadBytes, "Test", nullptr};
 sv_gpUserMsgs = &message;
 const int headerBytes = 1 + (variable ? 1 : 0);
 const int total = headerBytes + payloadBytes;
 for (int available = 0; available <= total + 1; ++available) {
  sv = {};
  InitDatagram();
  sv.datagram.flags = FSB_ALLOWOVERFLOW;
  sv.datagram.cursize = capacity - available;
  std::memset(sv.datagram_buf, 0x5a, capacity);
  const int before = sv.datagram.cursize;
  gMsgStarted = TRUE; gMsgType = builtin ? 1 : message.iMsg; gMsgDest = MSG_BROADCAST;
  gMsgBuffer = {"Message", 0, payload, payloadBytes, payloadBytes};
  PF_MessageEnd_I();
  assert(FALSE == gMsgStarted);
  assert(0 == (sv.datagram.flags & FSB_OVERFLOWED));
  const bool fits = available >= total;
  assert((fits ? before + total : before) == sv.datagram.cursize);
  for (int i = 0; i < before; ++i) assert(0x5a == sv.datagram_buf[i]);
  if (fits) {
   assert(gMsgType == sv.datagram_buf[before]);
   if (variable) assert(payloadBytes == sv.datagram_buf[before + 1]);
   assert(0 == std::memcmp(payload, sv.datagram_buf + before + headerBytes, payloadBytes));
  }
 }
 sv_gpUserMsgs = nullptr;
}

static void CheckOverflowDrop()
{
 sv = {};
 InitDatagram();
 assert(0 != (sv.datagram.flags & FSB_ALLOWOVERFLOW));
 client_t client = {};
 byte destination[capacity] = {}, reliable[capacity] = {}, serverReliable[capacity] = {};

 sv.reliable_datagram = {"Server Reliable", 0, serverReliable, capacity, 0};
 client.active = TRUE;
 client.datagram = {"Client", 0, destination, capacity, 1};
 client.netchan.message = {"Reliable", 0, reliable, capacity, 0};
 svs.clients = &client; svs.maxclients = 1;
 const byte payload[payloadBytes] = {1, 2, 3, 4};
 sv.datagram.cursize = capacity - 1;
 SZ_Write(&sv.datagram, payload, payloadBytes);
 assert(0 != (sv.datagram.flags & FSB_OVERFLOWED));
 SV_UpdateToReliableMessages();
 assert(1 == client.datagram.cursize);
 assert(0 == sv.datagram.cursize);
 assert(0 == (sv.datagram.flags & FSB_OVERFLOWED));
 assert(0 != (sv.datagram.flags & FSB_ALLOWOVERFLOW));
 // The next frame can send a valid datagram after the overflow has been discarded.
 SZ_Write(&sv.datagram, payload, payloadBytes);
 SV_UpdateToReliableMessages();
 assert(1 + payloadBytes == client.datagram.cursize);
 assert(0 == std::memcmp(payload, destination + 1, payloadBytes));
}

int main(int argc, char** argv)
{
 assert(2 == argc);
 const std::string mode = argv[1];
 if (mode == "variable") CheckHeaders(true, false);
 else if (mode == "fixed") CheckHeaders(false, false);
 else if (mode == "builtin") CheckHeaders(false, true);
 else if (mode == "overflow") CheckOverflowDrop();
 else return 1;
}
'''


def extract(source, signature):
    start = source.index(signature)
    return source[start:source.index('\n}', start) + 2]


def main():
    common = (ROOT / 'common.cpp').read_text(encoding='utf-8')
    server = (ROOT / 'sv_main.cpp').read_text(encoding='utf-8')
    commands = (ROOT / 'pr_cmds.cpp').read_text(encoding='utf-8')
    production = [extract(common, signature) for signature in
                  ('void SZ_Clear(', 'void* SZ_GetSpace(', 'void SZ_Write(',
                   'void MSG_WriteByte(', 'void MSG_WriteBuf(', 'qboolean SZ_HasSpace(')]
    start = server.index('\tsv.datagram.maxsize =')
    end = server.index('\tsv.reliable_datagram.maxsize =', start)
    production.append('static void InitDatagram()\n{\n' + server[start:end] + '}\n')
    production.append(extract(commands, 'void PF_MessageEnd_I()\n'))
    production.append(extract(server, 'void SV_UpdateToReliableMessages()\n'))
    with tempfile.TemporaryDirectory(prefix='goldsrc-server-datagram-') as folder:
        work = Path(folder)
        test = work / 'test.cpp'
        test.write_text('\n'.join([STUBS, *production, TESTS]), encoding='utf-8')
        executable = compile_program([test], work / 'test', sanitizers=['address', 'undefined'])
        for case in sys.argv[1:] or ['variable', 'fixed', 'builtin', 'overflow']:
            subprocess.run([str(executable), case], cwd=work, check=True)
            print('PASS: server datagram', case, flush=True)


if __name__ == '__main__':
    main()
