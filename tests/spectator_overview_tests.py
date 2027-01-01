"""Exercise the clients' overview loaders and free-map cameras without a game installation."""
from pathlib import Path
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from cxx_toolchain import compile_program

ROOT = Path(__file__).resolve().parents[1] / 'GoldSrc-SDK'
CLIENTS = ('cstrike', 'valve', 'bshift', 'czeror', 'dmc', 'dod', 'gearbox', 'tfc')


def extract(path, signature):
    source = path.read_text(encoding='utf-8')
    start = source.index(signature)
    return source[start:source.index('\n}', start) + 2]


def main():
    with tempfile.TemporaryDirectory() as folder:
        work = Path(folder)
        for client in CLIENTS:
            directory = ROOT / client / 'cl_dll'
            functions = extract(directory / 'hud_spectator.cpp', 'bool CHudSpectator::ParseOverviewFile(')
            if client == 'gearbox':
                functions += '\n' + extract(directory / 'hud_spectator.cpp', 'void CHudSpectator::GetMapPosition(')
            else:
                functions += '\n' + extract(directory / 'view.cpp', 'void V_GetMapFreePosition(')
            (work / 'overview.inc').write_text(functions, encoding='utf-8')
            program = compile_program([Path(__file__).with_suffix('.cpp')], work / client,
                                      includes=[work, ROOT / 'game_shared'],
                                      defines=['GEARBOX'] if client == 'gearbox' else [],
                                      sanitizers=['address', 'undefined'])
            subprocess.run([str(program)], cwd=work, check=True)
            print(f'PASS: {client} spectator overview')


if __name__ == '__main__':
    main()
