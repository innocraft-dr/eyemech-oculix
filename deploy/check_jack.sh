#!/bin/bash
set -euo pipefail
echo 'Headphone jack test: left channel, then right channel.'
speaker-test -D plughw:CARD=Headphones,DEV=0 -c 2 -t wav -l 1 &
audio_pid=$!
sleep 1
cat /proc/asound/card2/pcm0p/sub0/status
cat /proc/asound/card2/pcm0p/sub0/hw_params
wait "$audio_pid"
amixer -c Headphones sget PCM
