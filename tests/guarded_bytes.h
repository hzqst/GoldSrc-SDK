// Guarded memory of the standalone regressions: the usable bytes lie next to a no-access page, so reading or
// writing one byte past that side of them faults. Used by the standalone compiler regressions.
#pragma once

#ifdef _WIN32
#    include <windows.h>
#else
#    include <sys/mman.h>
#    include <unistd.h>
#endif
#include <cstddef>
#include <stdexcept>

// Which side of the usable bytes the no-access page is on
enum class GuardPlacement
{
    After, // the byte after the last usable byte faults
    Before // the byte before the first usable byte faults
};

class CGuardedBytes
{
public:
    // pAddressHint asks for the mapping at that address (Windows requires it to be free); null lets the system choose
    explicit CGuardedBytes(std::size_t bytes, GuardPlacement placement = GuardPlacement::After, void* pAddressHint = nullptr)
    {
        const std::size_t pageBytes = GetPageBytes();
        const std::size_t dataPages = (bytes + pageBytes - 1) / pageBytes;
        m_MappedBytes               = (dataPages + 1) * pageBytes;
#ifdef _WIN32
        m_pMemory = static_cast<unsigned char*>(VirtualAlloc(pAddressHint, m_MappedBytes, MEM_RESERVE | MEM_COMMIT, PAGE_READWRITE));
#else
        void* pMemory = mmap(pAddressHint, m_MappedBytes, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
        m_pMemory     = pMemory == MAP_FAILED ? nullptr : static_cast<unsigned char*>(pMemory);
#endif
        if (!m_pMemory)
            throw std::runtime_error("guarded allocation failed");

        const bool     bGuardAfter = placement == GuardPlacement::After;
        unsigned char* pGuardPage  = bGuardAfter ? m_pMemory + dataPages * pageBytes : m_pMemory;
        m_pData                    = bGuardAfter ? pGuardPage - bytes : m_pMemory + pageBytes;
#ifdef _WIN32
        DWORD      oldProtection = 0;
        const bool bProtected    = VirtualProtect(pGuardPage, pageBytes, PAGE_NOACCESS, &oldProtection) != 0;
#else
        const bool bProtected = mprotect(pGuardPage, pageBytes, PROT_NONE) == 0;
#endif
        if (!bProtected)
        {
            Release();
            throw std::runtime_error("guard page protection failed");
        }
    }

    ~CGuardedBytes()
    {
        Release();
    }

    CGuardedBytes(const CGuardedBytes&)            = delete;
    CGuardedBytes& operator=(const CGuardedBytes&) = delete;

    unsigned char* GetData() const
    {
        return m_pData;
    }

private:
    static std::size_t GetPageBytes()
    {
#ifdef _WIN32
        SYSTEM_INFO system{};
        GetSystemInfo(&system);
        return system.dwPageSize;
#else
        return static_cast<std::size_t>(sysconf(_SC_PAGESIZE));
#endif
    }

    void Release()
    {
#ifdef _WIN32
        VirtualFree(m_pMemory, 0, MEM_RELEASE);
#else
        munmap(m_pMemory, m_MappedBytes);
#endif
    }

    unsigned char* m_pMemory{};
    unsigned char* m_pData{};
    std::size_t    m_MappedBytes{};
};
