#!/usr/bin/env bash

set -e

if [ -z "$DEPENDENCY_MANAGER" ] ; then
  export DEPENDENCY_MANAGER=npm
fi

echo "Set SKIP_IIIF to something to disable generation of IIIF derivates"
./scripts/iiif.sh

# Convert Images
convert Source\ Files/Images/Textures/Red\ Lether.psd -resize 1000x -quality 20 static/images/red-lether.jpg
convert Source\ Files/Images/Textures/Red\ Lether.psd -resize 1000x -quality 20 static/images/red-lether.webp
convert Source\ Files/Images/Bill-Nye.psd[1] -resize 400x static/images/bill-nye.png
convert Source\ Files/Images/Bills-Finger.psd[0] -resize 110x static/images/bills-finger.png

echo "Generated images:"
ls -l static/images

find content/about/videos -name '*.jpg' -print -exec bash -c 'convert "{}" -resize 1152x -gravity center -background black -quality 95 -extent 1152x864 $(dirname "{}")/$(basename "{}" .jpg)-boxed.jpg' \;

echo "Calling theme scripts"
for SCRIPT in $PWD/themes/projektemacher-base/scripts/init/*.sh ; do
    echo "Running $SCRIPT"
    bash "$SCRIPT"
done

# Get Mastodon Backups
./scripts/mastodon-archive.sh

# Generate Previews
TARGETFORMAT=webp ./themes/projektemacher-base/scripts/preview.sh

# Favicons
SOURCE="themes/projektemacher-base/static/images/cm.svg" OPTIONS="-transparent white" ./themes/projektemacher-base/scripts/favicon.sh

cp themes/projektemacher-base/static/images/cm.svg static/images/
sed -i -E 's/fill-opacity:0.5/fill-opacity:1.0/g' static/images/cm.svg
convert -density 2400 static/images/cm.svg -resize '1024x1024!' static/images/logo.png

# Additional NPM dependencies - npm is a crappy piece of software, can't decouple install from cleanup
#npm install --ignore-scripts
#npm install --no-package-lock --no-save --force --cpu=arm64 --os=darwin sharp
#npm install --no-package-lock --no-save --force --cpu=x64 --os=linux --libc=glibc sharp
#npm install --no-package-lock --no-save --force --cpu=x64 --os=linux --libc=musl sharp

find content/iiif/ -name index.md -exec cp -n {} $(dirname {})/index.en.md \;
find content/@cmahnke/ -name index.md -exec cp -n {} $(dirname {})/index.en.md \;

npm run svgo
./themes/projektemacher-base/scripts/json-lint.sh
./themes/projektemacher-base/scripts/3d-models.sh

# 3D model previews (IIIF canvases + og:image) are generated, not committed:
# the IIIF manifest template fails the build without them. Must run after
# 3d-models.sh so glbs converted from .obj files exist. Needs the node
# dependencies and the Puppeteer browser installed by the init scripts.
npm run render-model-previews

# Shortcode web components (oxigraph-sparql, rdf-graph) are built from the
# sources in "Source Files/Mocks" and copied into assets/js/shortcodes and
# assets/scss/shortcodes. The bundles are committed, so this keeps them in
# sync with their sources; the dependency install is skipped when
# node_modules already exists (fresh CI checkouts start without it).
( cd "Source Files/Mocks" && { [ -d node_modules ] || npm i --no-audit --no-fund ; } && npm run shortcodes )

./scripts/bibtex.sh

# Regenerate the blog-visualisation graph PDF via headless Chrome (needs the
# HDT file and a Puppeteer browser). Falls back to the committed graph.pdf.
if [ -n "$RENDER_GRAPH_PDF" ] ; then
    npm run render-graph-pdf
else
    echo "Set RENDER_GRAPH_PDF to something to regenerate content/post/blog-visualisation/graph.pdf"
fi

find content/post -name '*.pdf' -print -exec convert -flatten -density 300 {}[0] -quality 100 {}.jpg \;
find content/post -name '*.mp4' -print -exec ffmpeg -y -ss 00:00:03 -i {} -vframes 1 {}.jpg \;

# PDF Viewer - build the full pdf.js viewer app, the npm pdfjs-dist package
# doesn't ship web/viewer.html (see scripts/pdfjs.sh)
./themes/projektemacher-base/scripts/pdfjs.sh

# ---------------------------
# - Setup for specific posts
# ---------------------------

# Wikidata related stuff
mkdir -p docs/meta/wikidata/

if [ `uname` = "Darwin" ] ; then
    echo "Downloading Wikidata HDT file"
    wget -O docs/meta/wikidata/enriched_entities.hdt https://christianmahnke.de/meta/wikidata/enriched_entities.hdt
fi

# IIIF touch
hugo --renderSegments manifests
./scripts/height-map.sh

# blog visualisation
convert -density 300 content/post/blog-visualisation/graph.pdf -quality 90 -define webp:sampling-factor=1x1 -define webp:sharp-yuv=1 content/post/blog-visualisation/graph.pdf.webp

# Plan for Sweethome 3D
convert -density 300 content/post/hang-pictures-in-sweethome3d/img/Gallerie-Alte-Post-plan.svg -quality 90 -define webp:sampling-factor=1x1 -define webp:sharp-yuv=1  content/post/hang-pictures-in-sweethome3d/img/Gallerie-Alte-Post-plan.svg.webp


echo "Make sure './scripts/post-build/index.sh' is executed"
if [ -d ./scripts/post-build ] ; then
    echo "Don't forget to run post build scripts after 'hugo'!"
fi
