#include "node_graph_routing.h"

#include <algorithm>
#include <chrono>
#include <cmath>
#include <iostream>
#include <limits>
#include <numeric>
#include <random>
#include <stdexcept>
#include <string>

using namespace NodeGraphRouting;

struct NodeGraphFileData
{
    std::vector<Node> nodes;
    std::vector<Link> links;
};

void CheckCompressedRouteRows(const NextNodeTable&, const CompressedRoutes&);
void CheckGraphRoundTrip(const std::vector<Node>&, const std::vector<Link>&, const NextNodeTable&, const CompressedRoutes&);
void RuntimeRouting();

constexpr int      RandomGraphs        = 40;
constexpr int      RandomNodeCount     = 48;
constexpr int      RandomLinksPerNode  = 4;
constexpr float    MaxRandomWeight     = 100.0f;
constexpr float    DistanceTolerance   = 0.01f;
constexpr unsigned RandomSeed          = 2476;
constexpr LinkMask AllRouteSets        = LinkMask((1u << RouteSets) - 1);
constexpr int      ChainNodeCount      = 600; // Far beyond the 128 node reach of a v16 offset.
constexpr int      StarLeafCount       = 400;
constexpr int      RingNodeCount       = 300; // Over 255, so its closing link needs a wrapped offset.
constexpr int      FullSequenceLength  = 127; // The longest sequence phrase of v16.
constexpr int      GridSide            = 32;  // 1024 nodes, the v16 maximum.
constexpr float    GridSpacing         = 64.0f;
constexpr float    Unreachable         = std::numeric_limits<float>::infinity();

static void Check(bool result, const char* message)
{
    if (!result) throw std::runtime_error(message);
}

// Links of each node are stored together, in node order, as the game DLL does.
static NodeGraphFileData MakeGraph(int nodeCount, const std::vector<Link>& unorderedLinks)
{
    NodeGraphFileData graph;
    graph.nodes.resize(nodeCount);
    for (int node = 0; node < nodeCount; ++node)
    {
        graph.nodes[node].firstLink = int(graph.links.size());
        for (const auto& link : unorderedLinks)
        {
            if (link.src == node) graph.links.push_back(link);
        }
        graph.nodes[node].linkCount = int(graph.links.size()) - graph.nodes[node].firstLink;
    }
    return graph;
}

static Link MakeLink(int src, int dest, float weight)
{
    Link link;
    link.src    = src;
    link.dest   = dest;
    link.weight = weight;
    return link;
}

static NodeGraphFileData RandomGraph(std::mt19937& random, std::vector<LinkMask>& masks)
{
    std::uniform_int_distribution<int>    pickNode(0, RandomNodeCount - 1);
    std::uniform_real_distribution<float> pickWeight(0.0f, MaxRandomWeight);
    std::uniform_int_distribution<int>    pickMask(0, AllRouteSets);
    std::vector<Link>                     links;
    for (int i = 0; i < RandomNodeCount * RandomLinksPerNode; ++i) links.push_back(MakeLink(pickNode(random), pickNode(random), pickWeight(random)));

    auto graph = MakeGraph(RandomNodeCount, links);
    masks.clear();
    for (std::size_t i = 0; i < graph.links.size(); ++i) masks.push_back(LinkMask(pickMask(random)));
    return graph;
}

// Shortest distances of one route set by Floyd-Warshall, independent of Dijkstra.
static std::vector<float> AllPairsDistances(const NodeGraphFileData& graph, const std::vector<LinkMask>& masks, int set)
{
    const int          count = int(graph.nodes.size());
    std::vector<float> distance(std::size_t(count) * count, Unreachable);
    for (int node = 0; node < count; ++node) distance[node * count + node] = 0;
    for (std::size_t i = 0; i < graph.links.size(); ++i)
    {
        const auto& link  = graph.links[i];
        auto&       entry = distance[link.src * count + link.dest];
        if ((masks[i] >> set) & 1) entry = std::min(entry, link.weight);
    }

    for (int via = 0; via < count; ++via)
        for (int from = 0; from < count; ++from)
            for (int to = 0; to < count; ++to)
                distance[from * count + to] = std::min(distance[from * count + to], distance[from * count + via] + distance[via * count + to]);
    return distance;
}

