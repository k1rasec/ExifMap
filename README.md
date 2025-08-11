## ExifMap

CLI tool to extract GPS EXIF from an image, print a concise EXIF summary, optionally reverse‑geocode the coordinates, and provide a Google Maps link. Optimized for Kali Linux usage in OSINT/DFIR workflows.

### Features
- Extracts GPS quickly via `exiftool` when available; falls back to Pillow.
- Prints device, model, capture time, software, GPS, and altitude when present.
- Reverse‑geocodes coordinates using OpenStreetMap Nominatim (city/country).
- Optionally opens Google Maps in your default browser.

### Quick start on Kali Linux (minimal)
Most Kali installs already include Python 3 and `exiftool`.

```bash
git clone https://github.com/<your-username>/ExifMap.git](https://github.com/k1rasec/ExifMap.git
cd ExifMap
python3 exifmap.py /path/to/image.jpg
```

If you get a ModuleNotFoundError (e.g., `requests` or `PIL`):
```bash
pip3 install -r requirements.txt
```

### Run example
```bash
python3 /path/to/ExifMap/exifmap.py /path/to/image.jpg
```

Example output (varies by file):
```
ExifMap by k1ra

File Name                         : example.jpg
Device Manufacturer               : Apple
Camera Model Name                 : iPhone 13
Date/Time Original                : 2024:05:21 14:03:22
GPS Latitude                      : 37.421999
GPS Longitude                     : -122.084057
City                              : Mountain View
Country                           : United States of America
Google Maps                       : https://maps.google.com/?q=37.421999,-122.084057&z=16
Open Google Maps in your default browser? [y/N]:
```

### Optional: quick alias
```bash
echo "alias exifmap='python3 /path/to/ExifMap/exifmap.py'" >> ~/.zshrc && source ~/.zshrc
exifmap /path/to/image.jpg
```



### Exit codes
- 0: Success with GPS data
- 2: No file provided or file not found
- 3: Processed file but no GPS EXIF data was found

### Troubleshooting
- No GPS data: Many services strip EXIF. Try a different original image.
- Install `exiftool`: While optional, it greatly improves metadata support.
- HEIC/RAW files: `exiftool` supports many formats; Pillow support may be limited.
- Browser didn’t open: The tool asks for confirmation; answer "y" or open the provided URL manually.

### Notes
- This tool reads files locally; reverse‑geocoding requires Internet access.
- Respect privacy and legal considerations when handling EXIF data.




