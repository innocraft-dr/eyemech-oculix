#!/bin/bash
set -euo pipefail

cd /home/oculix/oculix-robot
umask 077
mkdir -p data/voice

printf 'Klucz nie będzie wyświetlany ani zapisany w historii poleceń.\n'
read -r -s -p 'Wklej klucz API: ' api_key
printf '\n'

if [[ -z "$api_key" || ${#api_key} -gt 4096 ]]; then
  unset api_key
  echo 'Niepoprawny klucz: wartość jest pusta albo zbyt długa.' >&2
  exit 1
fi

temporary="$(mktemp data/voice/online-api-key.XXXXXX)"
cleanup() {
  rm -f -- "$temporary"
}
trap cleanup EXIT
printf '%s\n' "$api_key" > "$temporary"
unset api_key
chmod 600 "$temporary"
mv -f -- "$temporary" data/voice/online-api-key
trap - EXIT

echo 'Klucz zapisany. Odśwież panel i wybierz model online.'
