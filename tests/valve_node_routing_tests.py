"""Compile and exercise Half-Life node routing with the host sanitizers."""
from pathlib import Path
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from cxx_toolchain import compile_program
from valve_node_graph_tests import HARNESS, NODES_CPP, NODES_H, extract_function


def main():
    source = NODES_CPP.read_text(encoding='latin-1')
    queue = '\n\n'.join(extract_function(source, signature) for signature in (
        'CQueuePriority :: CQueuePriority',
        'void CQueuePriority :: Insert',
        'int CQueuePriority :: Remove',
        'void CQueuePriority::Heap_SiftDown',
        'void CQueuePriority::Heap_SiftUp',
    ))
    routing = '\n\n'.join(extract_function(source, signature) for signature in (
        'void CGraph :: InitGraph',
        'int CGraph::NextNodeInRoute',
        'static int LinkHullMask',
        'int CGraph :: FindShortestPath',
        'static std::vector<NodeGraphRouting::Node> RoutingNodes',
        'static std::vector<NodeGraphRouting::Link> RoutingLinks',
        'void CGraph::SortNodes',
        'inline int CALC_RANGE',
        'void CGraph::BuildRegionTables',
        'static int RouteCapabilityMask',
        'static std::vector<NodeGraphRouting::LinkMask> StaticRouteLinkMasks',
        'static void StoreCompressedRoutes',
        'static void StoreNextNodes',
        'void CGraph :: ComputeStaticRoutingTables',
        'static bool BuildStaticRoutes',
        'int CGraph :: FLoadGraph',
        'int CGraph :: FSaveGraph',
        'int CGraph :: FSetGraphPointers',
    ))
    declarations = source[source.index('static std::unordered_map'):source.index('static_assert(MAX_NODES')]
    code = HARNESS.split('__EXTRACTED__')[0] + r'''
#define HEAP_LEFT_CHILD(x) (2*(x)+1)
#define HEAP_RIGHT_CHILD(x) (2*(x)+2)
#define HEAP_PARENT(x) (((x)-1)/2)
''' + queue + declarations
    harness = Path(__file__).with_name('valve_node_routing_harness.cpp').read_text()
    code += harness.replace('__EXTRACTED_ROUTING__', routing)
    with tempfile.TemporaryDirectory(prefix='goldsrc-valve-node-routing-') as folder:
        folder = Path(folder)
        test_cpp = folder / 'test.cpp'
        test_cpp.write_text(code, encoding='utf-8')
        exe = compile_program(
            [test_cpp, Path(__file__).with_name('valve_node_routing_cases.cpp'),
             NODES_H.with_name('node_graph_routing.cpp')],
            folder / 'test', includes=[NODES_H.parent], sanitizers=['address', 'undefined'],
        )
        for case in ('shortest', 'compression', 'ordering', 'wrap', 'full_sequence',
                     'huge_weights', 'unencodable', 'large', 'invalid', 'runtime'):
            subprocess.run([str(exe), case], check=True, cwd=folder, timeout=180)
            print(f'PASS: {case}', flush=True)


if __name__ == '__main__':
    main()
