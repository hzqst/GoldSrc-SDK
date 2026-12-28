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


filesystem = (ROOT / 'engine/filesystem.cpp').read_text(encoding='utf-8')
run(r'''
#include <cassert>
#include <chrono>
#include <cstdio>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <string>
#ifndef _WIN32
#include <cerrno>
#include <fcntl.h>
#include <strings.h>
#include <unistd.h>
#endif
namespace fs = std::filesystem;
using FileHandle_t = FILE*;
static char s_downloadDirectory[] = "downloads";
static bool shortWrite, flushError;
static int collisions;
static std::string stale;
static void COM_FixSlashes(char* path) {
    for (; *path; ++path) if (*path == '\\') *path = '/';
}
static fs::path local(const char* name, const char* pathID) {
    assert(0 == std::strcmp("GAMEDOWNLOAD", pathID));
    std::string path = name;
    if (path.find("Maps/") == 0) path[0] = 'm';
    return fs::path(s_downloadDirectory) / path;
}
static void FS_CreateDirHierarchy(const char* name, const char* pathID) {
    fs::create_directories(local(name, pathID));
}
static FILE* FS_OpenPathID(const char* name, const char* mode, const char* pathID) {
    std::string path = local(name, pathID).string();
    if (collisions > 0) {
        --collisions;
        stale = path;
        std::ofstream(path) << "old";
    }
    return std::fopen(path.c_str(), mode);
}
static int FS_Write(const void* data, int size, int count, FILE* file) {
    assert(1 == count);
    return static_cast<int>(std::fwrite(data, 1, shortWrite ? size - 1 : size, file));
}
static void FS_Flush(FILE* file) { std::fflush(file); }
static bool FS_IsOk(FILE* file) { return !flushError && !std::ferror(file); }
static void FS_Close(FILE* file) { std::fclose(file); }
static void FS_RemoveFile(const char* name, const char* pathID) { fs::remove(local(name, pathID)); }
static std::string readFile(const std::string& path) {
    std::ifstream file(path, std::ios::binary);
    return std::string(std::istreambuf_iterator<char>(file), std::istreambuf_iterator<char>());
}
''' + extract(filesystem, 'static std::string FS_DownloadDirectory(') + '\n' +
    extract(filesystem, 'static bool FS_PublishDownload(') + '\n' +
    extract(filesystem, 'bool FS_SaveDownload(') + r'''
int main()
{
    const char payload[] = {'a', 0, 'b'};
    assert(FS_SaveDownload("root.wad", payload, sizeof(payload)));
    assert(std::string(payload, sizeof(payload)) == readFile("downloads/root.wad"));
    assert(!FS_SaveDownload("root.wad", "new", 3));
    assert(std::string(payload, sizeof(payload)) == readFile("downloads/root.wad"));

    shortWrite = true;
    assert(!FS_SaveDownload("maps/test.bsp", payload, sizeof(payload)));
    assert(fs::is_empty("downloads/maps"));
    shortWrite = false;
    flushError = true;
    assert(!FS_SaveDownload("maps/test.bsp", payload, sizeof(payload)));
    assert(fs::is_empty("downloads/maps"));
    flushError = false;

    collisions = 1;
    assert(FS_SaveDownload("maps\\test.bsp", payload, sizeof(payload)));
    assert("old" == readFile(stale));
    assert(std::string(payload, sizeof(payload)) == readFile("downloads/maps/test.bsp"));
    assert(FS_SaveDownload("Maps/other.bsp", payload, sizeof(payload)));
    assert(std::string(payload, sizeof(payload)) == readFile("downloads/maps/other.bsp"));
    for (const auto& item : fs::recursive_directory_iterator("downloads"))
        if (item.path().extension() == ".tmp") assert(fs::equivalent(item.path(), stale));
}
''')
