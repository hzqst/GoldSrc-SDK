"""Compile the engine WAV parser and test file buffers against a guard page."""
from pathlib import Path
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from cxx_toolchain import compile_program

TESTS = Path(__file__).resolve().parent


def main():
    source = (TESTS.parent / "GoldSrc-SDK/engine/snd_mem.cpp").read_text(encoding="utf-8")
    chunk_reader = source[source.index("byte* data_p;"):source.index("sfxcache_t* S_LoadStreamSound(")]
    start = source.index("qboolean GetWavinfo( char* name, byte* wav, int wavlength, wavinfo_t* info )")
    wav_info = source[start:source.index("\n}", start) + 2]
    # The original helpers take char*, but only read the chunk names.
    adapters = """
static void FindChunk(const char* name) { FindChunk(const_cast<char*>(name)); }
static void FindNextChunk(const char* name) { FindNextChunk(const_cast<char*>(name)); }
"""
    fixture = (TESTS / "wav_parsing_cases.cpp").read_text(encoding="utf-8")
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory)
        program = path / "wav_parsing.cpp"
        program.write_text(fixture.replace("// PRODUCTION_PARSER", chunk_reader + adapters + wav_info),
                           encoding="utf-8")
        executable = compile_program([program], path / "wav_parsing", includes=[TESTS],
                                     defines=["NOMINMAX"], sanitizers=["address", "undefined"])
        for case in ("legacy", "truncated", "malformed", "loops", "stream"):
            subprocess.run([str(executable), case], check=True, cwd=path)
            print(f"PASS: {case}")


if __name__ == "__main__":
    main()
