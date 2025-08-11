#!/usr/bin/env python3
import os
import sys
import subprocess
import webbrowser
from dataclasses import dataclass
from typing import Optional, Tuple, Any, Dict
import json
import requests
import argparse

"""
CLI-only tool. GUI components are disabled for now per user preference.
"""

try:
    from PIL import Image, ExifTags
except Exception:
    Image = None  # type: ignore
    ExifTags = None  # type: ignore

from shutil import which


@dataclass
class GpsCoordinates:
    latitude: float
    longitude: float


def is_tool_available(command: str) -> bool:
    return which(command) is not None


def _convert_to_degrees(value: Any) -> float:
    """
    Convert EXIF GPS rational tuples to float degrees.
    Accepts formats like:
      - ((deg_num, deg_den), (min_num, min_den), (sec_num, sec_den))
      - [deg, min, sec] already as floats
    """
    def rational_to_float(r: Any) -> float:
        if isinstance(r, tuple) and len(r) == 2 and all(isinstance(x, (int, float)) for x in r):
            num, den = r
            return float(num) / float(den or 1)
        return float(r)

    if isinstance(value, (list, tuple)) and len(value) == 3:
        d = rational_to_float(value[0])
        m = rational_to_float(value[1])
        s = rational_to_float(value[2])
        return d + (m / 60.0) + (s / 3600.0)
    return float(value)


def extract_gps_with_exiftool(image_path: str) -> Optional[GpsCoordinates]:
    if not is_tool_available("exiftool"):
        return None
    try:
        # -n for numeric output; request specific tags so exiftool uses compact tag names
        out = subprocess.check_output(
            [
                "exiftool",
                "-n",
                "-GPSLatitude",
                "-GPSLongitude",
                image_path,
            ],
            text=True,
            stderr=subprocess.STDOUT,
        )
    except Exception:
        return None

    lat: Optional[float] = None
    lon: Optional[float] = None
    for line in out.splitlines():
        line = line.strip()
        if not line or ":" not in line:
            continue
        key, value = line.split(":", 1)
        key_norm = key.strip().lower().replace(" ", "")
        val_str = value.strip()
        if key_norm == "gpslatitude":
            try:
                lat = float(val_str)
            except Exception:
                pass
        elif key_norm == "gpslongitude":
            try:
                lon = float(val_str)
            except Exception:
                pass

    if lat is not None and lon is not None:
        return GpsCoordinates(latitude=lat, longitude=lon)
    return None


def extract_gps_with_pillow(image_path: str) -> Optional[GpsCoordinates]:
    if Image is None:
        return None
    try:
        with Image.open(image_path) as img:
            exif = getattr(img, "_getexif", lambda: None)()
            if not exif:
                return None
    except Exception:
        return None

    tag_name_by_id = {}
    gps_tag_map = {}
    if ExifTags is not None:
        tag_name_by_id = {v: k for k, v in ExifTags.TAGS.items()}
        gps_tag_map = ExifTags.GPSTAGS

    gps_ifd_id = tag_name_by_id.get("GPSInfo")
    if gps_ifd_id is None or gps_ifd_id not in exif:
        return None

    gps_info_raw = exif[gps_ifd_id]
    if not isinstance(gps_info_raw, dict):
        return None

    # Build readable GPS dict
    gps_info = {}
    for key, val in gps_info_raw.items():
        desc = gps_tag_map.get(key, key)
        gps_info[desc] = val

    lat_val = gps_info.get("GPSLatitude")
    lat_ref = gps_info.get("GPSLatitudeRef")
    lon_val = gps_info.get("GPSLongitude")
    lon_ref = gps_info.get("GPSLongitudeRef")

    if not (lat_val and lat_ref and lon_val and lon_ref):
        return None

    try:
        lat = _convert_to_degrees(lat_val)
        if str(lat_ref).upper().strip() == "S":
            lat = -lat
        lon = _convert_to_degrees(lon_val)
        if str(lon_ref).upper().strip() == "W":
            lon = -lon
        return GpsCoordinates(latitude=lat, longitude=lon)
    except Exception:
        return None


