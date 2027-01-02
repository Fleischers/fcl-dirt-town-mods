#!/usr/bin/env python3
"""WGS84 <-> Dirt Town local (x, z) meter coordinate projection and verified
1024 x 1024 m rotated bounding box for the Novi Petrivtsi (Ravine & Kyiv Sea) site.

Dirt Town site coordinate conventions (verified against reference/test_site):
  - Origin (0, 0) = Top-Left corner of the site
  - +X (0..1024 m) = Left -> Right (with +40 deg rotation: NW -> SE along Kyiv Sea shore)
  - +Y (m)         = Elevation above [site].base
  - +Z (0..1024 m) = Top -> Bottom (with +40 deg rotation: NE shore -> SW Sviato-Pokrovska)
  - yaw_deg        = Compass heading clockwise from -Z (0=-Z, 90=+X, 180=+Z, 270=-X)
"""

from __future__ import annotations

import dataclasses
import math


SITE_NAME = "novi_petrivtsi"
SITE_SIZE_M = 1024.0
CELL_SIZE_M = 0.25
SITE_CELLS = int(round(SITE_SIZE_M / CELL_SIZE_M))  # 4096

# Verified +40 deg CCW rotated square:
#   - Top edge (Z = 0) runs NW -> SE parallel to the Kyiv Reservoir shoreline & both breakwaters.
#   - Bottom-left edge runs along Sviato-Pokrovska St. (R-02) & the start of Kniazia Sviatoslava St.
#   - Fits Sviato-Pokrovska, Khutir Savky, entire ravine + pond, serpentine, Wild Beach, and both breakwaters 1:1.
DEFAULT_CENTER_LAT = 50.631450
DEFAULT_CENTER_LON = 30.449100
DEFAULT_ROTATION_DEG = 40.0

# Real elevation reference points (meters above Baltic Sea level)
KYIV_SEA_LEVEL_M = 103.0
ELEV_OFFSET_M = 95.0  # Maps real 95..175 m ASL -> local 0..80 m above [site].base = 0.0


@dataclasses.dataclass(frozen=True)
class SiteBBox:
    center_lat: float = DEFAULT_CENTER_LAT
    center_lon: float = DEFAULT_CENTER_LON
    size_m: float = SITE_SIZE_M
    rotation_deg: float = DEFAULT_ROTATION_DEG

    @property
    def meters_per_deg_lat(self) -> float:
        """Exact WGS84 meridional arc length (meters per degree of latitude)."""
        a = 6378137.0
        e2 = 0.00669437999014
        phi = math.radians(self.center_lat)
        sin_p = math.sin(phi)
        m_rad = a * (1.0 - e2) / ((1.0 - e2 * sin_p * sin_p) ** 1.5)
        return math.radians(1.0) * m_rad

    @property
    def meters_per_deg_lon(self) -> float:
        """Exact WGS84 parallel arc length (meters per degree of longitude)."""
        a = 6378137.0
        e2 = 0.00669437999014
        phi = math.radians(self.center_lat)
        sin_p = math.sin(phi)
        n_rad = a / math.sqrt(1.0 - e2 * sin_p * sin_p)
        return math.radians(1.0) * n_rad * math.cos(phi)

    @property
    def half_span_lat(self) -> float:
        return (self.size_m * 0.5) / self.meters_per_deg_lat

    @property
    def half_span_lon(self) -> float:
        return (self.size_m * 0.5) / self.meters_per_deg_lon

    def wgs84_to_xz(self, lat: float, lon: float) -> tuple[float, float]:
        """Project WGS84 (lat, lon) -> Dirt Town local (x, z) meters (honoring rotation_deg)."""
        east_m = (lon - self.center_lon) * self.meters_per_deg_lon
        south_m = (self.center_lat - lat) * self.meters_per_deg_lat
        rad = math.radians(self.rotation_deg)
        c, s = math.cos(rad), math.sin(rad)
        dx = east_m * c + south_m * s
        dz = -east_m * s + south_m * c
        half = self.size_m * 0.5
        return (dx + half, dz + half)

    def xz_to_wgs84(self, x: float, z: float) -> tuple[float, float]:
        """Unproject Dirt Town local (x, z) meters -> WGS84 (lat, lon) (honoring rotation_deg)."""
        half = self.size_m * 0.5
        dx = x - half
        dz = z - half
        rad = math.radians(self.rotation_deg)
        c, s = math.cos(rad), math.sin(rad)
        east_m = dx * c - dz * s
        south_m = dx * s + dz * c
        lon = self.center_lon + east_m / self.meters_per_deg_lon
        lat = self.center_lat - south_m / self.meters_per_deg_lat
        return (lat, lon)

    @property
    def corners_wgs84(self) -> list[tuple[float, float]]:
        """Return the 4 WGS84 corners [TL(0,0), TR(W,0), BR(W,H), BL(0,H)]."""
        s = self.size_m
        return [
            self.xz_to_wgs84(0.0, 0.0),
            self.xz_to_wgs84(s, 0.0),
            self.xz_to_wgs84(s, s),
            self.xz_to_wgs84(0.0, s),
        ]

    @property
    def lat_min(self) -> float:
        return min(lat for lat, _ in self.corners_wgs84)

    @property
    def lat_max(self) -> float:
        return max(lat for lat, _ in self.corners_wgs84)

    @property
    def lon_min(self) -> float:
        return min(lon for _, lon in self.corners_wgs84)

    @property
    def lon_max(self) -> float:
        return max(lon for _, lon in self.corners_wgs84)

    def contains_xz(self, x: float, z: float, margin_m: float = 0.0) -> bool:
        return (margin_m <= x <= self.size_m - margin_m) and (margin_m <= z <= self.size_m - margin_m)

    def margin_m(self, x: float, z: float) -> float:
        return min(x, self.size_m - x, z, self.size_m - z)

    def as_dict(self) -> dict:
        return {
            "site_name": SITE_NAME,
            "size_m": self.size_m,
            "cells": SITE_CELLS,
            "cell_size_m": CELL_SIZE_M,
            "center_lat": round(self.center_lat, 6),
            "center_lon": round(self.center_lon, 6),
            "rotation_deg": round(self.rotation_deg, 2),
            "lat_min": round(self.lat_min, 6),
            "lat_max": round(self.lat_max, 6),
            "lon_min": round(self.lon_min, 6),
            "lon_max": round(self.lon_max, 6),
            "meters_per_deg_lat": round(self.meters_per_deg_lat, 3),
            "meters_per_deg_lon": round(self.meters_per_deg_lon, 3),
        }


