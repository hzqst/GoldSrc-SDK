"""Compare App as seen by a VGUI1 client and the library in both ABI modes."""
from pathlib import Path
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from cxx_toolchain import compile_program

VGUI = Path(__file__).resolve().parents[1] / 'GoldSrc-SDK/utils/vgui'
PROBE = r'''
#include <cstdio>
#include <type_traits>
#include <VGUI.h>
// A standalone probe must not export the public header's classes on Windows.
#undef VGUIAPI
#define VGUIAPI
#include <VGUI_App.h>

using vgui::App;

int main()
{
    static_assert(std::is_same_v<decltype(&App::getRegistryInteger), bool (App::*)(const char*, int&)>);
    static_assert(std::is_same_v<decltype(&App::setRegistryInteger), bool (App::*)(const char*, int)>);
    static_assert(std::is_same_v<decltype(&App::getRegistryString), bool (App::*)(const char*, char*, int)>);
    static_assert(std::is_same_v<decltype(&App::setRegistryString), bool (App::*)(const char*, const char*)>);
    std::printf("%zu/%zu", sizeof(App), alignof(App));
}
'''


def main():
    with tempfile.TemporaryDirectory(prefix='goldsrc-vgui1-app-') as folder:
        source = Path(folder) / 'probe.cpp'
        source.write_text(PROBE)
        for mode in (0, 1):
            layouts = []
            for include in (VGUI / 'include', VGUI / 'lib-src/vgui/include'):
                executable = compile_program([source], Path(folder) / 'probe.exe', includes=[include],
                                             defines=[f'VGUI_ABI_COMPAT_MODE={mode}'])
                layouts.append(subprocess.check_output([str(executable)], text=True))
            client, library = layouts
            if client != library:
                raise SystemExit(f'App size/alignment in mode {mode}: client {client}, library {library}')


if __name__ == '__main__':
    main()
