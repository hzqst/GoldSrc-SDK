#include "node_graph_routing.h"

#include <algorithm>
#include <cmath>
#include <cstddef>
#include <functional>
#include <iterator>
#include <limits>
#include <queue>
#include <stdexcept>
#include <utility>

namespace NodeGraphRouting
{
// v16 phrase counts and relative next node offsets are signed bytes.
constexpr int MaxPhraseCount    = std::numeric_limits<std::int8_t>::max();
constexpr int MinRelativeOffset = std::numeric_limits<std::int8_t>::min();
constexpr int MaxRelativeOffset = std::numeric_limits<std::int8_t>::max();
constexpr int NoNode            = -1;
constexpr int NoRouteSet        = -1;
constexpr int UnreachedDistance = -1;

static void RequireGraph(const std::vector<Node>& nodes, const std::vector<Link>& links)
{
    if (nodes.empty() || nodes.size() > std::size_t(MaxNodes)) throw std::runtime_error("invalid route node count");

    // Every link belongs to exactly one node's interval, and that node is its source, as the v16 loader requires.
    const int         count = int(nodes.size());
    std::vector<bool> owned(links.size(), false);
    for (int node = 0; node < count; ++node)
    {
        const auto& from      = nodes[node];
        const bool  bInterval = from.firstLink >= 0 && from.linkCount >= 0 &&
            std::uint64_t(from.firstLink) + std::uint64_t(from.linkCount) <= links.size();
        if (!bInterval) throw std::runtime_error("invalid route link interval");

        for (int i = 0; i < from.linkCount; ++i)
        {
            const auto index  = std::size_t(from.firstLink) + std::size_t(i);
            const bool bOwner = !owned[index] && links[index].src == node;
            if (!bOwner) throw std::runtime_error("invalid route link ownership");
            owned[index] = true;
        }
    }

    for (std::size_t i = 0; i < links.size(); ++i)
    {
        const auto& link       = links[i];
        const bool  bEndpoints = link.dest >= 0 && link.dest < count;
        if (!owned[i] || !bEndpoints) throw std::runtime_error("invalid route link endpoints");
    }
}

static std::vector<std::vector<int>> UndirectedNeighbors(const std::vector<Node>& nodes, const std::vector<Link>& links)
{
    std::vector<std::vector<int>> neighbors(nodes.size());
    for (const auto& link : links)
    {
        if (link.src != link.dest)
        {
            neighbors[link.src].push_back(link.dest);
            neighbors[link.dest].push_back(link.src);
        }
    }

    for (auto& list : neighbors)
    {
        std::sort(list.begin(), list.end());
        list.erase(std::unique(list.begin(), list.end()), list.end());
    }
    return neighbors;
}

static std::vector<int> BreadthFirstDistances(int start, const std::vector<std::vector<int>>& neighbors)
{
    std::vector<int> distance(neighbors.size(), UnreachedDistance);
    std::vector<int> frontier{start};
    distance[start] = 0;
    for (std::size_t i = 0; i < frontier.size(); ++i)
    {
        const int node = frontier[i];
        for (int neighbor : neighbors[node])
        {
            if (distance[neighbor] == UnreachedDistance)
            {
                distance[neighbor] = distance[node] + 1;
                frontier.push_back(neighbor);
            }
        }
    }
    return distance;
}

// The node of the deepest level with the fewest neighbors, lowest number first.
static int MinDegreeDeepestNode(const std::vector<int>& distance, const std::vector<std::vector<int>>& neighbors)
{
    const int depth = *std::max_element(distance.begin(), distance.end());
    int       best  = NoNode;
    for (int node = 0; node < int(distance.size()); ++node)
    {
        const bool bDeepest = distance[node] == depth;
        if (bDeepest && (best == NoNode || neighbors[node].size() < neighbors[best].size())) best = node;
    }
    return best;
}

// George and Liu: move to a far node until the component's depth stops growing.
static int PseudoPeripheralNode(int start, const std::vector<std::vector<int>>& neighbors)
{
    int  node     = start;
    auto distance = BreadthFirstDistances(node, neighbors);
    int  depth    = *std::max_element(distance.begin(), distance.end());
    for (;;)
    {
        const int  candidate         = MinDegreeDeepestNode(distance, neighbors);
        auto       candidateDistance = BreadthFirstDistances(candidate, neighbors);
        const int  candidateDepth    = *std::max_element(candidateDistance.begin(), candidateDistance.end());
        const bool bDeeper           = candidateDepth > depth;
        if (!bDeeper) return node;

        node     = candidate;
        distance = std::move(candidateDistance);
        depth    = candidateDepth;
    }
}

// Appends the component of start in Cuthill-McKee order: breadth first, neighbors by ascending degree.
static void AppendCuthillMcKee(int start, const std::vector<std::vector<int>>& neighbors, std::vector<bool>& placed, std::vector<int>& order)
{
    const auto IsFewerNeighbors = [&](int a, int b) {
        if (neighbors[a].size() != neighbors[b].size()) return neighbors[a].size() < neighbors[b].size();
        return a < b;
    };

    std::size_t next = order.size();
    order.push_back(start);
    placed[start] = true;
    std::vector<int> unplaced;
    for (; next < order.size(); ++next)
    {
        unplaced.clear();
        for (int neighbor : neighbors[order[next]])
        {
            if (!placed[neighbor])
            {
                placed[neighbor] = true;
                unplaced.push_back(neighbor);
            }
        }
        std::sort(unplaced.begin(), unplaced.end(), IsFewerNeighbors);
        order.insert(order.end(), unplaced.begin(), unplaced.end());
    }
}

std::vector<int> OrderNodesForRoutes(const std::vector<Node>& nodes, const std::vector<Link>& links)
{
    RequireGraph(nodes, links);
    const auto neighbors = UndirectedNeighbors(nodes, links);

    std::vector<bool> placed(nodes.size(), false);
    std::vector<int>  order;
    order.reserve(nodes.size());
    for (int node = 0; node < int(nodes.size()); ++node)
    {
        if (!placed[node]) AppendCuthillMcKee(PseudoPeripheralNode(node, neighbors), neighbors, placed, order);
    }

    std::vector<int> newNumber(nodes.size());
    const int        last = int(order.size()) - 1;
    for (int position = 0; position <= last; ++position) newNumber[order[position]] = last - position;
    return newNumber;
}

// Single source Dijkstra over the links of one route set, recording the first hop to every node.
class FirstHopSearch
{
public:
    FirstHopSearch(const std::vector<Node>& nodes, const std::vector<Link>& links, const std::vector<LinkMask>& linkMasks) :
        m_Nodes(nodes), m_Links(links), m_LinkMasks(linkMasks), m_Distance(nodes.size()), m_Done(nodes.size())
    {
    }

