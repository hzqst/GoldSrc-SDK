// Engine services used by the extracted CGraph functions.
#include <filesystem>
#include <algorithm>
#include <iterator>
#include <new>
#include <stdexcept>
#include <utility>

using namespace NodeGraphRouting;
#define MAX_PATH_SIZE 16
static int g_directoryCalls = 0;
static void GET_GAME_DIR(char* path) { strcpy(path, "."); }
static void CreateDirectory(const char* path, void*)
{
    ++g_directoryCalls;
    std::filesystem::create_directory(path);
}

int CGraph::HandleLinkEnt(int, entvars_t* entity, int capabilities, NODEQUERY query)
{
    assert(NODEGRAPH_STATIC == query);
    return entity != &g_doorEdict.v || (capabilities & bits_CAP_OPEN_DOORS);
}

__EXTRACTED_ROUTING__

static CGraph MakeRuntimeGraph(const std::vector<Node>& nodes, const std::vector<Link>& links)
{
    CGraph graph = {};
    graph.m_cNodes = int(nodes.size());
    graph.m_cLinks = int(links.size());
    graph.m_fGraphPresent = graph.m_fGraphPointersSet = TRUE;
    graph.m_pNodes = static_cast<CNode*>(calloc(nodes.size(), sizeof(CNode)));
    graph.m_pLinkPool = static_cast<CLink*>(calloc(links.size(), sizeof(CLink)));
    for (int i = 0; i < graph.m_cNodes; ++i)
    {
        graph.m_pNodes[i].m_iFirstLink = nodes[i].firstLink;
        graph.m_pNodes[i].m_cNumLinks = nodes[i].linkCount;
        graph.m_pNodes[i].m_sHintType = short(i);
    }
    for (int i = 0; i < graph.m_cLinks; ++i)
    {
        graph.m_pLinkPool[i].m_iSrcNode = links[i].src;
        graph.m_pLinkPool[i].m_iDestNode = links[i].dest;
        graph.m_pLinkPool[i].m_flWeight = links[i].weight;
        graph.m_pLinkPool[i].m_afLinkInfo = bits_LINK_SMALL_HULL | bits_LINK_HUMAN_HULL |
            bits_LINK_LARGE_HULL | bits_LINK_FLY_HULL;
    }
    return graph;
}

void CheckCompressedRouteRows(const NextNodeTable& table, const CompressedRoutes& routes)
{
    CGraph graph = {};
    std::vector<CNode> nodes(table.nodeCount);
    graph.m_cNodes = table.nodeCount;
    graph.m_pNodes = nodes.data();
    graph.m_pRouteInfo = reinterpret_cast<char*>(const_cast<std::int8_t*>(routes.bytes.data()));
    graph.m_nRouteInfo = int(routes.bytes.size());
    for (int from = 0; from < table.nodeCount; ++from)
        for (int hull = 0; hull < Hulls; ++hull)
            for (int cap = 0; cap < Capabilities; ++cap)
                nodes[from].m_pNextBestNode[hull][cap] = routes.offsets[from][hull][cap];
    for (int hull = 0; hull < Hulls; ++hull)
        for (int cap = 0; cap < Capabilities; ++cap)
            for (int from = 0; from < table.nodeCount; ++from)
                for (int to = 0; to < table.nodeCount; ++to)
                    assert(table.next[NextNodeIndex(table.nodeCount, RouteSetIndex(hull, cap), from, to)] ==
                           graph.NextNodeInRoute(from, to, hull, cap));
}

void CheckGraphRoundTrip(const std::vector<Node>& nodes, const std::vector<Link>& links,
                        const NextNodeTable& table, const CompressedRoutes& routes)
{
    auto graph = MakeRuntimeGraph(nodes, links);
    StoreCompressedRoutes(graph, routes);
    graph.m_fRoutingComplete = TRUE;
    graph.BuildRegionTables();
    graph.m_nHashLinks = 3 * graph.m_cLinks / 2 + 3;
    graph.m_pHashLinks = static_cast<short*>(malloc(sizeof(short) * graph.m_nHashLinks));
    std::fill(graph.m_pHashLinks, graph.m_pHashLinks + graph.m_nHashLinks, short(ENTRY_STATE_EMPTY));
    std::fill(std::begin(graph.m_HashPrimes), std::end(graph.m_HashPrimes), 1);
    char map[] = "routing_regression";
    assert(TRUE == graph.FSaveGraph(map));
    FILE* file = fopen("maps/graphs/routing_regression.nod", "rb");
    assert(file);
    fseek(file, 0, SEEK_END);
    g_fileData.resize(ftell(file));
    rewind(file);
    assert(g_fileData.size() == fread(g_fileData.data(), 1, g_fileData.size(), file));
    fclose(file);

    CGraph loaded = {};
    assert(TRUE == loaded.FLoadGraph(map));
    assert(TRUE == loaded.FSetGraphPointers());
    for (int hull = 0; hull < Hulls; ++hull)
        for (int cap = 0; cap < Capabilities; ++cap)
            for (int from = 0; from < table.nodeCount; ++from)
                for (int to = 0; to < table.nodeCount; ++to)
                    assert(table.next[NextNodeIndex(table.nodeCount, RouteSetIndex(hull, cap), from, to)] ==
                           loaded.NextNodeInRoute(from, to, hull, cap));
    loaded.InitGraph();
    graph.InitGraph();
}

