#include "guarded_bytes.h"
#include <algorithm>
#include <climits>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <stdexcept>
#include <string>
#include <vector>

using byte = unsigned char;
struct wavinfo_t
{
    int rate, width, channels, loopstart, samples, dataofs;
};
#define Q_memset  std::memset
#define Q_memcpy  std::memcpy
#define Q_strncmp std::strncmp
static void Con_Printf(const char*, ...) {}
using qboolean = int;
#ifndef _WIN32
constexpr qboolean TRUE = 1, FALSE = 0;
#endif
constexpr char CHAR_STREAM = '*';
static byte* iff_data;
static byte* iff_end;
static byte* last_chunk;

// PRODUCTION_PARSER

static constexpr unsigned ChunkHeaderBytes = 8;
static constexpr unsigned FormatBytes      = 16;
static constexpr unsigned SampleRate       = 22050;
static constexpr unsigned SampleCount      = 3;
static constexpr unsigned DataOffset       = 44;
static constexpr unsigned RiffLengthOffset = 4;
static constexpr unsigned DataChunkOffset  = DataOffset - ChunkHeaderBytes;

static void Check(bool bCondition)
{
    if (!bCondition)
        throw std::runtime_error("WAV assertion failed");
}

static void Put(std::vector<byte>& bytes, unsigned offset, unsigned value)
{
    for (unsigned i = 0; i < sizeof(value); ++i)
        bytes.at(offset + i) = static_cast<byte>(value >> (i * 8));
}

static void Chunk(std::vector<byte>& bytes, const char* tag, const std::vector<byte>& payload, bool bPad = true)
{
    const auto offset = bytes.size();
    bytes.insert(bytes.end(), tag, tag + 4);
    bytes.resize(bytes.size() + sizeof(unsigned));
    Put(bytes, static_cast<unsigned>(offset + 4), static_cast<unsigned>(payload.size()));
    bytes.insert(bytes.end(), payload.begin(), payload.end());
    if (bPad && (payload.size() & 1))
        bytes.push_back(0);
}

static std::vector<byte> Wave(bool bPad = true)
{
    std::vector<byte> bytes{'R', 'I', 'F', 'F', 0, 0, 0, 0, 'W', 'A', 'V', 'E'};
    std::vector<byte> format(FormatBytes);
    format[0] = format[2] = format[12] = 1;
    format[14]                         = 8;
    Put(format, 4, SampleRate);
    Put(format, 8, SampleRate);
    Chunk(bytes, "fmt ", format);
    Chunk(bytes, "data", std::vector<byte>(SampleCount, 128), bPad);
    Chunk(bytes, "LIST", {'I', 'N', 'F', 'O'});
    Put(bytes, 4, static_cast<unsigned>(bytes.size() - ChunkHeaderBytes));
    return bytes;
}

static wavinfo_t Parse(const std::vector<byte>& bytes, const char* name = "test.wav")
{
    const CGuardedBytes input(bytes.size());
    if (!bytes.empty())
        std::memcpy(input.GetData(), bytes.data(), bytes.size());
    wavinfo_t result{};
    if (!GetWavinfo(const_cast<char*>(name), input.GetData(), static_cast<int>(bytes.size()), &result))
        return {};
    return result;
}

