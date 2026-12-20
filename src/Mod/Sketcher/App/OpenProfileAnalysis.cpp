// SPDX-License-Identifier: LGPL-2.1-or-later
// SPDX-FileCopyrightText: 2026 FreeCAD contributors
// SPDX-FileNotice: Part of the FreeCAD project.

/******************************************************************************
 *                                                                            *
 *   FreeCAD is free software: you can redistribute it and/or modify          *
 *   it under the terms of the GNU Lesser General Public License as           *
 *   published by the Free Software Foundation, either version 2.1            *
 *   of the License, or (at your option) any later version.                   *
 *                                                                            *
 *   FreeCAD is distributed in the hope that it will be useful,               *
 *   but WITHOUT ANY WARRANTY; without even the implied warranty of           *
 *   MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.                      *
 *   See the GNU Lesser General Public License for more details.              *
 *                                                                            *
 *   You should have received a copy of the GNU Lesser General Public         *
 *   License along with FreeCAD. If not, see https://www.gnu.org/licenses     *
 *                                                                            *
 ******************************************************************************/

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <functional>
#include <numeric>
#include <unordered_map>
#include <utility>
#include <vector>

#include <Precision.hxx>

#include <Base/Vector3D.h>
#include <Mod/Part/App/Geometry.h>

#include "GeoList.h"
#include "OpenProfileAnalysis.h"


namespace Sketcher
{

namespace
{

struct CellKey
{
    std::int64_t x;
    std::int64_t y;

