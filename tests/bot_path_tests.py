"""Regression tests for bot path lookups past the end of the path and the distance to a navigation area."""
from pathlib import Path
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
TESTS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS_DIR))
from cxx_toolchain import compile_program

SDK_ROOT = TESTS_DIR.parent / 'GoldSrc-SDK'
NAV_AREAS = ('cstrike/game_shared/bot/nav_area.cpp', 'game_shared/bot/nav_area.cpp')


def extract(relpath, signature):
    source = (SDK_ROOT / relpath).read_text(encoding='utf-8')
    start = source.index(signature)
    return source[start:source.index('\n}', start) + 2]


def main():
    bot_functions = [
        extract('cstrike/dlls/bot/cs_bot_weapon.cpp', 'bool CCSBot::FindGrenadeTossPathTarget('),
        extract('cstrike/dlls/bot/cs_bot_pathfind.cpp', 'int CCSBot::FindClosestPointOnPath('),
    ]
    for nav_area in NAV_AREAS:
        with tempfile.TemporaryDirectory(prefix='goldsrc-bot-path-') as folder:
            work = Path(folder)
            functions = bot_functions + [extract(nav_area, 'float CNavArea::GetDistanceSquaredToPoint(')]
            (work / 'bot_path.inc').write_text('\n'.join(functions) + '\n', encoding='utf-8')
            executable = compile_program([TESTS_DIR / 'bot_path_cases.cpp'], work / 'test',
                                         includes=[work, SDK_ROOT], sanitizers=['address', 'undefined'])
            subprocess.run([str(executable)], cwd=work, check=True)
    print('PASS: bot path lookups stay on the path and area distances are right on every side')


if __name__ == '__main__':
    main()
