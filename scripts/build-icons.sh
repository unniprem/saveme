#!/bin/sh
# Render the home-screen PNG icons in static/brand from the SVGs beside them. The PNGs are
# committed, so run this only after changing icon.svg or app-icon.svg. Needs Docker:
# rsvg-convert runs in a throwaway Debian container.
#   icon.svg     -> icon-192.png, icon-512.png    (manifest "any": the logo as drawn)
#   app-icon.svg -> icon-maskable-512.png         (manifest "maskable": Android crops it)
#                -> apple-touch-icon.png (180px)  (iOS rounds the corners itself)
set -eu
brand="$(cd "$(dirname "$0")/../static/brand" && pwd)"
docker run --rm -v "$brand:/brand" debian:trixie-slim sh -euc '
  apt-get update -qq
  apt-get install -y -qq --no-install-recommends librsvg2-bin >/dev/null
  cd /brand
  rsvg-convert -w 192 -h 192 -o icon-192.png icon.svg
  rsvg-convert -w 512 -h 512 -o icon-512.png icon.svg
  rsvg-convert -w 512 -h 512 -o icon-maskable-512.png app-icon.svg
  rsvg-convert -w 180 -h 180 -o apple-touch-icon.png app-icon.svg
  chown "$(stat -c %u:%g .)" icon-192.png icon-512.png icon-maskable-512.png apple-touch-icon.png
'
ls -l "$brand"/*.png
