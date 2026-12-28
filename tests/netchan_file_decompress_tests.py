"""Exercise Netchan_CopyFileFragments decompression error and allocation failure handling."""
from pathlib import Path
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from cxx_toolchain import compile_program

ROOT = Path(__file__).resolve().parents[1] / 'GoldSrc-SDK/engine'


def extract(filename, signature):
    source = (ROOT / filename).read_text(encoding='utf-8')
    start = source.index(signature)
    return source[start:source.index('\n}', start) + 2]


STUBS = r'''
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <vector>

#ifndef _WIN32
#define _stricmp strcasecmp
#include <strings.h>
#endif

using byte = unsigned char;
using qboolean = int;
constexpr qboolean FALSE = 0;
constexpr qboolean TRUE = 1;
constexpr int MAX_PATH = 260;
constexpr int FRAG_NORMAL_STREAM = 0;
constexpr int FRAG_FILE_STREAM = 1;
constexpr int MAX_STREAMS = 2;
constexpr int FRAGMENT_SIZE = 1400;
constexpr int BZ_OK = 0;
constexpr int BZ_DATA_ERROR = -4;
constexpr int BZ_OUTBUFF_FULL = -8;
constexpr std::uint16_t FSB_OVERFLOWED = 2;
using FileHandle_t = void*;

struct sizebuf_t {
    const char* buffername = "";
    std::uint16_t flags = 0;
    byte* data = nullptr;
    int maxsize = 0;
    int cursize = 0;
};

struct fragbuf_t {
    fragbuf_t* next = nullptr;
    int bufferid = 0;
    sizebuf_t frag_message;
    byte frag_message_buf[FRAGMENT_SIZE];
};

struct netchan_t {
    sizebuf_t message;
    fragbuf_t* incomingbufs[MAX_STREAMS] = {};
    qboolean incomingready[MAX_STREAMS] = {};
    char incomingfilename[MAX_PATH] = {};
    char* tempbuffer = nullptr;
    int tempbuffersize = 0;
};

static byte g_netMsgBuf[256];
static sizebuf_t net_message = { "net_message", 0, g_netMsgBuf, sizeof(g_netMsgBuf), 0 };
static int msg_readcount = 0;
static bool msg_badread;
static qboolean g_bIsDedicatedServer = FALSE;
static struct { float value = 1.0f; } cl_allow_download;

static int g_liveAllocs = 0;
static bool g_failNextMalloc = false;
static int g_bzResult = BZ_OK;
static int g_bzCalls = 0;
static std::string g_bzOutput;
static int g_saveCalls = 0;
static std::string g_writtenData;

static void* Mem_Malloc(size_t n)
{
    if (g_failNextMalloc)
    {
        g_failNextMalloc = false;
        return nullptr;
    }
    ++g_liveAllocs;
    return std::malloc(n);
}
static void* Mem_ZeroMalloc(size_t n) { ++g_liveAllocs; return std::calloc(1, n); }
static void Mem_Free(void* p) { if (p) { --g_liveAllocs; std::free(p); } }

static void Con_Printf(const char*, ...) {}
static void Con_DPrintf(const char*, ...) {}
static void Sys_Printf(const char*, ...) {}
static void Q_strncpy(char* d, const char* s, int n) { std::strncpy(d, s, n); }
static int Q_strlen(const char* s) { return static_cast<int>(std::strlen(s)); }
static const char* Q_strstr(const char* a, const char* b) { return std::strstr(a, b); }
static void Q_memcpy(void* d, const void* s, int n) { std::memcpy(d, s, n); }
static void COM_FixSlashes(char*) {}
static bool Host_IsServerActive() { return false; }
static bool IsSafeFileToDownload(const char*) { return true; }
static bool FS_FileExists(const char*) { return false; }
static bool FS_SaveDownload(const char*, const void* data, int size)
{
    ++g_saveCalls;
    g_writtenData.assign(static_cast<const char*>(data), static_cast<size_t>(size));
    return true;
}

static void SZ_Clear(sizebuf_t* sb) { sb->cursize = 0; sb->flags &= ~FSB_OVERFLOWED; }
static void SZ_Write(sizebuf_t* sb, const void* src, int length)
{
    assert(sb->cursize + length <= sb->maxsize);
    std::memcpy(sb->data + sb->cursize, src, length);
    sb->cursize += length;
}
static void MSG_BeginReading() { msg_readcount = 0; msg_badread = false; }
static char* MSG_ReadString()
{
    static char out[256];
    int i = 0;
    while (msg_readcount < net_message.cursize && net_message.data[msg_readcount] != 0)
    {
        if (i < 255) out[i++] = static_cast<char>(net_message.data[msg_readcount]);
        ++msg_readcount;
    }
    if (msg_readcount < net_message.cursize) ++msg_readcount;
    else msg_badread = true;
    out[i] = 0;
    return out;
}
static int MSG_ReadLong()
{
    if (msg_readcount + 4 > net_message.cursize) {
        msg_badread = true;
        return -1;
    }
    unsigned v = 0;
    for (int i = 0; i < 4; ++i)
        v |= static_cast<unsigned>(net_message.data[msg_readcount++]) << (i * 8);
    return static_cast<int>(v);
}

static int BZ2_bzBuffToBuffDecompress(char* dest, unsigned int* destLen, char*, unsigned int, int, int)
{
    ++g_bzCalls;
    assert(dest != nullptr);
    assert(destLen != nullptr && *destLen > 0);
    if (g_bzResult != BZ_OK)
        return g_bzResult;
    assert(g_bzOutput.size() <= *destLen);
    std::memcpy(dest, g_bzOutput.data(), g_bzOutput.size());
    *destLen = static_cast<unsigned int>(g_bzOutput.size());
    return BZ_OK;
}

enum { t_generic, t_sound, ca_disconnected, RES_WASMISSING = 1, RES_CUSTOM = 2, MD5_DIGEST_BYTES = 16 };
#define Q_memset std::memset
#define Q_memcmp std::memcmp
#define Q_strnicmp std::strncmp
#define Q_strcasecmp std::strcmp
#define CL_CleanFileName(name) (name)
#define COM_HexConvert(...) ((void)0)
#define HPAK_AddLump(...) ((void)0)
#define CL_RegisterCustomization(...) ((void)0)
#define Netchan_CreateFragments(...) ((void)0)
#define Netchan_FragSend(...) ((void)0)
struct resource_t {
    resource_t* pNext;
    const char* szFileName;
    int type, ucFlags, nDownloadSize;
    byte rgucMD5_hash[MD5_DIGEST_BYTES];
};
static struct { resource_t resourcesneeded; } cl;
static struct { int state; netchan_t netchan; } cls;
static int registrations;
static bool CL_PrecacheResources() { return true; }
static void CL_RegisterResources(sizebuf_t*) { ++registrations; }
static void CL_MoveToOnHandList(resource_t* item) { cl.resourcesneeded.pNext = item->pNext; }
static const char gDownloadFile[] = "";
static char szStatus[128];
static void SetSecondaryProgressBarText(const char*) {}
static void SetSecondaryProgressBar(float) {}
'''

