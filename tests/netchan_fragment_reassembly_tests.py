"""Exercise net_chan fragment creation, reassembly, overflow, and file failures."""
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
#include <vector>
#include <string>

#ifndef _WIN32
#define _stricmp strcasecmp
#include <strings.h>
#endif

using byte = unsigned char;
using int32 = std::int32_t;
using qboolean = int;
constexpr qboolean FALSE = 0;
constexpr qboolean TRUE = 1;
constexpr int MAX_PATH = 260;
constexpr int FRAG_NORMAL_STREAM = 0;
constexpr int FRAG_FILE_STREAM = 1;
constexpr int MAX_STREAMS = 2;
constexpr int FRAGMENT_SIZE = 1400;
constexpr int BZ_OK = 0;
constexpr std::uint16_t FSB_ALLOWOVERFLOW = 1;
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
    qboolean iscompressed = FALSE, isbuffer = FALSE, isfile = FALSE;
    int foffset = 0, size = 0;
    char filename[MAX_PATH] = {};
};

struct fragbufwaiting_t {
    fragbufwaiting_t* next = nullptr;
    int fragbufcount = 0;
    fragbuf_t* fragbufs = nullptr;
};

static int g_chunksize = 128;
static int Blocksize(int) { return g_chunksize; }
struct netchan_t {
    int (*pfnNetchan_Blocksize)(int) = Blocksize;
    int connection_status = 0, remote_address = 0;
    fragbufwaiting_t* waitlist[MAX_STREAMS] = {};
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
static qboolean g_bIsDedicatedServer = FALSE;
static struct { float value = 1.0f; } cl_allow_download;

static int g_liveAllocs = 0;
static int g_bzDecompressCalls = 0;
static bool g_openSucceeds = false;
static bool g_compress = false;
static bool g_cachedCompressed = false;
static std::vector<byte> g_fileData, g_compressedData;
static int g_openFiles = 0;
static int g_warnings = 0;
static struct { float value = 1024 * 1024; } sv_filetransfermaxsize;
static struct { float value = 0; } sv_filetransfercompression;

static void* Mem_Malloc(size_t n) { ++g_liveAllocs; return std::malloc(n); }
static void* Mem_ZeroMalloc(size_t n) { ++g_liveAllocs; return std::calloc(1, n); }
static void Mem_Free(void* p) { if (p) { --g_liveAllocs; std::free(p); } }

static void Con_Printf(const char*, ...) { ++g_warnings; }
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
static void FS_CreateDirHierarchy(const char*, const char*) {}
static FileHandle_t FS_OpenPathID(const char*, const char*, const char*)
{
    return g_openSucceeds ? reinterpret_cast<FileHandle_t>(1) : nullptr;
}
static void FS_Write(const void*, int, int, FileHandle_t) {}
static void FS_Close(FileHandle_t) { --g_openFiles; }
static const char* NET_AdrToString(int) { return "test"; }
static int32 FS_GetFileTime(const char* name)
{
    return std::strstr(name, ".ztmp") ? (g_cachedCompressed ? 2 : 0) : 1;
}
static FileHandle_t FS_Open(const char* name, const char*)
{
    ++g_openFiles;
    return reinterpret_cast<FileHandle_t>(static_cast<std::uintptr_t>(std::strstr(name, ".ztmp") ? 2 : 1));
}
static int FS_Size(FileHandle_t file)
{
    return static_cast<int>((file == reinterpret_cast<FileHandle_t>(2) ? g_compressedData : g_fileData).size());
}
static void FS_Read(void* dest, int size, int count, FileHandle_t)
{
    assert(size >= 0 && size * count <= static_cast<int>(g_fileData.size()));
    std::memcpy(dest, g_fileData.data(), size * count);
}
static int BZ2_bzBuffToBuffCompress(char* dest, unsigned int* size, char*, unsigned int, int, int, int)
{
    if (!g_compress) return -8;
    assert(g_compressedData.size() <= *size);
    std::memcpy(dest, g_compressedData.data(), g_compressedData.size());
    *size = static_cast<unsigned int>(g_compressedData.size());
    return BZ_OK;
}

static void SZ_Clear(sizebuf_t* sb) { sb->cursize = 0; sb->flags &= ~FSB_OVERFLOWED; }
static bool SZ_HasSpace(sizebuf_t* sb, int length) { return sb->cursize + length <= sb->maxsize; }
static void SZ_Write(sizebuf_t* sb, const void* src, int length)
{
    assert(length >= 0);
    assert(sb->cursize + length <= sb->maxsize);
    std::memcpy(sb->data + sb->cursize, src, length);
    sb->cursize += length;
}
static void MSG_WriteString(sizebuf_t* sb, const char* s) { SZ_Write(sb, s, static_cast<int>(std::strlen(s)) + 1); }
static void MSG_WriteLong(sizebuf_t* sb, int value)
{
    byte data[4];
    for (int i = 0; i < 4; ++i) data[i] = static_cast<byte>(static_cast<unsigned>(value) >> (8 * i));
    SZ_Write(sb, data, sizeof(data));
}
static void MSG_WriteBuf(sizebuf_t* sb, int size, const void* data) { SZ_Write(sb, data, size); }
static void MSG_BeginReading() { msg_readcount = 0; }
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
    out[i] = 0;
    return out;
}
static int MSG_ReadLong()
{
    unsigned v = 0;
    for (int i = 0; i < 4; ++i)
        v |= static_cast<unsigned>(net_message.data[msg_readcount++]) << (i * 8);
    return static_cast<int>(v);
}