int main(int argc, char** argv)
{
    try
    {
        Check(argc == 2);
        const std::string test = argv[1];
        if (test == "legacy")
        {
            for (bool bPad : {false, true})
            {
                const auto info = Parse(Wave(bPad));
                Check(SampleCount == info.samples && SampleRate == info.rate && DataOffset == info.dataofs);
                Check(1 == info.width && 1 == info.channels && -1 == info.loopstart);
            }
            // A shipped variant also overstates the trailing LIST/RIFF lengths.
            auto wave = Wave(false);
            Put(wave, DataOffset + SampleCount + 4, 12);
            Put(wave, 4, static_cast<unsigned>(wave.size()));
            Check(SampleCount == Parse(wave).samples);
        }
        else if (test == "truncated")
        {
            const auto wave = Wave();
            for (unsigned size = 0; size < wave.size(); ++size)
            {
                const auto info = Parse({wave.begin(), wave.begin() + size});
                if (size < DataOffset + SampleCount)
                    Check(0 == info.channels);
            }
            char name[] = "test";
            wavinfo_t info{};
            Check(!GetWavinfo(name, nullptr, 0, &info));
            byte input{};
            Check(!GetWavinfo(name, &input, -1, &info));
        }
        else if (test == "malformed")
        {
            for (unsigned length : {0u, 1u, 0x49000000u, 0x7fffffffu, 0xffffffffu})
            {
                auto wave = Wave();
                Put(wave, 16, length);
                Check(0 == Parse(wave).channels);
                wave = Wave();
                Put(wave, 40, length);
                if (length > SampleCount)
                    Check(0 == Parse(wave).channels);
            }
            for (unsigned bits : {0u, 7u, 24u, 32u})
            {
                auto wave = Wave();
                wave[34]  = static_cast<byte>(bits);
                Check(0 == Parse(wave).channels);
            }
            auto wave = Wave();
            Put(wave, 24, 0);
            Check(0 == Parse(wave).channels);
            wave = Wave();
            Put(wave, 4, 4); // Physical trailing bytes are outside this RIFF form.
            Check(0 == Parse(wave).channels);
            wave     = Wave();
            wave[20] = 3; // IEEE float is not PCM.
            Check(0 == Parse(wave).channels);
        }
        else if (test == "loops")
        {
            auto              wave = Wave();
            std::vector<byte> cue(28);
            Put(cue, 24, 1);
            Chunk(wave, "cue ", cue);
            std::vector<byte> list(24);
            Put(list, 16, 2);
            std::memcpy(list.data() + 20, "mark", 4);
            Chunk(wave, "LIST", list);
            Put(wave, 4, static_cast<unsigned>(wave.size() - ChunkHeaderBytes));
            const auto info = Parse(wave);
            Check(1 == info.loopstart && SampleCount == info.samples);
            Put(wave, static_cast<unsigned>(wave.size() - list.size() + 16), 0x7fffffffu);
            Check(0 == Parse(wave).channels);
            // The LIST after a cue must fit completely, not just its mark.
            auto truncatedList = wave;
            truncatedList.pop_back();
            Check(0 == Parse(truncatedList).channels);
            for (unsigned length = 0; length < cue.size(); ++length)
            {
                auto shortCue = Wave();
                Chunk(shortCue, "cue ", std::vector<byte>(length));
                Put(shortCue, 4, static_cast<unsigned>(shortCue.size() - ChunkHeaderBytes));
                Check(0 == Parse(shortCue).channels);
            }
        }
        else if (test == "stream")
        {
            auto wave = Wave();
            wave.resize(DataOffset + 1);
            Check(SampleCount == Parse(wave, "*stream.wav").samples);
            Check(0 == Parse(wave).channels);
            // The prefix may end inside the data chunk, but the RIFF form may not.
            const auto riffLengthToDataEnd = DataChunkOffset + SampleCount;
            Put(wave, RiffLengthOffset, riffLengthToDataEnd);
            Check(SampleCount == Parse(wave, "*stream.wav").samples);
            Put(wave, RiffLengthOffset, riffLengthToDataEnd - 1);
            Check(0 == Parse(wave, "*stream.wav").channels);
            Put(wave, RiffLengthOffset, DataChunkOffset);
            Check(0 == Parse(wave, "*stream.wav").channels);
        }
        else
            Check(false);
    }
    catch (const std::exception& error)
    {
        std::fprintf(stderr, "%s\n", error.what());
        return EXIT_FAILURE;
    }
    return EXIT_SUCCESS;
}
