#!/usr/bin/env bash

set -e

DEST=${1}
BIN_SOURCE=${2}
SOURCE=${3}

mkdir -p $DEST

PREP_BIN="${PREP_BIN:-true}"

if [ "$PREP_BIN" = "true" ]; then
  cp $BIN_SOURCE/game/gk $DEST
  cp $BIN_SOURCE/goalc/goalc $DEST
  cp $BIN_SOURCE/decompiler/extractor $DEST
  # the ffmpeg libraries gk loads from its own folder
  cp $BIN_SOURCE/game/libav* $DEST

  chmod +x $DEST/gk
  chmod +x $DEST/goalc
  chmod +x $DEST/extractor
fi

mkdir -p $DEST/data
mkdir -p $DEST/data/launcher/
mkdir -p $DEST/data/decompiler/
mkdir -p $DEST/data/game
mkdir -p $DEST/data/log
mkdir -p $DEST/data/licenses
mkdir -p $DEST/data/game/graphics/opengl_renderer/

cp -r $SOURCE/.github/scripts/releases/error-code-metadata.json $DEST/data/launcher/error-code-metadata.json
cp -r $SOURCE/decompiler/config $DEST/data/decompiler/
cp -r $SOURCE/goal_src $DEST/data
cp -r $SOURCE/game/assets $DEST/data/game/
cp -r $SOURCE/game/graphics/opengl_renderer/shaders $DEST/data/game/graphics/opengl_renderer
cp -r $SOURCE/custom_assets $DEST/data
# the LGPL wants its text shipped with the ffmpeg libraries
cp $SOURCE/third-party/ffmpeg/COPYING.LGPLv2.1 $DEST/data/licenses/ffmpeg-COPYING.LGPLv2.1

python ./.github/scripts/releases/replace-mod-version-timestamp.py $DEST/data/goal_src