static float UsableLinkWeight(const NodeGraphFileData& graph, const std::vector<LinkMask>& masks, int set, int from, int to)
{
    float weight = Unreachable;
    for (int i = 0; i < graph.nodes[from].linkCount; ++i)
    {
        const int index = graph.nodes[from].firstLink + i;
        if (graph.links[index].dest == to && ((masks[index] >> set) & 1)) weight = std::min(weight, graph.links[index].weight);
    }
    return weight;
}

// Follows the next nodes from every source and compares the walked length with the exact distance.
static void CheckShortestRoutes(const NodeGraphFileData& graph, const std::vector<LinkMask>& masks, const NextNodeTable& table)
{
    const int count = table.nodeCount;
    for (int set = 0; set < RouteSets; ++set)
    {
        const auto distance = AllPairsDistances(graph, masks, set);
        for (int from = 0; from < count; ++from)
            for (int to = 0; to < count; ++to)
            {
                const float expected = distance[from * count + to];
                if (from == to || expected == Unreachable)
                {
                    Check(from == table.next[NextNodeIndex(table.nodeCount, set, from, to)], "unreachable destination does not route to the source");
                    continue;
                }

                float walked  = 0;
                int   current = from;
                for (int step = 0; step < count && current != to; ++step)
                {
                    const int next = table.next[NextNodeIndex(table.nodeCount, set, current, to)];
                    walked += UsableLinkWeight(graph, masks, set, current, next);
                    current = next;
                }
                Check(to == current, "route does not arrive");
                Check(std::fabs(expected - walked) <= DistanceTolerance, "route is not a shortest path");
            }
    }
}

// Every next node read back through the v16 query must equal the table.
static void CheckCompressedRoutes(const NextNodeTable& table, const CompressedRoutes& routes)
{
    CheckCompressedRouteRows(table, routes);
}

// Applies new numbers the way CGraph::SortNodes does: nodes move, their links follow them.
static NodeGraphFileData Renumber(const NodeGraphFileData& graph, const std::vector<LinkMask>& masks, const std::vector<int>& newNumber, std::vector<LinkMask>& newMasks)
{
    std::vector<Link>     links;
    std::vector<LinkMask> masksBySource(graph.links.size());
    for (std::size_t i = 0; i < graph.links.size(); ++i)
    {
        links.push_back(MakeLink(newNumber[graph.links[i].src], newNumber[graph.links[i].dest], graph.links[i].weight));
        masksBySource[i] = masks[i];
    }

    auto renumbered = MakeGraph(int(graph.nodes.size()), links);
    newMasks.clear();
    for (int node = 0; node < int(graph.nodes.size()); ++node)
        for (std::size_t i = 0; i < links.size(); ++i)
        {
            if (links[i].src == node) newMasks.push_back(masksBySource[i]);
        }
    return renumbered;
}

static void CheckPermutation(const std::vector<int>& newNumber)
{
    std::vector<bool> used(newNumber.size(), false);
    for (int number : newNumber)
    {
        Check(number >= 0 && number < int(newNumber.size()) && !used[number], "node order is not a permutation");
        used[number] = true;
    }
}

// A chain numbered so that neighbors are far apart: unencodable until reordered.
static NodeGraphFileData ScrambledChain(std::vector<LinkMask>& masks)
{
    constexpr int     Stride = 257; // Coprime with ChainNodeCount and over 128 away either way round.
    std::vector<Link> links;
    for (int i = 0; i + 1 < ChainNodeCount; ++i)
    {
        const int a = (i * Stride) % ChainNodeCount;
        const int b = ((i + 1) * Stride) % ChainNodeCount;
        links.push_back(MakeLink(a, b, 1));
        links.push_back(MakeLink(b, a, 1));
    }
    masks.assign(links.size(), AllRouteSets);
    return MakeGraph(ChainNodeCount, links);
}