static void GrowingQueue()
{
    constexpr int Count = 1024;
    CQueuePriority queue;
    for (int i = Count - 1; i >= 0; --i) queue.Insert(i, float(i));
    assert(Count == queue.Size());
    for (int i = 0; i < Count; ++i)
    {
        float priority;
        assert(i == queue.Remove(priority));
        assert(float(i) == priority);
    }
    assert(queue.Empty());
    queue.Insert(7, 0);
    float priority;
    assert(7 == queue.Remove(priority));
    assert(queue.Empty());

    // The useful branch is inserted after the old 100 entry limit was reached.
    constexpr int Leaves = 256;
    constexpr int Destination = Leaves + 1;
    std::vector<Node> nodes(Leaves + 2);
    std::vector<Link> links;
    for (int leaf = 1; leaf <= Leaves; ++leaf)
        links.push_back({0, leaf, leaf == Leaves ? 1.0f : 2.0f});
    links.push_back({0, Destination, 50});
    nodes[0] = {0, int(links.size())};
    nodes[Leaves] = {int(links.size()), 1};
    links.push_back({Leaves, Destination, 1});
    auto graph = MakeRuntimeGraph(nodes, links);
    int path[MAX_PATH_SIZE];
    assert(3 == graph.FindShortestPath(path, 0, Destination, NODE_HUMAN_HULL, 0));
    assert(0 == path[0] && Leaves == path[1] && Destination == path[2]);
    assert(0 == graph.FindShortestPath(path, 0, Destination, Hulls, 0));
    graph.InitGraph();
}

static void HullsAndCapabilities()
{
    const std::vector<Node> nodes{{0, 2}, {2, 1}, {3, 0}, {3, 0}};
    const std::vector<Link> links{{0, 1, 1}, {0, 2, 10}, {1, 2, 1}};
    auto graph = MakeRuntimeGraph(nodes, links);
    graph.m_pLinkPool[0].m_pLinkEnt = &g_doorEdict.v;
    graph.m_pLinkPool[1].m_afLinkInfo = bits_LINK_SMALL_HULL;
    graph.ComputeStaticRoutingTables();
    assert(graph.m_fRoutingComplete && graph.m_pRouteInfo);
    for (int hull = 0; hull < Hulls; ++hull)
    {
        assert((hull == NODE_SMALL_HULL ? 2 : 0) == graph.NextNodeInRoute(0, 2, hull, 0));
        assert(1 == graph.NextNodeInRoute(0, 2, hull, 1));
    }
    assert(2 == graph.NextNodeInRoute(2, 0, 0, 1));
    assert(0 == graph.NextNodeInRoute(0, 3, 0, 1));
    int path[MAX_PATH_SIZE];
    assert(3 == graph.FindShortestPath(path, 0, 2, NODE_HUMAN_HULL, bits_CAP_OPEN_DOORS));
    assert(0 == path[0] && 1 == path[1] && 2 == path[2]);
    assert(0 == graph.FindShortestPath(path, 0, 2, NODE_HUMAN_HULL, 0));
    graph.InitGraph();

    // Directed, zero weight, parallel and disconnected links remain valid.
    const std::vector<Node> directedNodes{{0, 3}, {3, 1}, {4, 0}, {4, 0}};
    const std::vector<Link> directedLinks{{0, 1, 5}, {0, 1, 0}, {0, 2, 9}, {1, 2, 0}};
    graph = MakeRuntimeGraph(directedNodes, directedLinks);
    graph.ComputeStaticRoutingTables();
    assert(graph.m_fRoutingComplete);
    assert(1 == graph.NextNodeInRoute(0, 2, 0, 0));
    assert(2 == graph.NextNodeInRoute(2, 0, 0, 0));
    graph.InitGraph();
}