def extract_gps_coordinates(image_path: str) -> Optional[GpsCoordinates]:
    # Prefer exiftool if available for broader format support; fallback to Pillow
    coords = extract_gps_with_exiftool(image_path)
    if coords is not None:
        return coords
    return extract_gps_with_pillow(image_path)


def build_maps_url(latitude: float, longitude: float, zoom: int = 16, embed: bool = False) -> str:
    if embed:
        return f"https://maps.google.com/maps?q={latitude},{longitude}&z={zoom}&output=embed"
    return f"https://maps.google.com/?q={latitude},{longitude}&z={zoom}"


def _extract_exif_summary_with_exiftool(image_path: str) -> Optional[Dict[str, Optional[str]]]:
    if not is_tool_available("exiftool"):
        return None
    tags = [
        "-j",
        "-n",
        "-DateTimeOriginal",
        "-CreateDate",
        "-Make",
        "-Model",
        "-LensModel",
        "-Software",
        "-GPSLatitude",
        "-GPSLongitude",
        "-GPSAltitude",
    ]
    try:
        out = subprocess.check_output(["exiftool", *tags, image_path], text=True, stderr=subprocess.STDOUT)
        parsed = json.loads(out)
        if not isinstance(parsed, list) or not parsed:
            return None
        obj = parsed[0]
    except Exception:
        return None
    data: Dict[str, Optional[str]] = {
        "date": None,
        "make": None,
        "model": None,
        "lens_model": None,
        "software": None,
        "gps_lat": None,
        "gps_lon": None,
        "gps_alt": None,
    }
    def get(key: str) -> Optional[str]:
        val = obj.get(key)
        if val is None:
            return None
        return str(val)

    data["date"] = get("DateTimeOriginal") or get("CreateDate")
    data["make"] = get("Make")
    data["model"] = get("Model") or get("CameraModelName")
    data["lens_model"] = get("LensModel")
    data["software"] = get("Software")
    data["gps_lat"] = get("GPSLatitude")
    data["gps_lon"] = get("GPSLongitude")
    data["gps_alt"] = get("GPSAltitude")
    return data


def _extract_exif_summary_with_pillow(image_path: str) -> Optional[Dict[str, Optional[str]]]:
    if Image is None:
        return None
    try:
        with Image.open(image_path) as img:
            exif = getattr(img, "_getexif", lambda: None)()
            if not exif:
                return None
    except Exception:
        return None

    data: Dict[str, Optional[str]] = {
        "date": None,
        "make": None,
        "model": None,
        "lens_model": None,
        "software": None,
        "gps_lat": None,
        "gps_lon": None,
        "gps_alt": None,
    }

    tag_name_by_id = {v: k for k, v in ExifTags.TAGS.items()} if ExifTags else {}
    gps_tag_map = ExifTags.GPSTAGS if ExifTags else {}

    # Date and device info
    def get_tag(name: str) -> Optional[str]:
        tag_id = tag_name_by_id.get(name)
        if tag_id is None:
            return None
        value = exif.get(tag_id)
        return str(value) if value is not None else None

    data["date"] = get_tag("DateTimeOriginal") or get_tag("CreateDate") or get_tag("DateTime")
    data["make"] = get_tag("Make")
    data["model"] = get_tag("Model")
    data["lens_model"] = get_tag("LensModel")
    data["software"] = get_tag("Software")

    # GPS block
    gps_ifd_id = tag_name_by_id.get("GPSInfo")
    if gps_ifd_id is not None and gps_ifd_id in exif:
        gps_raw = exif[gps_ifd_id]
        if isinstance(gps_raw, dict):
            gps_info: Dict[str, Any] = {}
            for key, val in gps_raw.items():
                desc = gps_tag_map.get(key, key)
                gps_info[desc] = val
            lat_val = gps_info.get("GPSLatitude")
            lat_ref = gps_info.get("GPSLatitudeRef")
            lon_val = gps_info.get("GPSLongitude")
            lon_ref = gps_info.get("GPSLongitudeRef")
            alt_val = gps_info.get("GPSAltitude")
            alt_ref = gps_info.get("GPSAltitudeRef")
            try:
                if lat_val and lat_ref and lon_val and lon_ref:
                    lat = _convert_to_degrees(lat_val)
                    if str(lat_ref).upper().strip() == "S":
                        lat = -lat
                    lon = _convert_to_degrees(lon_val)
                    if str(lon_ref).upper().strip() == "W":
                        lon = -lon
                    data["gps_lat"] = f"{lat}"
                    data["gps_lon"] = f"{lon}"
                if alt_val is not None:
                    alt = alt_val
                    # Might be a rational
                    if isinstance(alt, tuple) and len(alt) == 2:
                        num, den = alt
                        alt = float(num) / float(den or 1)
                    # AltitudeRef: 1 = below sea level
                    if alt_ref in (1, b"\x01"):
                        try:
                            alt = -float(alt)
                        except Exception:
                            pass
                    data["gps_alt"] = f"{alt}"
            except Exception:
                pass
    return data