static NodeGraphFileData Grid(std::vector<LinkMask>& masks)
{
    std::vector<Link> links;
    for (int y = 0; y < GridSide; ++y)
        for (int x = 0; x < GridSide; ++x)
        {
            const int node = y * GridSide + x;
            if (x + 1 < GridSide)
            {
                links.push_back(MakeLink(node, node + 1, GridSpacing));
                links.push_back(MakeLink(node + 1, node, GridSpacing));
            }
            if (y + 1 < GridSide)
            {
                links.push_back(MakeLink(node, node + GridSide, GridSpacing));
                links.push_back(MakeLink(node + GridSide, node, GridSpacing));
            }
        }
    masks.assign(links.size(), AllRouteSets);
    return MakeGraph(GridSide * GridSide, links);
}

static void ShortestPaths()
{
    std::mt19937          random(RandomSeed);
    std::vector<LinkMask> masks;
    for (int i = 0; i < RandomGraphs; ++i)
    {
        const auto graph = RandomGraph(random, masks);
        CheckShortestRoutes(graph, masks, ComputeNextNodes(graph.nodes, graph.links, masks));
        auto zeroWeightGraph = graph;
        for (auto& link : zeroWeightGraph.links) link.weight = float(int(link.weight) % 4);
        CheckShortestRoutes(zeroWeightGraph, masks,
                            ComputeNextNodes(zeroWeightGraph.nodes, zeroWeightGraph.links, masks));
    }
}

static void Compression()
{
    std::mt19937          random(RandomSeed);
    std::vector<LinkMask> masks;
    std::vector<LinkMask> orderedMasks;
    for (int i = 0; i < RandomGraphs; ++i)
    {
        const auto graph     = RandomGraph(random, masks);
        const auto newNumber = OrderNodesForRoutes(graph.nodes, graph.links);
        CheckPermutation(newNumber);

        auto       ordered = Renumber(graph, masks, newNumber, orderedMasks);
        const auto table   = ComputeNextNodes(ordered.nodes, ordered.links, orderedMasks);
        CheckShortestRoutes(ordered, orderedMasks, table);

        CompressedRoutes routes;
        Check(CompressRoutes(table, routes), "small graph routes do not fit v16");
        CheckCompressedRoutes(table, routes);

        CheckGraphRoundTrip(ordered.nodes, ordered.links, table, routes);
    }
}

static void Ordering()
{
    std::vector<LinkMask> masks;
    std::vector<LinkMask> orderedMasks;
    const auto            chain = ScrambledChain(masks);

    CompressedRoutes untouched;
    untouched.bytes = {1, 2, 3};
    Check(!CompressRoutes(ComputeNextNodes(chain.nodes, chain.links, masks), untouched), "scrambled chain unexpectedly fits v16");
    Check(std::vector<std::int8_t>({1, 2, 3}) == untouched.bytes, "failed compression changed its output");

    const auto newNumber = OrderNodesForRoutes(chain.nodes, chain.links);
    CheckPermutation(newNumber);
    const auto ordered = Renumber(chain, masks, newNumber, orderedMasks);
    for (const auto& link : ordered.links) Check(std::abs(link.src - link.dest) == 1, "reordered chain neighbors are not adjacent");

    const auto       table = ComputeNextNodes(ordered.nodes, ordered.links, orderedMasks);
    CompressedRoutes routes;
    Check(CompressRoutes(table, routes), "reordered chain does not fit v16");
    CheckCompressedRoutes(table, routes);
}

// Neighbors in natural order; only the link from the last node back to the first wraps around.
static void Wrap()
{
    std::vector<Link> links;
    for (int node = 0; node < RingNodeCount; ++node)
    {
        const int next = (node + 1) % RingNodeCount;
        links.push_back(MakeLink(node, next, 1));
        links.push_back(MakeLink(next, node, 1));
    }
    const auto            ring = MakeGraph(RingNodeCount, links);
    std::vector<LinkMask> masks(ring.links.size(), AllRouteSets);
    const auto            table = ComputeNextNodes(ring.nodes, ring.links, masks);
    CheckShortestRoutes(ring, masks, table);

    CompressedRoutes routes;
    Check(CompressRoutes(table, routes), "ring routes do not wrap around");
    CheckCompressedRoutes(table, routes);
}