static int BZ2_bzBuffToBuffDecompress(char*, unsigned int*, char*, unsigned int, int, int)
{
    ++g_bzDecompressCalls;
    return 0;
}
'''

TESTS = r'''
static void TestFileCreation()
{
    char filename[] = "!MD500000000000000000000000000000000";
    for (bool fromBuffer : {false, true})
    for (bool compressed : {false, true})
    {
        const char* format = compressed ? "bz2" : "uncompressed";
        const int headerSize = static_cast<int>(std::strlen(filename) + 1 + std::strlen(format) + 1 + sizeof(int32));
        // Tiny, exact-header-sized, single-fragment boundary, and multiple-fragment payloads.
        for (int payloadSize : {1, headerSize - 1, headerSize, 128 - headerSize, 129 - headerSize, 300})
        for (int chunkSize : {16, headerSize - 1, headerSize, 128})
        {
            g_chunksize = chunkSize;
            g_compress = compressed;
            g_cachedCompressed = compressed;
            g_fileData.resize(compressed ? payloadSize + 20 : payloadSize);
            g_compressedData.resize(payloadSize);
            for (size_t i = 0; i < g_fileData.size(); ++i) g_fileData[i] = static_cast<byte>(i);
            for (size_t i = 0; i < g_compressedData.size(); ++i) g_compressedData[i] = static_cast<byte>(i + 17);
            const auto original = g_fileData;
            const auto& payload = compressed ? g_compressedData : g_fileData;
            netchan_t chan;
            g_warnings = 0;
            int result = 0;
            if (fromBuffer)
                Netchan_CreateFileFragmentsFromBuffer(FALSE, &chan, filename, g_fileData.data(), static_cast<int>(g_fileData.size()));
            else
                result = Netchan_CreateFileFragments(FALSE, &chan, filename);
            assert(0 == g_openFiles);
            assert(original == g_fileData);
            if (chunkSize < headerSize)
            {
                assert(0 == result);
                assert(nullptr == chan.waitlist[FRAG_FILE_STREAM]);
                assert(1 == g_warnings);
                assert(0 == g_liveAllocs);
                continue;
            }
            if (!fromBuffer) assert(1 == result);
            auto* wait = chan.waitlist[FRAG_FILE_STREAM];
            assert(nullptr != wait);
            assert(nullptr == wait->next);
            const int expectedCount = (headerSize + payloadSize + chunkSize - 1) / chunkSize;
            assert(expectedCount == wait->fragbufcount);
            // Only the queue and fragments may remain allocated, never the compression copy.
            assert(1 + expectedCount == g_liveAllocs);
            int pos = 0, id = 1;
            std::vector<byte> wire;
            for (auto* frag = wait->fragbufs; frag;)
            {
                assert(id++ == frag->bufferid);
                assert(TRUE == frag->isfile);
                assert(pos == frag->foffset);
                assert(0 <= frag->size);
                assert(payloadSize - pos >= frag->size);
                int totalSize = frag->frag_message.cursize + (fromBuffer ? 0 : frag->size);
                assert(chunkSize >= totalSize);
                wire.insert(wire.end(), frag->frag_message.data, frag->frag_message.data + frag->frag_message.cursize);
                if (!fromBuffer)
                {
                    assert(compressed == static_cast<bool>(frag->iscompressed));
                    assert(std::string(filename) == frag->filename);
                    wire.insert(wire.end(), payload.begin() + pos, payload.begin() + pos + frag->size);
                }
                pos += frag->size;
                auto* next = frag->next;
                Mem_Free(frag);
                frag = next;
            }
            assert(payloadSize == pos);
            std::vector<byte> expected;
            auto appendString = [&](const char* s) { expected.insert(expected.end(), s, s + std::strlen(s) + 1); };
            appendString(filename);
            appendString(format);
            for (int i = 0; i < 4; ++i) expected.push_back(static_cast<byte>(g_fileData.size() >> (8 * i)));
            expected.insert(expected.end(), payload.begin(), payload.end());
            assert(expected == wire);
            Mem_Free(wait);
            assert(0 == g_liveAllocs);
        }
    }
    g_cachedCompressed = false;
    // A successful disk request must produce a fragment or the client waits forever.
    g_fileData.clear();
    sv_filetransfercompression.value = 0;
    for (bool cached : {false, true}) {
        g_cachedCompressed = cached;
        netchan_t empty;
        assert(0 == Netchan_CreateFileFragments(TRUE, &empty, filename));
        assert(nullptr == empty.waitlist[FRAG_FILE_STREAM]);
        assert(0 == g_openFiles && 0 == g_liveAllocs);
    }
    g_cachedCompressed = false;
    // Empty buffers remain a no-op.
    netchan_t chan;
    Netchan_CreateFileFragmentsFromBuffer(FALSE, &chan, filename, nullptr, 0);
    assert(nullptr == chan.waitlist[FRAG_FILE_STREAM]);
    assert(0 == g_liveAllocs);
}

