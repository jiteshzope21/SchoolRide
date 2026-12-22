import React, { useEffect, useRef, useState } from 'react';
import L from 'leaflet';

export interface MapMarkerItem {
  id: string;
  lat: number;
  lng: number;
  label: string;
  sublabel?: string;
  type?: 'school' | 'start' | 'stop' | 'student' | 'bus_moving' | 'bus_stationary' | 'bus_stale' | 'bus_deviation' | 'bus_completed';
  sequence?: number;
}

export interface SchoolMapProps {
  center?: [number, number];
  zoom?: number;
  markers?: MapMarkerItem[];
  polyline?: [number, number][];
  secondaryPolyline?: [number, number][];
  isApproximateRoute?: boolean;
  heightClass?: string;
  interactivePick?: boolean;
  onPickLocation?: (lat: number, lng: number) => void;
  ariaLabel?: string;
}

function createPinIcon(type: MapMarkerItem['type'] = 'stop', sequence?: number) {
  let bg = '#2563eb';
  let text = sequence !== undefined ? String(sequence) : '•';
  if (type === 'school') {
    bg = '#0f172a';
    text = 'S';
  } else if (type === 'start') {
    bg = '#059669';
    text = 'A';
  } else if (type === 'student') {
    bg = '#7c3aed';
    text = 'H';
  } else if (type === 'bus_moving') {
    bg = '#16a34a';
    text = 'B';
  } else if (type === 'bus_stationary') {
    bg = '#2563eb';
    text = 'B';
  } else if (type === 'bus_stale') {
    bg = '#64748b';
    text = '!';
  } else if (type === 'bus_deviation') {
    bg = '#dc2626';
    text = '!';
  } else if (type === 'bus_completed') {
    bg = '#0d9488';
    text = '✓';
  }

  return L.divIcon({
    className: 'schoolride-pin',
    html: `<div style="background:${bg};color:#fff;width:28px;height:28px;border-radius:9999px;display:flex;align-items:center;justify-content:center;font-weight:700;font-size:12px;border:2px solid #fff;box-shadow:0 2px 6px rgba(0,0,0,0.35);">${text}</div>`,
    iconSize: [28, 28],
    iconAnchor: [14, 14],
    popupAnchor: [0, -14],
  });
}