# Reference landmarks verified against OpenStreetMap & satellite imagery
LANDMARKS = [
    ("sviatopokrovska_jct", "Перехрестя вул. Свято-Покровської та Князя Святослава", 50.63055, 30.44095),
    ("khutir_savky", "Музей «Хутір Савки» (вул. Князя Святослава, 50)", 50.63210, 30.44460),
    ("forward_station_pad", "Майданчик Forward Station (верх вул. Князя Святослава)", 50.63310, 30.44920),
    ("serpentine_top", "Початок серпантину вниз у яр", 50.63320, 30.44985),
    ("ravine_pond", "Ставок на дні яру", 50.63150, 30.44690),
    ("urochyshche_kniazhe", "Урочище Княже (центральний яр)", 50.63100, 30.45180),
    ("geological_section", "Ново-Петрівський геологічний розріз", 50.63470, 30.45010),
    ("wild_beach_center", "Дикий пляж (узбережжя Київського моря)", 50.63280, 30.45360),
    ("breakwater_north_tip", "Північний хвилеріз (край у морі)", 50.63420, 30.45390),
    ("breakwater_south_tip", "Південний хвилеріз (край у морі)", 50.63250, 30.45570),
    ("mezhyhirska_ridge", "вул. Межигірська (південний схил яру)", 50.62900, 30.44800),
]


def verify_landmarks(bbox: SiteBBox | None = None, min_margin_m: float = 10.0) -> list[dict]:
    box = bbox or SiteBBox()
    report = []
    for key, label, lat, lon in LANDMARKS:
        x, z = box.wgs84_to_xz(lat, lon)
        margin = box.margin_m(x, z)
        if margin < min_margin_m:
            raise ValueError(
                f"Landmark '{key}' ({label}) at ({x:.1f}, {z:.1f}) m has margin "
                f"{margin:.1f} m < required {min_margin_m:.1f} m"
            )
        report.append(
            {
                "id": key,
                "label": label,
                "lat": lat,
                "lon": lon,
                "x_m": round(x, 2),
                "z_m": round(z, 2),
                "edge_margin_m": round(margin, 2),
            }
        )
    return report


def main() -> None:
    box = SiteBBox()
    info = box.as_dict()
    print(
        f"=== Novi Petrivtsi 1024x1024 m Rotated Bounding Box "
        f"({SITE_CELLS}x{SITE_CELLS} @ {CELL_SIZE_M} m, rot={info['rotation_deg']:+.1f} deg) ==="
    )
    print(f"Center : {info['center_lat']:.6f} N, {info['center_lon']:.6f} E  -> (512.0, 512.0) m")
    print(f"Outer Lat: [{info['lat_min']:.6f}, {info['lat_max']:.6f}] N")
    print(f"Outer Lon: [{info['lon_min']:.6f}, {info['lon_max']:.6f}] E")
    print("-" * 88)
    rows = verify_landmarks(box)
    for r in rows:
        print(
            f"  {r['id']:<22} | ({r['lat']:.5f}, {r['lon']:.5f}) "
            f"-> X={r['x_m']:6.1f} m, Z={r['z_m']:6.1f} m | margin={r['edge_margin_m']:5.1f} m"
        )
    print("-" * 88)
    print(f"OK: All {len(rows)} key landmarks fit inside rotated 1024x1024 m square.")


if __name__ == "__main__":
    main()