def extract_exif_summary(image_path: str) -> Optional[Dict[str, Optional[str]]]:
    data = _extract_exif_summary_with_exiftool(image_path)
    if data is not None:
        return data
    return _extract_exif_summary_with_pillow(image_path)


def _format_cardinal(lat: float, lon: float) -> str:
    lat_c = "N" if lat >= 0 else "S"
    lon_c = "E" if lon >= 0 else "W"
    return f"{abs(lat):.6f}° {lat_c}, {abs(lon):.6f}° {lon_c}"


def print_exif_summary(summary: Dict[str, Optional[str]]) -> None:
    color_title = "\033[96m"  # bright cyan
    color_label = "\033[97m"  # bright white
    color_value = "\033[92m"  # green
    color_warn = "\033[93m"   # yellow
    reset = "\033[0m"

    def show(label: str, value: Optional[str]) -> None:
        if value is None or str(value).strip() == "":
            print(f"{color_label}{label}:{reset} {color_warn}Unknown{reset}")
        else:
            print(f"{color_label}{label}:{reset} {color_value}{value}{reset}")

    print(f"{color_title}EXIF Summary{reset}")
    show("Captured", summary.get("date"))
    device = " ".join(
        [x for x in [summary.get("make"), summary.get("model")] if x and x.strip()]
    ) or None
    show("Device", device)
    show("Lens", summary.get("lens_model"))
    show("Software", summary.get("software"))

    lat_str = summary.get("gps_lat")
    lon_str = summary.get("gps_lon")
    alt_str = summary.get("gps_alt")
    if lat_str and lon_str:
        try:
            lat_f = float(lat_str)
            lon_f = float(lon_str)
            coords_display = _format_cardinal(lat_f, lon_f)
            show("GPS", coords_display)
        except Exception:
            show("GPS", f"{lat_str}, {lon_str}")
    else:
        show("GPS", None)
    if alt_str:
        unit = " m" if alt_str.replace('.', '', 1).lstrip('-').isdigit() else ""
        show("Altitude", f"{alt_str}{unit}")


def reverse_geocode(lat: float, lon: float) -> Dict[str, Optional[str]]:
    url = "https://nominatim.openstreetmap.org/reverse"
    params = {
        "format": "jsonv2",
        "lat": f"{lat}",
        "lon": f"{lon}",
        "zoom": 10,
        "addressdetails": 1,
    }
    headers = {
        "User-Agent": os.environ.get("EXIFMAP_USER_AGENT", "exifmap/1.0 (OSINT tool)"),
        "Accept-Language": "en",
    }
    city: Optional[str] = None
    country: Optional[str] = None
    try:
        resp = requests.get(url, params=params, headers=headers, timeout=8)
        resp.raise_for_status()
        data = resp.json()
        addr = data.get("address", {}) if isinstance(data, dict) else {}
        if isinstance(addr, dict):
            city = addr.get("city") or addr.get("town") or addr.get("village") or addr.get("hamlet")
            country = addr.get("country")
    except Exception:
        pass
    return {"city": city, "country": country}