// The source is the last node, and the first 128 destinations are their own next node: one more
// than a sequence phrase holds. The 128th must start a new sequence, as no offset reaches it.
static void FullSequence()
{
    NextNodeTable table;
    table.nodeCount = RingNodeCount;
    table.next.resize(std::size_t(RouteSets) * RingNodeCount * RingNodeCount);
    for (int set = 0; set < RouteSets; ++set)
        for (int from = 0; from < RingNodeCount; ++from)
            for (int to = 0; to < RingNodeCount; ++to)
            {
                const bool bOwnNext = from == RingNodeCount - 1 && to <= FullSequenceLength;
                table.next[NextNodeIndex(RingNodeCount, set, from, to)] = std::int16_t(bOwnNext ? to : from);
            }

    CompressedRoutes routes;
    Check(CompressRoutes(table, routes), "a second sequence after a full one does not fit v16");
    CheckCompressedRoutes(table, routes);
}

// Distances add up beyond the float range; the far end must still be reachable.
static void HugeWeights()
{
    constexpr float   MaxWeight = std::numeric_limits<float>::max();
    std::vector<Link> links{MakeLink(0, 1, MaxWeight), MakeLink(1, 2, MaxWeight)};
    const auto        chain = MakeGraph(3, links);
    std::vector<LinkMask> masks(chain.links.size(), AllRouteSets);
    const auto            table = ComputeNextNodes(chain.nodes, chain.links, masks);
    Check(1 == table.next[NextNodeIndex(table.nodeCount, 0, 0, 2)], "far end of a heavy chain is unreachable");
}

// Every leaf routes through the center, which cannot be near all of them.
static void Unencodable()
{
    std::vector<Link> links;
    for (int leaf = 1; leaf <= StarLeafCount; ++leaf)
    {
        links.push_back(MakeLink(0, leaf, 1));
        links.push_back(MakeLink(leaf, 0, 1));
    }
    const auto            star = MakeGraph(StarLeafCount + 1, links);
    std::vector<LinkMask> masks(star.links.size(), AllRouteSets);
    std::vector<LinkMask> orderedMasks;
    const auto            ordered = Renumber(star, masks, OrderNodesForRoutes(star.nodes, star.links), orderedMasks);
    const auto            table   = ComputeNextNodes(ordered.nodes, ordered.links, orderedMasks);
    CheckShortestRoutes(ordered, orderedMasks, table);

    CompressedRoutes routes;
    Check(!CompressRoutes(table, routes), "star routes unexpectedly fit v16");
    Check(routes.bytes.empty() && routes.offsets.empty(), "failed compression changed its output");
}

static void LargeGraph()
{
    std::vector<LinkMask> masks;
    std::vector<LinkMask> orderedMasks;
    const auto            grid  = Grid(masks);
    const auto            start = std::chrono::steady_clock::now();

    const auto       ordered = Renumber(grid, masks, OrderNodesForRoutes(grid.nodes, grid.links), orderedMasks);
    const auto       table   = ComputeNextNodes(ordered.nodes, ordered.links, orderedMasks);
    CompressedRoutes routes;
    Check(CompressRoutes(table, routes), "1024 node grid does not fit v16");

    const auto elapsed = std::chrono::duration_cast<std::chrono::milliseconds>(std::chrono::steady_clock::now() - start);
    std::cout << "1024 node grid: " << elapsed.count() << " ms, " << routes.bytes.size() << " route bytes\n";
    CheckCompressedRoutes(table, routes);
}