TESTS = r'''
static void SetupFile(netchan_t& chan, const char* filename, unsigned int declaredSize,
                                const char* format = "bz2")
{
    std::vector<byte> chunk;
    auto pushStr = [&](const char* s) {
        chunk.insert(chunk.end(), reinterpret_cast<const byte*>(s), reinterpret_cast<const byte*>(s) + std::strlen(s) + 1);
    };
    pushStr(filename);
    pushStr(format);
    for (int i = 0; i < 4; ++i)
        chunk.push_back(static_cast<byte>((declaredSize >> (i * 8)) & 0xFF));
    chunk.insert(chunk.end(), { 'B', 'Z', 'h', '9', 0x11, 0x22 });

    fragbuf_t* f = static_cast<fragbuf_t*>(Mem_ZeroMalloc(sizeof(fragbuf_t)));
    f->bufferid = (1 << 16) | 1;
    f->frag_message.data = f->frag_message_buf;
    f->frag_message.maxsize = FRAGMENT_SIZE;
    f->frag_message.cursize = static_cast<int>(chunk.size());
    std::memcpy(f->frag_message_buf, chunk.data(), chunk.size());

    chan.incomingbufs[FRAG_FILE_STREAM] = f;
    chan.incomingready[FRAG_FILE_STREAM] = TRUE;
}

static void ResetCounters()
{
    g_failNextMalloc = false;
    g_bzResult = BZ_OK;
    g_bzCalls = 0;
    g_bzOutput.clear();
    g_saveCalls = 0;
    g_writtenData.clear();
}

int main()
{
    // The file stream reports failures only for accepted filenames, once per transfer.
    {
        netchan_t chan;
        SetupFile(chan, "maps/short.bsp", 7, "uncompressed");
        assert(FALSE == Netchan_CopyFileFragments(&chan));
        assert(0 == g_saveCalls && 0 == g_liveAllocs);
        assert(0 == std::strcmp("maps/short.bsp", chan.incomingfilename));
        assert(FALSE == Netchan_CopyFileFragments(&chan));
        assert(!chan.incomingfilename[0]);

        SetupFile(chan, "maps/long.bsp", 5, "uncompressed");
        assert(FALSE == Netchan_CopyFileFragments(&chan));
        assert(0 == g_saveCalls && 0 == g_liveAllocs);

        SetupFile(chan, "maps/incomplete.bsp", 6, "uncompressed");
        chan.incomingbufs[FRAG_FILE_STREAM]->frag_message.cursize = 4;
        assert(FALSE == Netchan_CopyFileFragments(&chan));
        assert(!chan.incomingfilename[0] && !g_saveCalls && !g_liveAllocs);

        cl_allow_download.value = 0;
        SetupFile(chan, "maps/disabled.bsp", 6, "uncompressed");
        assert(FALSE == Netchan_CopyFileFragments(&chan));
        assert(0 == std::strcmp("maps/disabled.bsp", chan.incomingfilename));
        SetupFile(chan, "../ignored", 6, "uncompressed");
        assert(FALSE == Netchan_CopyFileFragments(&chan));
        assert(!chan.incomingfilename[0] && !g_saveCalls && !g_liveAllocs);
        cl_allow_download.value = 1;

        SetupFile(chan, "maps/valid.bsp", 6, "uncompressed");
        assert(TRUE == Netchan_CopyFileFragments(&chan));
        assert(6 == g_writtenData.size() && 0 == g_liveAllocs);

        // Older servers can split a tiny file before the size field.
        SetupFile(chan, "small.wad", 6, "uncompressed");
        auto* head = chan.incomingbufs[FRAG_FILE_STREAM];
        head->frag_message.cursize -= 10;
        auto* tail = static_cast<fragbuf_t*>(Mem_ZeroMalloc(sizeof(fragbuf_t)));
        tail->frag_message.data = tail->frag_message_buf;
        tail->frag_message.cursize = 1;
        tail->frag_message_buf[0] = 'x';
        head->next = tail;
        assert(TRUE == Netchan_CopyFileFragments(&chan));
        assert("x" == g_writtenData && !g_liveAllocs);
    }

    // Exercise the client's actual packet dispatch. Unrelated failures must not
    // start registration before the list arrives or repeat it after signon.
    {
        auto& head = cl.resourcesneeded;
        auto fail = [](const char* name) {
            SetupFile(cls.netchan, name, 7, "uncompressed");
            DispatchFile();
            assert(!g_liveAllocs);
        };
        fail("early.dat");
        head.pNext = &head;
        fail("unknown.dat");
        assert(0 == registrations);
        resource_t second{&head, "second.dat", t_generic, RES_WASMISSING};
        resource_t first{&second, "first.dat", t_generic, RES_WASMISSING};
        head.pNext = &first;
        fail("!MD5short");
        assert(&first == head.pNext && 0 == registrations);
        fail("first.dat");
        assert(&second == head.pNext && 0 == registrations);
        assert(RES_WASMISSING == first.ucFlags);
        cl_allow_download.value = 0;
        fail("second.dat");
        cl_allow_download.value = 1;
        assert(&head == head.pNext && 1 == registrations);
        assert(RES_WASMISSING == second.ucFlags);
        fail("second.dat");
        DispatchFile();
        assert(1 == registrations);
    }

    // 1. Declared uncompressedSize == 0 is rejected without calling BZ2 or writing a file.
    {
        ResetCounters();
        netchan_t chan;
        SetupFile(chan, "maps/zero.bsp", 0);

        assert(FALSE == Netchan_CopyFileFragments(&chan));
        assert(0 == g_bzCalls);
        assert(0 == g_saveCalls);
        assert(nullptr == chan.incomingbufs[FRAG_FILE_STREAM]);
        assert(FALSE == chan.incomingready[FRAG_FILE_STREAM]);
        assert(0 == net_message.cursize);
        assert(0 == msg_readcount);
        assert(0 == g_liveAllocs);
    }

    // 2. Mem_Malloc failure for uncompressed buffer is rejected without calling BZ2 or writing.
    {
        ResetCounters();
        netchan_t chan;
        SetupFile(chan, "maps/oom.bsp", 1024);
        g_failNextMalloc = true;

        assert(FALSE == Netchan_CopyFileFragments(&chan));
        assert(0 == g_bzCalls);
        assert(0 == g_saveCalls);
        assert(nullptr == chan.incomingbufs[FRAG_FILE_STREAM]);
        assert(FALSE == chan.incomingready[FRAG_FILE_STREAM]);
        assert(0 == g_liveAllocs);
    }

    // 3. BZ2 decompression failure on normal download does not write corrupt file to disk.
    {
        ResetCounters();
        netchan_t chan;
        SetupFile(chan, "maps/corrupt.bsp", 64);
        g_bzResult = BZ_DATA_ERROR;

        assert(FALSE == Netchan_CopyFileFragments(&chan));
        assert(1 == g_bzCalls);
        assert(0 == g_saveCalls);
        assert(nullptr == chan.incomingbufs[FRAG_FILE_STREAM]);
        assert(FALSE == chan.incomingready[FRAG_FILE_STREAM]);
        assert(0 == g_liveAllocs);
    }

    // 4. BZ2 decompression failure on custom decal ('!') does not replace chan->tempbuffer.
    {
        ResetCounters();
        netchan_t chan;
        char* prior = static_cast<char*>(Mem_Malloc(4));
        std::memcpy(prior, "keep", 4);
        chan.tempbuffer = prior;
        chan.tempbuffersize = 4;

        SetupFile(chan, "!MD5abc", 64);
        g_bzResult = BZ_OUTBUFF_FULL;

        assert(FALSE == Netchan_CopyFileFragments(&chan));
        assert(1 == g_bzCalls);
        assert(prior == chan.tempbuffer);
        assert(4 == chan.tempbuffersize);
        assert(nullptr == chan.incomingbufs[FRAG_FILE_STREAM]);
        assert(FALSE == chan.incomingready[FRAG_FILE_STREAM]);
        Mem_Free(chan.tempbuffer);
        assert(0 == g_liveAllocs);
    }

    // 5. BZ_OK decompression whose actual length is shorter than declared header length is rejected (file).
    {
        ResetCounters();
        netchan_t chan;
        SetupFile(chan, "maps/short.bsp", 32);
        g_bzResult = BZ_OK;
        g_bzOutput = "too-short";

        assert(FALSE == Netchan_CopyFileFragments(&chan));
        assert(1 == g_bzCalls);
        assert(0 == g_saveCalls);
        assert(nullptr == chan.incomingbufs[FRAG_FILE_STREAM]);
        assert(FALSE == chan.incomingready[FRAG_FILE_STREAM]);
        assert(0 == g_liveAllocs);
    }

    // 6. BZ_OK decompression whose actual length is shorter than declared header length is rejected ('!' decal).
    {
        ResetCounters();
        netchan_t chan;
        char* prior = static_cast<char*>(Mem_Malloc(4));
        std::memcpy(prior, "keep", 4);
        chan.tempbuffer = prior;
        chan.tempbuffersize = 4;

        SetupFile(chan, "!MD5short", 32);
        g_bzResult = BZ_OK;
        g_bzOutput = "too-short";

        assert(FALSE == Netchan_CopyFileFragments(&chan));
        assert(1 == g_bzCalls);
        assert(prior == chan.tempbuffer);
        assert(4 == chan.tempbuffersize);
        assert(nullptr == chan.incomingbufs[FRAG_FILE_STREAM]);
        assert(FALSE == chan.incomingready[FRAG_FILE_STREAM]);
        Mem_Free(chan.tempbuffer);
        assert(0 == g_liveAllocs);
    }

    // 7. Valid BZ2 decompression whose actual length matches declared header length writes exact payload.
    {
        ResetCounters();
        netchan_t chan;
        g_bzOutput = "hello-uncompressed";
        SetupFile(chan, "maps/good.bsp", static_cast<unsigned int>(g_bzOutput.size()));
        g_bzResult = BZ_OK;

        assert(TRUE == Netchan_CopyFileFragments(&chan));
        assert(1 == g_bzCalls);
        assert(1 == g_saveCalls);
        assert(std::string("hello-uncompressed") == g_writtenData);
        assert(nullptr == chan.incomingbufs[FRAG_FILE_STREAM]);
        assert(FALSE == chan.incomingready[FRAG_FILE_STREAM]);
        assert(0 == g_liveAllocs);
    }
}
'''


