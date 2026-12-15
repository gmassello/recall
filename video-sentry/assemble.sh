#!/bin/bash
# Usage: video-sentry/assemble.sh <beat marks in raw.mov, 4 values> [raw.mov]
# Fits the take onto the first four narration beats, appends the two slides for
# the last two, puts the cold open in front, shifts the captions and mixes music.
# Writes out/demo.mp4 and out/demo.en.srt (upload the srt, it is not burned in).
set -euo pipefail
cd "$(dirname "$0")"
S=~/Documents/dotfiles/claude-code/skills/hackathon-record-video/scripts
[ -d /opt/homebrew/opt/ffmpeg@7/bin ] && PATH="/opt/homebrew/opt/ffmpeg@7/bin:$PATH"
MARKS="$1"; RAW="${2:-raw.mov}"
export VIDEO_DIR=$PWD
probe() { ffprobe -v error -show_entries format=duration -of default=nw=1:nk=1 "$1"; }
len() { awk -v b="$1" '$1==b {print $4}' out/timing.txt; }

[ -f out/hook.mov ] || bash $S/hook-remotion.sh
E=$(len 1:46); C=$(len 2:02); BODY=$(awk '$1=="1:15" {print $3}' out/timing.txt)
grep -v -E '^ *(1:46|2:02) ' out/timing.txt > out/timing-body.txt
ffmpeg -y -v error -i out/narration.wav -t "$BODY" out/narration-body.wav
python3 $S/fit-to-audio.py "$RAW" --beats "$MARKS" --timing out/timing-body.txt --audio out/narration-body.wav
H=$(probe out/hook.mov); TAIL=2

ffmpeg -y -v error -i out/hook.mov -i out/raw-fitted.mov \
  -loop 1 -t "$E" -i img/slide-eval.png -loop 1 -t "$(echo "$C + $TAIL" | bc)" -i img/slide-close.png \
  -i out/hook.wav -i out/narration.wav -filter_complex "\
[0:v]scale=1920:1080,fps=30,setsar=1[v0];\
[1:v]trim=0:$BODY,setpts=PTS-STARTPTS,scale=1920:1080:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2:color=0x0e131f,fps=30,setsar=1[v1];\
[2:v]fps=30,setsar=1[v2];[3:v]fps=30,setsar=1[v3];\
[v0][v1][v2][v3]concat=n=4:v=1:a=0[v];\
[4:a]aresample=48000[a0];[5:a]aresample=48000,apad=pad_dur=$TAIL[a1];[a0][a1]concat=n=2:v=0:a=1[a]" \
  -map "[v]" -map "[a]" -c:v libx264 -pix_fmt yuv420p -crf 18 -c:a aac -b:a 192k out/demo.mp4

ffmpeg -y -v error -itsoffset "$H" -i out/captions.srt -c copy out/demo.en.srt
OUTRO=$(echo "$E + $C + $TAIL" | bc) bash $S/mix-music.sh music.mp3
printf 'demo.mp4 %.1f s (cold open %.1f s) + demo.en.srt\n' "$(probe out/demo.mp4)" "$H"