    void Run(int set, int source, std::int16_t* pFirstHops)
    {
        std::fill(m_Distance.begin(), m_Distance.end(), std::numeric_limits<double>::infinity());
        std::fill(m_Done.begin(), m_Done.end(), false);
        std::fill(pFirstHops, pFirstHops + m_Nodes.size(), std::int16_t(source));
        m_Distance[source] = 0;
        m_Queue.push({0.0, source});
        while (!m_Queue.empty())
        {
            const double distance = m_Queue.top().first;
            const int node = m_Queue.top().second;
            m_Queue.pop();
            // A node is queued again each time its distance shrinks; later entries are stale.
            if (!m_Done[node])
            {
                m_Done[node] = true;
                Relax(set, source, node, distance, pFirstHops);
            }
        }
    }

private:
    // Distances add up in double: a sum of finite float weights may not be finite in float.
    using Entry = std::pair<double, int>;

    void Relax(int set, int source, int node, double distance, std::int16_t* pFirstHops)
    {
        const auto& from = m_Nodes[node];
        for (int i = 0; i < from.linkCount; ++i)
        {
            const int    index               = from.firstLink + i;
            const auto&  link                = m_Links[index];
            const bool   bUsable             = (m_LinkMasks[index] >> set) & 1;
            const double distanceThroughNode = distance + double(link.weight);
            if (bUsable && distanceThroughNode < m_Distance[link.dest])
            {
                m_Distance[link.dest] = distanceThroughNode;
                pFirstHops[link.dest] = std::int16_t(node == source ? link.dest : pFirstHops[node]);
                m_Queue.push({distanceThroughNode, link.dest});
            }
        }
    }

