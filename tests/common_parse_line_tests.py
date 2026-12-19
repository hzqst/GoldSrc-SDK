"""Exercise production COM_ParseLine termination, high bytes and token boundaries."""
from pathlib import Path
import re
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
#include <string>
static int s_com_token_unget;
char com_token[COM_TOKEN_SIZE];
'''

TESTS = r'''
int main(int argc, char** argv)
{
 assert(2 == argc);
 const std::string mode = argv[1];
 if (mode == "empty") {
  // Bytes following the terminator must never be parsed as part of this input.
  const char empty[] = "\0past\nnext";
  std::strcpy(com_token, "previous");
  assert(nullptr == COM_ParseLine(empty));
  assert('\0' == com_token[0]);
  const char terminator[] = "";
  assert(nullptr == COM_ParseLine(terminator));
  assert(nullptr == COM_ParseLine(nullptr));
 } else if (mode == "high_bytes") {
  const char text[] = "say \xE4\xBD\xA0\xE5\xA5\xBD world\r\nnext";
  const char* next = COM_ParseLine(text);
  assert(std::string("say \xE4\xBD\xA0\xE5\xA5\xBD world") == com_token);
  assert(nullptr != next && std::string("next") == next);
  assert(nullptr == COM_ParseLine("\xC3\xA9t\xC3\xA9"));
  assert(std::string("\xC3\xA9t\xC3\xA9") == com_token);
  // Preserve every high byte, including bytes that are not valid UTF-8.
  const char bytes[] = {'a', static_cast<char>(0xff), 'z', 0};
  assert(nullptr == COM_ParseLine(bytes));
  assert(std::string(bytes) == com_token);
 } else if (mode == "boundaries") {
  const char* next = COM_ParseLine("first\r\n\tnext");
  assert(std::string("first") == com_token);
  assert(nullptr != next && std::string("next") == next);
  assert(nullptr == COM_ParseLine("last\n"));
  assert(std::string("last") == com_token);
  const std::string longLine(COM_TOKEN_SIZE + 3, 'x');
  next = COM_ParseLine(longLine.c_str());
  assert(longLine.c_str() + COM_TOKEN_SIZE - 1 == next);
  assert(std::string(COM_TOKEN_SIZE - 1, 'x') == com_token);
  assert(nullptr == COM_ParseLine(next));
  assert(std::string(4, 'x') == com_token);
  std::strcpy(com_token, "saved");
  COM_UngetToken();
  const char pending[] = "pending";
  assert(pending == COM_ParseLine(pending));
  assert(std::string("saved") == com_token);
  assert(0 == s_com_token_unget);
  assert(nullptr == COM_ParseLine(pending));
  assert(std::string("pending") == com_token);
 } else {
  return 1;
 }
}
'''


def main():
    source = (ROOT / 'common.cpp').read_text(encoding='utf-8')
    header = (ROOT / 'common.h').read_text(encoding='utf-8')
    token_size = re.search(r'^#define COM_TOKEN_SIZE\s+\d+', header, re.MULTILINE).group(0)
    production = []
    for signature in ('const char* COM_ParseLine( const char* data )\n', 'void COM_UngetToken()\n'):
        start = source.index(signature)
        production.append(source[start:source.index('\n}', start) + 2])
    with tempfile.TemporaryDirectory(prefix='goldsrc-common-parse-line-') as folder:
        work = Path(folder)
        test = work / 'test.cpp'
        test.write_text('\n'.join([token_size, STUBS, *production, TESTS]), encoding='utf-8')
        executable = compile_program([test], work / 'test', sanitizers=['address', 'undefined'])
        cases = sys.argv[1:] or ['empty', 'high_bytes', 'boundaries']
        for case in cases:
            subprocess.run([str(executable), case], cwd=work, check=True)
            print('PASS: COM_ParseLine', case, flush=True)


if __name__ == '__main__':
    main()