static void RuntimeFallback()
{
    constexpr int Leaves = 400;
    std::vector<Node> nodes(Leaves + 1);
    std::vector<Link> links;
    nodes[0] = {0, Leaves};
    for (int leaf = 1; leaf <= Leaves; ++leaf) links.push_back({0, leaf, 1});
    for (int leaf = 1; leaf <= Leaves; ++leaf)
    {
        nodes[leaf] = {int(links.size()), 1};
        links.push_back({leaf, 0, 1});
    }
    auto graph = MakeRuntimeGraph(nodes, links);
    const auto numbers = OrderNodesForRoutes(nodes, links);
    graph.SortNodes();
    for (int old = 0; old <= Leaves; ++old)
        assert(old == graph.m_pNodes[numbers[old]].m_sHintType);
    for (int node = 0; node <= Leaves; ++node)
        for (int link = 0; link < graph.m_pNodes[node].m_cNumLinks; ++link)
            assert(node == graph.NodeLink(node, link).m_iSrcNode);
    assert(BuildStaticRoutes(graph));
    assert(!graph.m_pRouteInfo && 0 == graph.m_nRouteInfo);
    const int center = numbers[0];
    for (int hull = 0; hull < Hulls; ++hull)
        for (int cap = 0; cap < Capabilities; ++cap)
            for (int leaf = 1; leaf <= Leaves; ++leaf)
            {
                assert(center == graph.NextNodeInRoute(numbers[leaf], center, hull, cap));
                assert(numbers[leaf] == graph.NextNodeInRoute(center, numbers[leaf], hull, cap));
                const int other = numbers[leaf == Leaves ? 1 : leaf + 1];
                assert(center == graph.NextNodeInRoute(numbers[leaf], other, hull, cap));
            }
    assert(-1 == graph.NextNodeInRoute(-1, center, 0, 0));
    assert(center == graph.NextNodeInRoute(center, Leaves + 1, 0, 0));
    assert(center == graph.NextNodeInRoute(center, 0, -1, 0));
    assert(center == graph.NextNodeInRoute(center, 0, Hulls, 0));
    assert(center == graph.NextNodeInRoute(center, 0, 0, Capabilities));
    int path[MAX_PATH_SIZE];
    assert(3 == graph.FindShortestPath(path, numbers[1], numbers[2], NODE_HUMAN_HULL, 0));
    assert(numbers[1] == path[0] && center == path[1] && numbers[2] == path[2]);
    char map[] = "must_not_save";
    const int directories = g_directoryCalls;
    assert(FALSE == graph.FSaveGraph(map));
    assert(directories == g_directoryCalls);
    assert(!std::filesystem::exists("maps/graphs/must_not_save.nod"));

    // Loading a v16 graph into the same object must release the fallback table.
    char savedMap[] = "routing_regression";
    assert(TRUE == graph.FLoadGraph(savedMap));
    assert(s_UncompressedRoutes.empty());
    assert(graph.m_pRouteInfo);
    graph.InitGraph();

    graph = MakeRuntimeGraph(nodes, links);
    assert(BuildStaticRoutes(graph));
    assert(!s_UncompressedRoutes.empty());
    auto otherGraph = MakeRuntimeGraph(nodes, links);
    assert(BuildStaticRoutes(otherGraph));
    assert(2 == s_UncompressedRoutes.size());
    otherGraph.InitGraph();
    assert(1 == s_UncompressedRoutes.size());
    // Recomputing a compressible graph at the same address releases the fallback.
    graph.m_cLinks = 0;
    for (int i = 0; i <= Leaves; ++i)
    {
        graph.m_pNodes[i].m_iFirstLink = 0;
        graph.m_pNodes[i].m_cNumLinks = 0;
    }
    assert(BuildStaticRoutes(graph));
    assert(graph.m_pRouteInfo && s_UncompressedRoutes.empty());
    assert(0 == graph.NextNodeInRoute(0, 1, 0, 0));
    graph.m_cLinks = int(links.size());
    for (int i = 0; i <= Leaves; ++i)
    {
        graph.m_pNodes[i].m_iFirstLink = nodes[i].firstLink;
        graph.m_pNodes[i].m_cNumLinks = nodes[i].linkCount;
    }
    assert(BuildStaticRoutes(graph));
    assert(!graph.m_pRouteInfo && 1 == s_UncompressedRoutes.size());
    // Rebuilding to an invalid graph clears the old table and disables the graph.
    graph.m_pLinkPool[0].m_flWeight = std::numeric_limits<float>::quiet_NaN();
    assert(!BuildStaticRoutes(graph));
    assert(!graph.m_fGraphPresent && !graph.m_fGraphPointersSet && !graph.m_fRoutingComplete);
    assert(!graph.m_pNodes && !graph.m_pLinkPool && !graph.m_pRouteInfo);
    assert(s_UncompressedRoutes.empty());
    assert(0 == graph.FindShortestPath(path, 0, 1, NODE_HUMAN_HULL, 0));
    graph.InitGraph();
}

void RuntimeRouting()
{
    GrowingQueue();
    HullsAndCapabilities();
    // Prepare a real v16 file and LOAD_FILE_FOR_ME bytes for fallback replacement.
    const std::vector<Node> nodes{{0, 1}, {1, 0}};
    const std::vector<Link> links{{0, 1, 1}};
    const auto table = ComputeNextNodes(nodes, links, {LinkMask(0xff)});
    CompressedRoutes routes;
    assert(CompressRoutes(table, routes));
    CheckGraphRoundTrip(nodes, links, table, routes);
    RuntimeFallback();
    puts("PASS: queue, CGraph masks, sort, fallback lifecycle and v16 save/load");
}