    const std::vector<Node>&                                            m_Nodes;
    const std::vector<Link>&                                            m_Links;
    const std::vector<LinkMask>&                                        m_LinkMasks;
    std::vector<double>                                                 m_Distance;
    std::vector<bool>                                                   m_Done;
    std::priority_queue<Entry, std::vector<Entry>, std::greater<Entry>> m_Queue;
};

// Route sets whose links are usable alike have the same table, often both capabilities of a hull.
static int FindEquivalentRouteSet(int set, const std::vector<LinkMask>& linkMasks)
{
    for (int earlier = 0; earlier < set; ++earlier)
    {
        const auto IsSameUse = [&](LinkMask mask) {
            return ((mask >> earlier) & 1) == ((mask >> set) & 1);
        };
        if (std::all_of(linkMasks.begin(), linkMasks.end(), IsSameUse)) return earlier;
    }
    return NoRouteSet;
}

NextNodeTable ComputeNextNodes(const std::vector<Node>& nodes, const std::vector<Link>& links, const std::vector<LinkMask>& linkMasks)
{
    RequireGraph(nodes, links);
    if (linkMasks.size() != links.size()) throw std::runtime_error("route link mask count differs from link count");
    for (const auto& link : links)
    {
        if (!std::isfinite(link.weight) || link.weight < 0) throw std::runtime_error("invalid route link weight");
    }

    NextNodeTable table;
    table.nodeCount = int(nodes.size());
    table.next.resize(std::size_t(RouteSets) * nodes.size() * nodes.size());
    FirstHopSearch search(nodes, links, linkMasks);
    for (int set = 0; set < RouteSets; ++set)
    {
        const int  equivalent = FindEquivalentRouteSet(set, linkMasks);
        const auto setBegin   = table.next.begin() + std::ptrdiff_t(NextNodeIndex(table.nodeCount, set, 0, 0));
        const auto setSize    = std::ptrdiff_t(nodes.size() * nodes.size());
        if (equivalent != NoRouteSet)
        {
            const auto equivalentBegin = table.next.begin() + std::ptrdiff_t(NextNodeIndex(table.nodeCount, equivalent, 0, 0));
            std::copy(equivalentBegin, equivalentBegin + setSize, setBegin);
        }
        else
        {
            for (int source = 0; source < table.nodeCount; ++source)
            {
                search.Run(set, source, &table.next[NextNodeIndex(table.nodeCount, set, source, 0)]);
            }
        }
    }
    return table;
}

// Appends the offset from source to next, wrapping around the node count when that fits a byte.
static bool AppendRelativeNode(int next, int source, int count, std::vector<std::int8_t>& row)
{
    for (const int offset : {next - source, next - source + count, next - source - count})
    {
        if (offset >= MinRelativeOffset && offset <= MaxRelativeOffset)
        {
            row.push_back(std::int8_t(offset));
            return true;
        }
    }
    return false;
}

// The original phrases: a negative count of destinations that are their own next
// node, or a count minus one of destinations sharing a next node, then its offset.
static bool CompressRow(const std::int16_t* pNext, int count, int source, std::vector<std::int8_t>& row)
{
    row.clear();
    int lastNode = NoNode;
    int sequence = 0;
    int repeats  = 0;
    for (int i = 0; i < count; ++i)
    {
        const bool bCanRepeat   = pNext[i] == lastNode && repeats < MaxPhraseCount;
        const bool bCanSequence = pNext[i] == i && sequence < MaxPhraseCount;
        if (repeats)
        {
            if (bCanRepeat)
            {
                ++repeats;
            }
            else
            {
                row.push_back(std::int8_t(repeats - 1));
                const bool bAppended = AppendRelativeNode(lastNode, source, count, row);
                if (!bAppended) return false;

                repeats = 0;
                if (bCanSequence)
                {
                    ++sequence;
                }
                else
                {
                    ++repeats;
                }
            }
        }
        else if (sequence)
        {
            if (bCanSequence)
            {
                ++sequence;
            }
            else if (sequence == 1 && bCanRepeat)
            {
                // A single destination of a sequence joins the following repeat.
                repeats  = 2;
                sequence = 0;
            }
            else
            {
                row.push_back(std::int8_t(-sequence));
                sequence = 0;
                // A full sequence is followed by another one while destinations are still their own next node.
                if (pNext[i] == i)
                {
                    ++sequence;
                }
                else
                {
                    ++repeats;
                }
            }
        }
        else if (bCanSequence)
        {
            ++sequence;
        }
        else
        {
            ++repeats;
        }
        lastNode = pNext[i];
    }

    if (repeats)
    {
        row.push_back(std::int8_t(repeats - 1));
        const bool bAppended = AppendRelativeNode(lastNode, source, count, row);
        if (!bAppended) return false;
    }
    if (sequence) row.push_back(std::int8_t(-sequence));
    return true;
}

static void RequireTable(const NextNodeTable& table)
{
    const bool bCount = table.nodeCount > 0 && table.nodeCount <= MaxNodes;
    if (!bCount) throw std::runtime_error("invalid route table node count");

    const auto count = std::size_t(table.nodeCount);
    if (table.next.size() != std::size_t(RouteSets) * count * count) throw std::runtime_error("invalid route table size");

    const auto IsNode = [&](std::int16_t node) {
        return node >= 0 && node < table.nodeCount;
    };
    if (!std::all_of(table.next.begin(), table.next.end(), IsNode)) throw std::runtime_error("invalid route table node");
}

bool CompressRoutes(const NextNodeTable& table, CompressedRoutes& out)
{
    RequireTable(table);

    CompressedRoutes         routes;
    std::vector<std::int8_t> row;
    routes.offsets.resize(std::size_t(table.nodeCount));
    for (int hull = 0; hull < Hulls; ++hull)
    {
        for (int capability = 0; capability < Capabilities; ++capability)
        {
            const int set = RouteSetIndex(hull, capability);
            for (int source = 0; source < table.nodeCount; ++source)
            {
                const bool bCompressed = CompressRow(&table.next[NextNodeIndex(table.nodeCount, set, source, 0)], table.nodeCount, source, row);
                if (!bCompressed) return false;

                // Share identical bytes already stored, as the original encoder did.
                const auto found  = std::search(routes.bytes.begin(), routes.bytes.end(), row.begin(), row.end());
                const auto offset = std::distance(routes.bytes.begin(), found);
                if (found == routes.bytes.end()) routes.bytes.insert(routes.bytes.end(), row.begin(), row.end());
                routes.offsets[source][hull][capability] = std::int32_t(offset);
            }
        }
    }
    out = std::move(routes);
    return true;
}
} // namespace NodeGraphRouting