    bool operator==(const CellKey& other) const
    {
        return x == other.x && y == other.y;
    }
};

struct CellKeyHash
{
    std::size_t operator()(const CellKey& key) const noexcept
    {
        const auto hasher = std::hash<std::int64_t>();
        std::size_t hx = hasher(key.x);
        std::size_t hy = hasher(key.y);
        return hx ^ (hy + 0x9e3779b97f4a7c15ULL + (hx << 6) + (hx >> 2));
    }
};

bool isClosedCurve(const Part::Geometry* geometry)
{
    return geometry->is<Part::GeomCircle>() || geometry->is<Part::GeomEllipse>()
        || (geometry->is<Part::GeomBSplineCurve>()
            && static_cast<const Part::GeomBSplineCurve*>(geometry)->isPeriodic());
}

bool isOpenBoundedCurve(const Part::Geometry* geometry)
{
    return geometry->is<Part::GeomLineSegment>()
        || geometry->isDerivedFrom<Part::GeomArcOfConic>()
        || (geometry->is<Part::GeomBSplineCurve>() && !isClosedCurve(geometry));
}

}  // namespace

OpenProfileResult OpenProfileAnalyzer::analyze(const GeoListFacade& geolistfacade, double tolerance)
{
    OpenProfileResult result;

    tolerance = std::max(tolerance, Precision::Confusion());
    const double toleranceSquared = tolerance * tolerance;

    struct CandidateCurve
    {
        int geoId;
        Base::Vector3d startPoint;
        Base::Vector3d endPoint;
    };

    std::vector<CandidateCurve> candidates;

    for (std::size_t index = 0; index < geolistfacade.geomlist.size(); ++index) {
        const int geoId = geolistfacade.getGeoIdFromGeomListIndex(static_cast<int>(index));
        if (geoId < 0) {
            // External geometry and the sketch axes are not part of a sketch profile.
            continue;
        }

        const GeometryFacade* geometryFacade = geolistfacade.getGeometryFacadeFromGeoId(geoId);
        if (!geometryFacade || geometryFacade->getConstruction()
            || geometryFacade->isInternalAligned()) {
            continue;
        }

        const Part::Geometry* geometry = geometryFacade->getGeometry();
        if (!geometry || !isOpenBoundedCurve(geometry)) {
            continue;
        }

        const Base::Vector3d start = geolistfacade.getPoint(geoId, PointPos::start);
        const Base::Vector3d end = geolistfacade.getPoint(geoId, PointPos::end);
        candidates.push_back({geoId, start, end});
    }

    if (candidates.empty()) {
        return result;
    }

    const int curveCount = static_cast<int>(candidates.size());
    const int endpointCount = curveCount * 2;

    std::vector<Base::Vector3d> endpointPositions(endpointCount);
    std::vector<int> parent(endpointCount);
    std::iota(parent.begin(), parent.end(), 0);

    for (int i = 0; i < curveCount; ++i) {
        endpointPositions[2 * i] = candidates[i].startPoint;
        endpointPositions[2 * i + 1] = candidates[i].endPoint;
    }

    auto findRoot = [&parent](int element) {
        int root = element;
        while (parent[root] != root) {
            root = parent[root];
        }
        while (parent[element] != root) {
            int next = parent[element];
            parent[element] = root;
            element = next;
        }
        return root;
    };

    auto unite = [&parent, &findRoot](int first, int second) {
        int firstRoot = findRoot(first);
        int secondRoot = findRoot(second);
        if (firstRoot != secondRoot) {
            parent[secondRoot] = firstRoot;
        }
    };

    auto cellKey = [tolerance](const Base::Vector3d& point) {
        return CellKey {
            static_cast<std::int64_t>(std::floor(point.x / tolerance)),
            static_cast<std::int64_t>(std::floor(point.y / tolerance)),
        };
    };

    // Cluster endpoints which are geometrically coincident within tolerance. Using a spatial hash
    // keeps the analysis linear in the number of endpoints, which matters while dragging.
    std::unordered_map<CellKey, std::vector<int>, CellKeyHash> grid;
    grid.reserve(static_cast<std::size_t>(endpointCount) * 2);

    for (int endpoint = 0; endpoint < endpointCount; ++endpoint) {
        const Base::Vector3d& position = endpointPositions[endpoint];
        const CellKey key = cellKey(position);

        for (std::int64_t dx = -1; dx <= 1; ++dx) {
            for (std::int64_t dy = -1; dy <= 1; ++dy) {
                const auto found = grid.find(CellKey {key.x + dx, key.y + dy});
                if (found == grid.end()) {
                    continue;
                }

                for (int other : found->second) {
                    const Base::Vector3d& otherPosition = endpointPositions[other];
                    const double deltaX = position.x - otherPosition.x;
                    const double deltaY = position.y - otherPosition.y;
                    if (deltaX * deltaX + deltaY * deltaY <= toleranceSquared) {
                        unite(endpoint, other);
                    }
                }
            }
        }

        grid[key].push_back(endpoint);
    }

    std::vector<int> rootToCluster(endpointCount, -1);
    std::vector<Base::Vector3d> clusterPositions;
    std::vector<int> endpointCluster(endpointCount, -1);

    for (int endpoint = 0; endpoint < endpointCount; ++endpoint) {
        const int root = findRoot(endpoint);
        if (rootToCluster[root] == -1) {
            rootToCluster[root] = static_cast<int>(clusterPositions.size());
            clusterPositions.push_back(endpointPositions[endpoint]);
        }
        endpointCluster[endpoint] = rootToCluster[root];
    }

    const int clusterCount = static_cast<int>(clusterPositions.size());

    std::vector<int> degree(clusterCount, 0);
    std::vector<std::vector<std::pair<int, int>>> adjacency(clusterCount);

    for (int curveIndex = 0; curveIndex < curveCount; ++curveIndex) {
        const int startCluster = endpointCluster[2 * curveIndex];
        const int endCluster = endpointCluster[2 * curveIndex + 1];

        ++degree[startCluster];
        ++degree[endCluster];

        adjacency[startCluster].emplace_back(endCluster, curveIndex);
        if (endCluster != startCluster) {
            adjacency[endCluster].emplace_back(startCluster, curveIndex);
        }
    }

    for (int cluster = 0; cluster < clusterCount; ++cluster) {
        if (degree[cluster] != 2) {
            result.openVertices.push_back(clusterPositions[cluster]);
        }
    }

    std::sort(
        result.openVertices.begin(),
        result.openVertices.end(),
        [](const Base::Vector3d& first, const Base::Vector3d& second) {
            if (first.x != second.x) {
                return first.x < second.x;
            }
            return first.y < second.y;
        }
    );

    // An undirected edge belongs to a closed loop if and only if it is not a bridge. Using Tarjan's
    // bridge finding on the endpoint graph lets closed loops inside a branched sketch stay normal,
    // while dangling curves, gaps and bridges are reported as unclosed.
    std::vector<int> discovery(clusterCount, -1);
    std::vector<int> low(clusterCount, 0);
    std::vector<char> isBridge(curveCount, false);
    int timer = 0;

    struct DfsFrame
    {
        int vertex;
        int parent;
        int parentEdge;
        std::size_t nextEdge;
    };

    std::vector<DfsFrame> stack;

    for (int cluster = 0; cluster < clusterCount; ++cluster) {
        if (discovery[cluster] != -1) {
            continue;
        }

        discovery[cluster] = low[cluster] = timer++;
        stack.clear();
        stack.push_back({cluster, -1, -1, 0});

        while (!stack.empty()) {
            DfsFrame& frame = stack.back();
            const int vertex = frame.vertex;

            if (frame.nextEdge >= adjacency[vertex].size()) {
                const int parent = frame.parent;
                const int parentEdge = frame.parentEdge;
                stack.pop_back();

                if (parent != -1) {
                    low[parent] = std::min(low[parent], low[vertex]);
                    if (low[vertex] > discovery[parent]) {
                        isBridge[parentEdge] = true;
                    }
                }
                continue;
            }

            const auto [neighbor, edgeIndex] = adjacency[vertex][frame.nextEdge++];
            if (edgeIndex == frame.parentEdge) {
                continue;
            }

            if (discovery[neighbor] != -1) {
                low[vertex] = std::min(low[vertex], discovery[neighbor]);
            }
            else {
                discovery[neighbor] = low[neighbor] = timer++;
                stack.push_back({neighbor, vertex, edgeIndex, 0});
            }
        }
    }

    for (int curveIndex = 0; curveIndex < curveCount; ++curveIndex) {
        if (isBridge[curveIndex]) {
            result.openCurveGeoIds.insert(candidates[curveIndex].geoId);
        }
    }

    return result;
}

}  // namespace Sketcher