## GUI code removed (CLI-only)


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="exifmap",
        description="Extract GPS EXIF from an image, print EXIF, and open Google Maps."
    )
    parser.add_argument("file", nargs="?", help="Path to image file")
    return parser.parse_args(argv)


def run_cli(args: argparse.Namespace) -> int:
    if not args.file:
        print("No file provided.", file=sys.stderr)
        return 2
    if not os.path.exists(args.file):
        print(f"File not found: {args.file}", file=sys.stderr)
        return 2

    # Show colored ASCII Earth first (blue/green), then tool name
    blue = "\033[34m"
    green = "\033[32m"
    reset = "\033[0m"
    ascii_lines = [
        "        _____",
        "    ,-:` \\;',`'-, ",
        "  .'-;_,;  ':-;_,'.",
        " /;   '/    ,  _`.-\\",
        "| '`. (`     /` ` \\`|",
        "|:.  `\\`-.   \\_   / |",
        "|     (   `,  .`\\ ;'|",
        " \\     | .'     `-'/",
        "  `.   ;/        .'",
        "    `'-._____.",
    ]
    for idx, line in enumerate(ascii_lines):
        color = blue if idx % 2 == 0 else green
        print(f"{color}{line}{reset}")
    print()
    print("\033[1mExifMap by k1ra\033[0m")
    print()
    print()

    # Display concise, colored EXIF summary
    summary = extract_exif_summary(args.file)
    # Prepare pretty fixed-width labels
    label_width = 35
    color_label = "\033[97m"  # bright white
    color_value = "\033[92m"  # green
    color_warn = "\033[93m"   # yellow
    def kv(label: str, value: Optional[str]) -> None:
        val = value if (value is not None and str(value).strip() != "") else f"{color_warn}Unknown{reset}"
        print(f"{color_label}{label.ljust(label_width)}:{reset} {color_value}{val}{reset}")

    file_name = os.path.basename(args.file)
    date_val = None
    make_val = None
    model_val = None
    if summary is not None:
        date_val = summary.get("date")
        make_val = summary.get("make")
        model_val = summary.get("model")

    kv("File Name", file_name)
    kv("Device Manufacturer", make_val)
    kv("Camera Model Name", model_val)
    kv("Date/Time Original", date_val)

    coords = extract_gps_coordinates(args.file)
    if coords is None:
        print(f"{color_label}{'GPS Latitude'.ljust(label_width)}:{reset} {color_warn}Unknown{reset}")
        print(f"{color_label}{'GPS Longitude'.ljust(label_width)}:{reset} {color_warn}Unknown{reset}")
        print("No GPS EXIF data found.", file=sys.stderr)
        return 3

    url = build_maps_url(coords.latitude, coords.longitude, zoom=16, embed=False)

    kv("GPS Latitude", f"{coords.latitude:.6f}")
    kv("GPS Longitude", f"{coords.longitude:.6f}")

    # Reverse geocode to get city and country
    loc = reverse_geocode(coords.latitude, coords.longitude)
    kv("City", loc.get("city"))
    kv("Country", loc.get("country"))
    kv("Google Maps", url)

    # Ask before opening browser
    try:
        prompt = "\033[96mOpen Google Maps in your default browser? [y/N]: \033[0m"
        answer = input(prompt)
    except Exception:
        answer = ""
    if isinstance(answer, str) and answer.strip().lower().startswith("y"):
        try:
            webbrowser.open_new_tab(url)
        except Exception:
            pass

    return 0


def main() -> int:
    args = parse_args(sys.argv[1:])
    return run_cli(args)


if __name__ == "__main__":
    raise SystemExit(main())


