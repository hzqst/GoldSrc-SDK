#pragma once

#include <array>
#include <cstddef>
#include <cstdint>
#include <vector>

// Static route tables of a node graph, independent of the engine and of entities.
// The game DLL decides which links each hull and capability may use; this module
// numbers the nodes, finds the shortest paths and compresses them into v16 bytes.
namespace NodeGraphRouting
{
// Routing inputs contain no engine pointers or serialized object layouts.
constexpr int MaxNodes = 1024;
constexpr int Hulls = 4;
constexpr int Capabilities = 2;
struct Node
{
    int firstLink = 0;
    int linkCount = 0;
};
struct Link
{
    int src = 0;
    int dest = 0;
    float weight = 0;
};

// One route set per hull and capability, numbered hull * Capabilities + capability.
constexpr int RouteSets = Hulls * Capabilities;

// Bit RouteSetIndex(hull, capability) of a link's mask is set when that route set may use the link.
using LinkMask = std::uint8_t;
static_assert(RouteSets <= 8 * sizeof(LinkMask), "every route set needs a bit in LinkMask");

constexpr int RouteSetIndex(int hull, int capability)
{
    return hull * Capabilities + capability;
}

// New number of every node, indexed by its current number. Reverse Cuthill-McKee
// over the links in both directions, one connected component after another, keeps
// linked nodes close so that the relative next node offsets of v16 fit in a byte.
std::vector<int> OrderNodesForRoutes(const std::vector<Node>& nodes,
                                     const std::vector<Link>& links);

// Next node on a shortest path for every route set, source and destination.
// A destination that cannot be reached, and the source itself, route to the source.
struct NextNodeTable
{
    int                       nodeCount = 0;
    std::vector<std::int16_t> next; // [set][from][to], see NextNodeIndex.
};

// Position of a next node in NextNodeTable::next, or in an array copied from it.
constexpr std::size_t NextNodeIndex(int nodeCount, int set, int from, int to)
{
    const auto count = std::size_t(nodeCount);
    return (std::size_t(set) * count + std::size_t(from)) * count + std::size_t(to);
}

// Throws std::runtime_error on an invalid graph or a mask count that differs from the link count.
NextNodeTable ComputeNextNodes(const std::vector<Node>& nodes,
                               const std::vector<Link>& links,
                               const std::vector<LinkMask>&              linkMasks);

using RouteOffsets = std::array<std::array<std::int32_t, Capabilities>, Hulls>;

struct CompressedRoutes
{
    std::vector<std::int8_t>   bytes;
    std::vector<RouteOffsets> offsets; // Per node, into bytes.
};

// Returns false, leaving out unchanged, when a next node is too far from its
// source for the signed byte offset of v16 even with wrap around.
bool CompressRoutes(const NextNodeTable& table, CompressedRoutes& out);
} // namespace NodeGraphRouting
