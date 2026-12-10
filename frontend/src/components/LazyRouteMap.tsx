import React, { Suspense, lazy } from 'react';

// Leaflet is the largest dependency, so the map loads in its own chunk after the dashboard paints.
const RouteMap = lazy(() => import('./RouteMap'));

type Props = React.ComponentProps<typeof RouteMap>;

const LazyRouteMap: React.FC<Props> = props => (
  <Suspense fallback={<div className="relative w-full h-full bg-slate-100 overflow-hidden rounded-[2.5rem]" aria-label="Loading map" />}>
    <RouteMap {...props} />
  </Suspense>
);

export default LazyRouteMap;