export const SchoolMap: React.FC<SchoolMapProps> = ({
  center = [28.6139, 77.209],
  zoom = 13,
  markers = [],
  polyline = [],
  secondaryPolyline = [],
  isApproximateRoute = false,
  heightClass = 'h-80',
  interactivePick = false,
  onPickLocation,
  ariaLabel = 'Interactive transport route map',
}) => {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<L.Map | null>(null);
  const layerGroupRef = useRef<L.LayerGroup | null>(null);
  const hasFittedBoundsRef = useRef(false);
  const prevRouteLenRef = useRef(0);
  const [tileError, setTileError] = useState(false);

  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;

    const map = L.map(containerRef.current, {
      center,
      zoom,
      scrollWheelZoom: true,
      zoomAnimation: false,
      fadeAnimation: false,
    });

    const tiles = L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
      attribution: '&copy; OpenStreetMap contributors',
      maxZoom: 19,
    });
    tiles.on('tileerror', () => setTileError(true));
    tiles.on('load', () => setTileError(false));
    tiles.addTo(map);

    const group = L.layerGroup().addTo(map);
    mapRef.current = map;
    layerGroupRef.current = group;

    const invalidateTimer = window.setTimeout(() => {
      if (mapRef.current) mapRef.current.invalidateSize();
    }, 150);

    return () => {
      window.clearTimeout(invalidateTimer);
      map.stop();
      map.remove();
      mapRef.current = null;
      layerGroupRef.current = null;
      hasFittedBoundsRef.current = false;
    };
  }, []);

  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;

    const handleClick = (e: L.LeafletMouseEvent) => {
      if (interactivePick && onPickLocation) {
        onPickLocation(Number(e.latlng.lat.toFixed(6)), Number(e.latlng.lng.toFixed(6)));
      }
    };

    map.on('click', handleClick);
    return () => {
      map.off('click', handleClick);
    };
  }, [interactivePick, onPickLocation]);

  useEffect(() => {
    const map = mapRef.current;
    const group = layerGroupRef.current;
    if (!map || !group) return;

    group.clearLayers();
    const boundsPoints: [number, number][] = [];

    if (secondaryPolyline.length >= 2) {
      L.polyline(secondaryPolyline, {
        color: '#94a3b8',
        weight: 3,
        dashArray: '5 6',
        opacity: 0.8,
      }).addTo(group);
      secondaryPolyline.forEach((pt) => boundsPoints.push(pt));
    }

    if (polyline.length >= 2) {
      L.polyline(polyline, {
        color: isApproximateRoute ? '#d97706' : '#2563eb',
        weight: 4,
        dashArray: isApproximateRoute ? '6 8' : undefined,
        opacity: 0.85,
      }).addTo(group);
      polyline.forEach((pt) => boundsPoints.push(pt));
    }

    markers.forEach((m) => {
      const marker = L.marker([m.lat, m.lng], {
        icon: createPinIcon(m.type, m.sequence),
      }).addTo(group);
      const popupHtml = `<div style="font-size:13px;"><strong>${m.label}</strong>${
        m.sublabel ? `<div style="color:#475569;margin-top:2px;">${m.sublabel}</div>` : ''
      }</div>`;
      marker.bindPopup(popupHtml);
      boundsPoints.push([m.lat, m.lng]);
    });

    // Fit bounds on initial load or when route geometry changes, avoiding jarring jumps on live GPS ticks
    const routeChanged = prevRouteLenRef.current !== polyline.length;
    prevRouteLenRef.current = polyline.length;
    if (!hasFittedBoundsRef.current || routeChanged) {
      if (boundsPoints.length > 1) {
        map.fitBounds(L.latLngBounds(boundsPoints), { padding: [36, 36], maxZoom: 15 });
        hasFittedBoundsRef.current = true;
      } else if (boundsPoints.length === 1) {
        map.setView(boundsPoints[0], 14);
        hasFittedBoundsRef.current = true;
      } else {
        map.setView(center, zoom);
      }
    }
  }, [markers, polyline, secondaryPolyline, isApproximateRoute, center, zoom]);

  const handleRecenter = () => {
    const map = mapRef.current;
    if (!map) return;
    const pts: [number, number][] = [
      ...polyline,
      ...secondaryPolyline,
      ...markers.map((m) => [m.lat, m.lng] as [number, number]),
    ];
    if (pts.length > 1) {
      map.fitBounds(L.latLngBounds(pts), { padding: [36, 36], maxZoom: 15 });
    } else if (pts.length === 1) {
      map.setView(pts[0], 14);
    } else {
      map.setView(center, zoom);
    }
  };

  return (
    <div className="relative w-full rounded-xl overflow-hidden border border-slate-200 bg-slate-100" role="region" aria-label={ariaLabel}>
      <div ref={containerRef} className={`w-full ${heightClass}`} />
      <button
        type="button"
        onClick={handleRecenter}
        aria-label="Recenter map"
        className="absolute bottom-2 right-2 z-[400] rounded-lg bg-white/95 border border-slate-200 px-3 py-1.5 text-xs font-semibold text-slate-700 shadow-sm hover:bg-slate-50"
      >
        Recenter
      </button>
      {interactivePick && (
        <div className="absolute bottom-2 left-2 z-[400] rounded-md bg-white/90 px-2.5 py-1 text-xs font-medium text-slate-700 shadow">
          Click on map to set coordinates
        </div>
      )}
      {tileError && (
        <div className="absolute top-2 left-2 z-[400] rounded-md bg-slate-900/85 px-2.5 py-1 text-[11px] font-medium text-white shadow-sm">
          Map tiles temporarily unavailable — stop and bus coordinates remain active
        </div>
      )}
      {polyline.length >= 2 && isApproximateRoute && (
        <div className="absolute top-2 right-2 z-[400] rounded-md bg-amber-50 border border-amber-200 px-2.5 py-1 text-xs font-medium text-amber-800 shadow-sm">
          Approximate straight-line visualization (routing service unavailable)
        </div>
      )}
    </div>
  );
};