static void InvalidInput()
{
    std::vector<LinkMask> masks;
    const auto            chain = ScrambledChain(masks);
    const auto            IsRejected = [](auto call) {
        try
        {
            call();
        }
        catch (const std::runtime_error&)
        {
            return true;
        }
        return false;
    };

    masks.pop_back();
    Check(IsRejected([&] { ComputeNextNodes(chain.nodes, chain.links, masks); }), "mask count mismatch accepted");

    auto broken = chain;
    broken.links.front().dest = ChainNodeCount;
    Check(IsRejected([&] { OrderNodesForRoutes(broken.nodes, broken.links); }), "link endpoint accepted");

    broken = chain;
    broken.links.front().weight = -1;
    masks.assign(broken.links.size(), AllRouteSets);
    Check(IsRejected([&] { ComputeNextNodes(broken.nodes, broken.links, masks); }), "negative weight accepted");
    broken.links.front().weight = std::numeric_limits<float>::infinity();
    Check(IsRejected([&] { ComputeNextNodes(broken.nodes, broken.links, masks); }), "infinite weight accepted");
    broken.links.front().weight = std::numeric_limits<float>::quiet_NaN();
    Check(IsRejected([&] { ComputeNextNodes(broken.nodes, broken.links, masks); }), "NaN weight accepted");

    Check(IsRejected([&] { OrderNodesForRoutes({}, {}); }), "empty graph accepted");
    Check(IsRejected([&] { OrderNodesForRoutes(std::vector<Node>(MaxNodes + 1), {}); }), "oversize graph accepted");
    const std::vector<Node> isolated(4);
    const auto isolatedTable = ComputeNextNodes(isolated, {}, {});
    CheckShortestRoutes({isolated, {}}, {}, isolatedTable);
    const auto single = ComputeNextNodes(std::vector<Node>(1), {}, {});
    CompressedRoutes singleRoutes;
    Check(CompressRoutes(single, singleRoutes), "single node graph does not compress");
    CheckCompressedRoutes(single, singleRoutes);

    // Link ownership, as ValidateNodeGraph checks it.
    masks.assign(chain.links.size(), AllRouteSets);
    broken = chain;
    broken.links[broken.nodes[0].firstLink].src = 1;
    Check(IsRejected([&] { ComputeNextNodes(broken.nodes, broken.links, masks); }), "link of another source accepted");

    broken = chain;
    broken.nodes[1].firstLink = broken.nodes[0].firstLink;
    Check(IsRejected([&] { OrderNodesForRoutes(broken.nodes, broken.links); }), "overlapping link intervals accepted");

    broken = chain;
    broken.nodes.back().linkCount = 0;
    Check(IsRejected([&] { OrderNodesForRoutes(broken.nodes, broken.links); }), "unowned link accepted");

    NextNodeTable table;
    table.nodeCount = 2;
    table.next.assign(std::size_t(RouteSets) * 4, 2);
    CompressedRoutes routes;
    Check(IsRejected([&] { CompressRoutes(table, routes); }), "table node out of range accepted");
    table.next.assign(std::size_t(RouteSets) * 4 - 1, 0);
    Check(IsRejected([&] { CompressRoutes(table, routes); }), "truncated next node table accepted");
}

int main(int argc, char** argv)
{
    try
    {
        Check(2 == argc, "expected case name");
        const std::string name = argv[1];
        if (name == "runtime")
        {
            RuntimeRouting();
        }
        else if (name == "shortest")
        {
            ShortestPaths();
        }
        else if (name == "compression")
        {
            Compression();
        }
        else if (name == "ordering")
        {
            Ordering();
        }
        else if (name == "wrap")
        {
            Wrap();
        }
        else if (name == "full_sequence")
        {
            FullSequence();
        }
        else if (name == "huge_weights")
        {
            HugeWeights();
        }
        else if (name == "unencodable")
        {
            Unencodable();
        }
        else if (name == "large")
        {
            LargeGraph();
        }
        else if (name == "invalid")
        {
            InvalidInput();
        }
        else
        {
            throw std::runtime_error("unknown case");
        }
        return 0;
    }
    catch (const std::exception& error)
    {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