def main():
    client = (ROOT / 'cl_main.cpp').read_text(encoding='utf-8')
    start = client.index('if ( Netchan_CopyFileFragments( &cls.netchan ) )')
    dispatch = client[start:client.index('\n\t}', start)]
    production = [
        extract('net_chan.cpp', 'void Netchan_FlushIncoming( netchan_t* chan, int stream )'),
        extract('net_chan.cpp', 'static void Netchan_DropCopiedFileFragments( netchan_t* chan )'),
        extract('net_chan.cpp', 'qboolean Netchan_CopyFileFragments( netchan_t* chan )'),
        extract('cl_main.cpp', 'void CL_ProcessFile( qboolean successfully_received, const char* filename )\n'),
        'static void DispatchFile() {\n' + dispatch + '\n}',
    ]

    with tempfile.TemporaryDirectory(prefix='goldsrc-netchan-decompress-') as folder:
        work = Path(folder)
        source = work / 'test.cpp'
        source.write_text('\n'.join([STUBS, *production, TESTS]), encoding='utf-8')
        executable = compile_program([source], work / 'test', sanitizers=['address', 'undefined'])
        subprocess.run([str(executable)], cwd=work, check=True)
    print('PASS: file receive, decompression, size checks and signon after failed transfers')


if __name__ == '__main__':
    main()
