"""Exercise the shared CS parser loop at EOF and after a trailing comment."""
from pathlib import Path
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from cxx_toolchain import compile_program

SOURCE = Path(__file__).resolve().parents[1] / "GoldSrc-SDK/game_shared/cstrike/shared_util.cpp"

TEST = r'''
#include <cassert>
#include <string>
#include <vector>
#include "shared_util.h"

static std::vector<std::string> ParseLine(const char* cursor)
{
    std::vector<std::string> tokens;
    while (SharedTokenWaiting(cursor))
    {
        cursor = SharedParse(cursor);
        const char* token = SharedGetToken();
        if (*token)
            tokens.emplace_back(token);
    }
    return tokens;
}

int main()
{
    assert(!SharedTokenWaiting(nullptr));
    assert((std::vector<std::string>{"kill", "3"} == ParseLine("kill 3")));
    assert((std::vector<std::string>{"kill", "3"} == ParseLine("kill 3 // comment")));
    assert(ParseLine("// comment").empty());
    assert(ParseLine("").empty());
}
'''

with tempfile.TemporaryDirectory() as directory:
    path = Path(directory)
    test = path / "shared_parse.cpp"
    test.write_text(TEST, encoding="utf-8")
    executable = path / "shared_parse.exe"
    defines = ["LINUX"] if sys.platform.startswith("linux") else []
    compile_program([test, SOURCE], executable, includes=[SOURCE.parent.parent], defines=defines)
    subprocess.run([str(executable)], check=True)