static fragbuf_t* MakeFrag(int seqId, int total, const void* data, int len)
{
    fragbuf_t* b = static_cast<fragbuf_t*>(Mem_ZeroMalloc(sizeof(fragbuf_t)));
    b->bufferid = (seqId << 16) | total;
    b->frag_message.data = b->frag_message_buf;
    b->frag_message.maxsize = FRAGMENT_SIZE;
    b->frag_message.cursize = len;
    if (data && len > 0)
        std::memcpy(b->frag_message_buf, data, len);
    return b;
}

int main()
{
    TestFileCreation();
    // 1. Netchan_AddBufferToList: out-of-order insertion (3, 1, 2) and (1, 3, 2) keeps every node sorted.
    for (auto order : { std::vector<int>{3, 1, 2}, std::vector<int>{1, 3, 2}, std::vector<int>{2, 1, 3} })
    {
        fragbuf_t* head = nullptr;
        for (int id : order)
            Netchan_AddBufferToList(&head, MakeFrag(id, 3, nullptr, 0));

        std::vector<int> got;
        for (fragbuf_t* p = head; p;)
        {
            got.push_back(p->bufferid >> 16);
            fragbuf_t* next = p->next;
            Mem_Free(p);
            p = next;
        }
        assert((std::vector<int>{1, 2, 3}) == got);
        assert(0 == g_liveAllocs);
    }

    // 2. Netchan_CopyNormalFragments: oversized stream fails without decompressing stale BZ2 header.
    {
        netchan_t chan;
        const byte firstPayload[8] = { 'B', 'Z', '2', 0, 1, 2, 3, 4 };
        std::vector<byte> huge(300, 0x55);
        fragbuf_t* f1 = MakeFrag(1, 2, firstPayload, sizeof(firstPayload));
        fragbuf_t* f2 = MakeFrag(2, 2, huge.data(), static_cast<int>(huge.size()));
        f1->next = f2;
        chan.incomingbufs[FRAG_NORMAL_STREAM] = f1;
        chan.incomingready[FRAG_NORMAL_STREAM] = TRUE;

        g_bzDecompressCalls = 0;
        assert(FALSE == Netchan_CopyNormalFragments(&chan));
        assert(0 == g_bzDecompressCalls);
        assert(nullptr == chan.incomingbufs[FRAG_NORMAL_STREAM]);
        assert(FALSE == chan.incomingready[FRAG_NORMAL_STREAM]);
        assert(0 == g_liveAllocs);
    }

    // 3. Netchan_CopyFileFragments: FS_OpenPathID failure does NOT double-free fragments and does NOT leak buffer.
    {
        netchan_t chan;
        std::vector<byte> chunk;
        auto pushStr = [&](const char* s) {
            chunk.insert(chunk.end(), reinterpret_cast<const byte*>(s), reinterpret_cast<const byte*>(s) + std::strlen(s) + 1);
        };
        pushStr("maps/test.txt");
        pushStr("uncompressed");
        for (int i = 0; i < 4; ++i) chunk.push_back(i == 0 ? 4 : 0);
        chunk.insert(chunk.end(), {'t', 'e', 's', 't'});

        fragbuf_t* f1 = MakeFrag(1, 1, chunk.data(), static_cast<int>(chunk.size()));
        chan.incomingbufs[FRAG_FILE_STREAM] = f1;
        chan.incomingready[FRAG_FILE_STREAM] = TRUE;
        g_openSucceeds = false;

        assert(FALSE == Netchan_CopyFileFragments(&chan));
        assert(nullptr == chan.incomingbufs[FRAG_FILE_STREAM]);
        assert(FALSE == chan.incomingready[FRAG_FILE_STREAM]);
        assert(0 == g_liveAllocs);
    }
}
'''


def main():
    production = [
        extract('net_chan.cpp', 'fragbuf_t* Netchan_AllocFragbuf()'),
        extract('net_chan.cpp', 'void Netchan_AddFragbufToTail( fragbufwaiting_t* wait, fragbuf_t* buf )'),
        extract('net_chan.cpp', 'int Netchan_CreateFileFragments( qboolean, netchan_t* chan, char* filename )'),
        extract('net_chan.cpp', 'void Netchan_CreateFileFragmentsFromBuffer('),
        extract('net_chan.cpp', 'void Netchan_FlushIncoming( netchan_t* chan, int stream )'),
        extract('net_chan.cpp', 'static void Netchan_DropCopiedFileFragments( netchan_t* chan )'),
        extract('net_chan.cpp', 'qboolean Netchan_CopyFileFragments( netchan_t* chan )'),
        extract('net_chan.cpp', 'qboolean Netchan_CopyNormalFragments( netchan_t* chan )'),
        extract('net_chan.cpp', 'void Netchan_AddBufferToList( fragbuf_t** pplist, fragbuf_t* pbuf )\n{'),
    ]
    # Also verify Netchan_Process flushes incoming stream on fragment overflow.
    net_chan_src = (ROOT / 'net_chan.cpp').read_text(encoding='utf-8')
    proc_start = net_chan_src.index('if ( pbuf->frag_message.flags & FSB_OVERFLOWED )')
    proc_block = net_chan_src[proc_start:net_chan_src.index('\n\t\t\t\t}', proc_start) + 6]
    assert 'Netchan_FlushIncoming( chan, i );' in proc_block, 'Netchan_Process must flush on overflow'

    with tempfile.TemporaryDirectory(prefix='goldsrc-netchan-frag-') as folder:
        work = Path(folder)
        source = work / 'test.cpp'
        source.write_text('\n'.join([STUBS, *production, TESTS]), encoding='utf-8')
        executable = compile_program([source], work / 'test', sanitizers=['address', 'undefined'])
        subprocess.run([str(executable)], cwd=work, check=True)
    print('PASS: net_chan file creation boundaries and ownership, reassembly, overflow, and file open failure')


if __name__ == '__main__':
    main()
